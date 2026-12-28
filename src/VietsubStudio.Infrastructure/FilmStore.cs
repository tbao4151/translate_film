using Microsoft.Data.Sqlite;
using System.Text.Json;
using System.Globalization;
using VietsubStudio.Core;

namespace VietsubStudio.Infrastructure;

// One short-lived connection per operation, owned by the background job. Never hold a transaction over HTTP.
internal sealed partial class FilmStore : IDisposable, IFilmMemory
{
    private readonly SqliteConnection db;
    private readonly FileStream lease;
    private readonly string directory;
    private readonly string video;
    private string source = "";
    private long revision;
    private long job;
    private Dictionary<string, Cue> current = [];

    public FilmStore(string directory, string video)
    {
        this.directory = directory;
        this.video = video;
        Directory.CreateDirectory(directory);
        try { lease = File.Open(Path.Combine(directory, "studio.lock"), FileMode.OpenOrCreate, FileAccess.ReadWrite, FileShare.None); }
        catch (IOException) { throw new IOException("Dự án đang bận hoặc không thể khóa thư mục."); }

        db = Connection(Path.Combine(directory, "film.sqlite"));
        try
        {
            db.Open();
            Execute("PRAGMA trusted_schema=OFF; PRAGMA foreign_keys=ON;");
            long version = (long)Scalar("PRAGMA user_version")!;
            if (version == 0)
            {
                if ((long)Scalar("SELECT COUNT(*) FROM sqlite_master")! != 0)
                    throw new InvalidDataException("Không nhận ra cấu trúc dự án. Dữ liệu được giữ nguyên.");
                Atomic(() => Execute(Schema));
            }
            else if (version != 1) throw new InvalidDataException("Cần phiên bản Vietsub Studio phù hợp để đọc dự án.");
            Execute("PRAGMA journal_mode=WAL; PRAGMA synchronous=FULL;");
            Execute("UPDATE ProcessingJobs SET state='interrupted' WHERE state='running'");
        }
        catch { Dispose(); throw; }
    }

    private static SqliteConnection Connection(string file) =>
        new(new SqliteConnectionStringBuilder { DataSource = file, Pooling = false }.ToString());

    private const string Schema = """
        CREATE TABLE Projects(
            source TEXT PRIMARY KEY, video TEXT NOT NULL, info TEXT NOT NULL,
            revision INTEGER NOT NULL DEFAULT 0, notes TEXT NOT NULL DEFAULT '', summary TEXT NOT NULL DEFAULT '',
            opened INTEGER NOT NULL DEFAULT 0);
        CREATE TABLE SourceCues(source TEXT REFERENCES Projects, id TEXT, payload TEXT NOT NULL, PRIMARY KEY(source,id));
        CREATE TABLE TranslatedCues(source TEXT REFERENCES Projects, id TEXT, position INTEGER NOT NULL,
            payload TEXT NOT NULL, PRIMARY KEY(source,id));
        CREATE INDEX timeline ON TranslatedCues(source,position);
        CREATE TABLE Revisions(id INTEGER PRIMARY KEY, source TEXT REFERENCES Projects, kind TEXT NOT NULL,
            changes TEXT NOT NULL, created TEXT DEFAULT CURRENT_TIMESTAMP);
        CREATE TABLE Checkpoints(fingerprint TEXT PRIMARY KEY, response TEXT NOT NULL);
        CREATE TABLE FilmMemory(source TEXT REFERENCES Projects, kind TEXT, payload TEXT NOT NULL,
            PRIMARY KEY(source,kind));
        CREATE TABLE ProcessingJobs(id INTEGER PRIMARY KEY, stage TEXT, state TEXT, created TEXT DEFAULT CURRENT_TIMESTAMP);
        CREATE TABLE ApiUsage(id INTEGER PRIMARY KEY, job INTEGER REFERENCES ProcessingJobs, source TEXT REFERENCES Projects,
            model TEXT, input INTEGER, output INTEGER, usd TEXT, status TEXT);
        CREATE INDEX usage_source ON ApiUsage(source);
        PRAGMA user_version=1;
        """;

