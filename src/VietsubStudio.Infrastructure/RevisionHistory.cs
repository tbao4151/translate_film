using System.Globalization;
using System.Text.Json;
using System.Text.Json.Serialization;
using VietsubStudio.Core;

namespace VietsubStudio.Infrastructure;

internal enum EditKind { Manual, Preview, Restore }

internal sealed partial class FilmStore
{
    // Existing v1 databases already contain inverse deltas. Older edits omit Ties.
    private sealed record RevisionDelta(
        [property: JsonPropertyName("previous")] Cue[] Previous,
        [property: JsonPropertyName("added")] string[] Added,
        string Notes, Fact[] Confirmed, Dictionary<string, int>? Ties);
    private sealed record SuspendedFact(Fact Fact, string Chinese);

    private static Dictionary<string, int>? Ties(Cue[] cues)
    {
        Dictionary<string, int>? result = null;
        for (int i = 1; i < cues.Length; i++)
            if (cues[i].StartMs == cues[i - 1].StartMs)
            {
                result ??= [];
                result[cues[i - 1].Id] = i - 1;
                result[cues[i].Id] = i;
            }
        return result;
    }

    // Undo may reintroduce evidence after an autosave. An absent or changed line
    // must not influence the prompts until the exact source text reappears.
    private (Fact[], SuspendedFact[]) KeepEvidence(Project edit, Dictionary<string, Cue> byId, EditKind kind)
    {
        if (kind == EditKind.Restore) return (edit.Confirmed, []);
        var confirmed = new List<Fact>();
        var suspended = new List<SuspendedFact>(Memory<SuspendedFact>("suspended"));
        foreach (var fact in edit.Confirmed)
        {
            var before = current[fact.EvidenceId];
            if (byId.TryGetValue(fact.EvidenceId, out var after) && before.Chinese == after.Chinese)
                confirmed.Add(fact);
            else suspended.Add(new(fact, before.Chinese));
        }
        suspended.RemoveAll(item =>
        {
            if (!byId.TryGetValue(item.Fact.EvidenceId, out var cue) || item.Chinese != cue.Chinese) return false;
            confirmed.Add(item.Fact);
            return true;
        });
        return (confirmed.Distinct().ToArray(), suspended.ToArray());
    }

    public RevisionInfo[] History(Project expected, CancellationToken ct)
    {
        Require(expected);
        using var cmd = Command("SELECT id,kind,created FROM Revisions WHERE source=$p0 AND id<$p1 ORDER BY id DESC",
            source, revision);
        using var rows = cmd.ExecuteReader();
        var items = new List<RevisionInfo>();
        while (rows.Read())
        {
            ct.ThrowIfCancellationRequested();
            items.Add(new(rows.GetInt64(0), rows.GetString(1), DateTime.ParseExact(rows.GetString(2),
                "yyyy-MM-dd HH:mm:ss", CultureInfo.InvariantCulture, DateTimeStyles.AssumeUniversal | DateTimeStyles.AdjustToUniversal)));
        }
        return items.ToArray();
    }

    public Project ReadRevision(Project expected, long id, CancellationToken ct)
    {
        var saved = Require(expected);
        if (id >= revision || Scalar("SELECT 1 FROM Revisions WHERE source=$p0 AND id=$p1", source, id) == null)
            throw new InvalidOperationException("Bản lưu không thuộc nguồn đang mở.");

        var cues = new Dictionary<string, Cue>(current);
        string notes = saved.Notes;
        var confirmed = saved.Confirmed;
        var ties = Ties(saved.Cues);
        using var cmd = Command("SELECT kind,changes FROM Revisions WHERE source=$p0 AND id>$p1 ORDER BY id DESC", source, id);
        using var rows = cmd.ExecuteReader();
        while (rows.Read())
        {
            ct.ThrowIfCancellationRequested();
            var payload = rows.GetString(1);
            Cue[] previous;
            switch (rows.GetString(0))
            {
                case "translate":
                    previous = JsonSerializer.Deserialize<Cue[]>(payload) ?? throw InvalidHistory();
                    break;
                case "edit":
                case "restore":
                case "preview":
                    var delta = JsonSerializer.Deserialize<RevisionDelta>(payload) ?? throw InvalidHistory();
                    foreach (var added in delta.Added ?? throw InvalidHistory())
                        if (!cues.Remove(added)) throw InvalidHistory();
                    previous = delta.Previous ?? throw InvalidHistory();
                    notes = delta.Notes ?? throw InvalidHistory();
                    confirmed = delta.Confirmed ?? throw InvalidHistory();
                    ties = delta.Ties;
                    break;
                default: throw InvalidHistory();
            }
            foreach (var cue in previous) cues[cue.Id] = cue;
        }

        foreach (var locked in saved.Cues.Where(c => c.Locked))
        {
            if (!cues.TryGetValue(locked.Id, out var old) ||
                old with { Locked = true, Issue = locked.Issue } != locked)
                throw new InvalidOperationException("Bản cũ thay đổi câu đang khóa. Hãy kiểm tra và mở khóa câu đó trước.");
            cues[locked.Id] = locked;
        }
        var lines = cues.Values.OrderBy(c => c.StartMs).ThenBy(c => ties?.GetValueOrDefault(c.Id)).ToArray();
        SubtitleQuality.Validate(lines, saved.Info.DurationMs);
        if (confirmed.Any(f => !cues.ContainsKey(f.EvidenceId))) throw InvalidHistory();
        // Keep the current revision for the optimistic concurrency check. Restoring
        // appends a new edit and never rolls back usage, checkpoints or the original media.
        return saved with { Cues = lines, Notes = notes, Confirmed = confirmed };
    }

    private static InvalidDataException InvalidHistory() => new("Lịch sử không hợp lệ. Bản đang mở được giữ nguyên.");
}