    private SqliteTransaction? transaction;
    private void Atomic(Action write)
    {
        using var tx = db.BeginTransaction();
        transaction = tx;
        try { write(); tx.Commit(); }
        finally { transaction = null; }
    }

    private SqliteCommand Command(string sql, params object[] args)
    {
        var cmd = db.CreateCommand();
        cmd.Transaction = transaction;
        cmd.CommandText = sql;
        for (int i = 0; i < args.Length; i++) cmd.Parameters.AddWithValue("$p" + i, args[i]);
        return cmd;
    }

    private void Execute(string sql, params object[] args)
    {
        using var cmd = Command(sql, args);
        cmd.ExecuteNonQuery();
    }

    private object? Scalar(string sql, params object[] args)
    {
        using var cmd = Command(sql, args);
        return cmd.ExecuteScalar();
    }

    public void Begin(string stage)
    {
        job = (long)Scalar("INSERT INTO ProcessingJobs(stage,state) VALUES($p0,'running'); SELECT last_insert_rowid()", stage)!;
    }

    public void Finish(string status) =>
        Execute("UPDATE ProcessingJobs SET state=$p0 WHERE id=$p1", status, job);

    public void RecordUsage(ApiUsage usage) =>
        Execute("INSERT INTO ApiUsage(job,source,model,input,output,usd,status) VALUES($p0,$p1,$p2,$p3,$p4,$p5,$p6)",
            job, source, usage.Model, usage.InputTokens, usage.OutputTokens,
            usage.EstimatedUsd.ToString(CultureInfo.InvariantCulture), usage.Status);

    public void Backup()
    {
        var temp = Path.Combine(directory, $"backup-{Guid.NewGuid():N}.tmp");
        try
        {
            using (var backup = Connection(temp))
            {
                backup.Open();
                db.BackupDatabase(backup);
            }
            File.Move(temp, Path.Combine(directory, "previous.sqlite"), true);
        }
        finally { if (File.Exists(temp)) File.Delete(temp); }
    }

    public Project? Open(string? key = null)
    {
        source = key ?? (string?)Scalar("SELECT source FROM Projects ORDER BY opened DESC LIMIT 1") ?? "";
        using var query = Command("SELECT video,info,revision,notes,summary FROM Projects WHERE source=$p0", source);
        using var reader = query.ExecuteReader();
        if (!reader.Read()) return null;
        if (!StringComparer.OrdinalIgnoreCase.Equals(video, reader.GetString(0)))
            throw new InvalidDataException("Nguồn video không khớp với dự án.");
        var info = JsonSerializer.Deserialize<VideoInfo>(reader.GetString(1))!;
        revision = reader.GetInt64(2);
        string notes = reader.GetString(3), summary = reader.GetString(4);
        reader.Close();
        var cues = new List<Cue>();
        using (var rows = Command("SELECT payload FROM TranslatedCues WHERE source=$p0 ORDER BY position", source))
        using (var records = rows.ExecuteReader())
            while (records.Read()) cues.Add(JsonSerializer.Deserialize<Cue>(records.GetString(0))!);
        SubtitleQuality.Validate(cues, info.DurationMs);
        current = cues.ToDictionary(c => c.Id);
        long tokens = 0;
        decimal cost = 0;
        using (var usage = Command("SELECT input,output,usd FROM ApiUsage WHERE source=$p0", source))
        using (var records = usage.ExecuteReader())
            while (records.Read())
            {
                tokens += records.GetInt64(0) + records.GetInt64(1);
                cost += decimal.Parse(records.GetString(2), CultureInfo.InvariantCulture);
            }
        if (key != null) Touch();
        return new(video, info, cues.ToArray(), revision, notes, summary, tokens, cost)
        {
            ProjectId = Path.GetFileName(directory) + "/" + source,
            Scenes = Memory<Scene>("scenes"),
            Facts = Memory<Fact>("facts"),
            Confirmed = Memory<Fact>("confirmed")
        };
    }

    private T[] Memory<T>(string kind) =>
        Scalar("SELECT payload FROM FilmMemory WHERE source=$p0 AND kind=$p1", source, kind) is string json
            ? JsonSerializer.Deserialize<T[]>(json) ?? throw new InvalidDataException("Bộ nhớ phim bị hỏng.") : [];

    private void Touch() => Execute("UPDATE Projects SET opened=(SELECT MAX(opened)+1 FROM Projects) WHERE source=$p0", source);

    public Project Require(Project expected)
    {
        var saved = Open();
        if (saved == null || saved.ProjectId != expected.ProjectId || saved.Revision != expected.Revision)
            throw new InvalidOperationException("Bản dự án đã thay đổi. Hãy mở lại phim trước khi lưu.");
        return saved;
    }

    public Project Create(string key, VideoInfo info, Cue[] cues)
    {
        SubtitleQuality.Validate(cues, info.DurationMs);
        source = key;
        Atomic(() =>
        {
            Execute("INSERT INTO Projects(source,video,info) VALUES($p0,$p1,$p2)", key, video, JsonSerializer.Serialize(info));
            for (int i = 0; i < cues.Length; i++)
            {
                var cue = cues[i];
                Execute("INSERT INTO SourceCues VALUES($p0,$p1,$p2)", key, cue.Id, JsonSerializer.Serialize(cue));
                Put(WithIssue(cues, i), i);
            }
            Advance("recognize", "{}");
            Touch();
        });
        return Open()!;
    }

    private void Advance(string kind, string changes)
    {
        revision = (long)Scalar("""
            INSERT INTO Revisions(source,kind,changes) VALUES($p0,$p1,$p2);
            SELECT last_insert_rowid()
            """, source, kind, changes)!;
        Execute("UPDATE Projects SET revision=$p0 WHERE source=$p1", revision, source);
    }

    private void Put(Cue cue, int index) =>
        Execute("INSERT OR REPLACE INTO TranslatedCues VALUES($p0,$p1,$p2,$p3)",
            source, cue.Id, index, JsonSerializer.Serialize(cue));

    private static Cue WithIssue(Cue[] cues, int i)
    {
        var cue = cues[i];
        string qc = SubtitleQuality.Check(cue, cues.ElementAtOrDefault(i + 1));
        return cue with { Issue = string.IsNullOrWhiteSpace(cue.Issue) ? qc :
            string.Join(" · ", cue.Issue.Split(" · ").Where(s => s.StartsWith("ASR", StringComparison.Ordinal))
                .Append(qc).Where(s => s.Length > 0)) };
    }

    public Project Edit(Project edit, EditKind kind = EditKind.Manual)
    {
        var saved = Require(edit);
        SubtitleQuality.Validate(edit.Cues, saved.Info.DurationMs);
        if (edit.Notes.Length > 4000) throw new InvalidDataException("Ghi chú tối đa 4000 ký tự.");
        var byId = edit.Cues.ToDictionary(c => c.Id);
        bool keepIssues = kind != EditKind.Manual;
        if (kind == EditKind.Preview && (edit.Notes != saved.Notes || !edit.Confirmed.SequenceEqual(saved.Confirmed) ||
            edit.Cues.Length != saved.Cues.Length || edit.Cues.Where((c, i) =>
                c with { Vietnamese = saved.Cues[i].Vietnamese, Issue = saved.Cues[i].Issue } != saved.Cues[i]).Any()))
            throw new InvalidOperationException("Bản dịch thử đã làm thay đổi nguồn.");
        foreach (var old in saved.Cues.Where(c => c.Locked))
            if (!byId.TryGetValue(old.Id, out var next) || next with { Locked = true, Issue = old.Issue } != old)
                throw new InvalidOperationException("Hãy mở khóa câu trước khi thay đổi.");
        var changes = saved.Cues.Where(c => !byId.TryGetValue(c.Id, out var next)
            || c != (keepIssues ? next : next with { Issue = c.Issue })).ToArray();
        var added = byId.Keys.Except(current.Keys).ToArray();
        bool timelineChanged = added.Length > 0 || changes.Any(c => !byId.TryGetValue(c.Id, out var next)
            || next.StartMs != c.StartMs || next.EndMs != c.EndMs || next.Chinese != c.Chinese);
        if (kind != EditKind.Restore && edit.Confirmed.Any(f => !saved.Facts.Contains(f) && !saved.Confirmed.Contains(f)))
            throw new InvalidOperationException("Không thể xác nhận thông tin thiếu bằng chứng.");
        var (confirmed, suspended) = KeepEvidence(edit, byId, kind);
        if (changes.Length == 0 && added.Length == 0 && edit.Notes == saved.Notes &&
            confirmed.SequenceEqual(saved.Confirmed)) return saved;
        if (keepIssues || (long)Scalar("SELECT COUNT(*) FROM Revisions WHERE source=$p0 AND kind='edit'", source)! == 0)
            Backup();
        Atomic(() =>
        {
            foreach (var deleted in current.Keys.Except(byId.Keys))
                Execute("DELETE FROM TranslatedCues WHERE source=$p0 AND id=$p1", source, deleted);
            for (int i = 0; i < edit.Cues.Length; i++)
            {
                var item = edit.Cues[i];
                var cue = keepIssues ? item : current.TryGetValue(item.Id, out var previous)
                    && previous == item with { Locked = previous.Locked, Issue = previous.Issue }
                    ? item with { Issue = previous.Issue } : WithIssue(edit.Cues, i);
                if (cue != saved.Cues.ElementAtOrDefault(i)) Put(cue, i);
            }
            Execute("UPDATE Projects SET notes=$p0 WHERE source=$p1", edit.Notes, source);
            if (timelineChanged)
            {
                Execute("DELETE FROM FilmMemory WHERE source=$p0 AND kind IN ('scenes','facts')", source);
                Execute("UPDATE Projects SET summary='' WHERE source=$p0", source);
            }
            Execute("INSERT OR REPLACE INTO FilmMemory VALUES($p0,'confirmed',$p1)", source, JsonSerializer.Serialize(confirmed));
            Execute("INSERT OR REPLACE INTO FilmMemory VALUES($p0,'suspended',$p1)", source, JsonSerializer.Serialize(suspended));
            var label = kind switch { EditKind.Restore => "restore", EditKind.Preview => "preview", _ => "edit" };
            Advance(label, JsonSerializer.Serialize(new RevisionDelta(changes, added, saved.Notes, saved.Confirmed, Ties(saved.Cues))));
        });
        return Open()!;
    }

    public string? Find(string fingerprint) =>
        (string?)Scalar("SELECT response FROM Checkpoints WHERE fingerprint=$p0", fingerprint);

    public void Remember(string fingerprint, string response) =>
        Execute("INSERT OR REPLACE INTO Checkpoints VALUES($p0,$p1)", fingerprint, response);

    public void StoreAnalysis(FilmAnalysis analysis) => Atomic(() =>
    {
        Execute("UPDATE Projects SET summary=$p0 WHERE source=$p1", analysis.Summary, source);
        Execute("INSERT OR REPLACE INTO FilmMemory VALUES($p0,'scenes',$p1)", source, JsonSerializer.Serialize(analysis.Scenes));
        Execute("INSERT OR REPLACE INTO FilmMemory VALUES($p0,'facts',$p1)", source, JsonSerializer.Serialize(analysis.Facts));
    });

    public void StoreBatch(IReadOnlyList<Cue> batch)
    {
        var previous = new List<Cue>();
        Atomic(() =>
        {
            foreach (var cue in batch)
            {
                var old = current[cue.Id];
                if (old.Locked || cue with { Vietnamese = old.Vietnamese, Issue = old.Issue } != old)
                    throw new InvalidOperationException("Không cho phép AI thay đổi nguồn hoặc câu đã khóa.");
                previous.Add(old);
                Execute("UPDATE TranslatedCues SET payload=$p0 WHERE source=$p1 AND id=$p2",
                    JsonSerializer.Serialize(cue), source, cue.Id);
            }
            Advance("translate", JsonSerializer.Serialize(previous));
        });
        foreach (var cue in batch) current[cue.Id] = cue;
    }

    public void Dispose()
    {
        db.Dispose();
        lease.Dispose();
    }
}
