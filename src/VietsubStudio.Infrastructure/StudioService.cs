using System.Security.Cryptography;
using System.Text.Json;
using VietsubStudio.AIProviders;
using VietsubStudio.Core;
using VietsubStudio.Media;
using VietsubStudio.Translation;

namespace VietsubStudio.Infrastructure;

public sealed class StudioService : IStudioService
{
    private readonly string root;
    private readonly MediaEngine media;
    private readonly Func<string, TranslationOptions, Action<ApiUsage>, ITextProvider> createProvider;
    private readonly SemaphoreSlim worker = new(1, 1);

    public StudioService() : this(
        Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "VietsubStudio", "projects-net"),
        new MediaEngine(), (key, settings, usage) => settings.Provider switch
        {
            ProviderKind.Gemini => new GeminiProvider(key, settings.TextConsent, settings.Budget, usage),
            ProviderKind.OpenRouter => new CompatibleProvider(new("https://openrouter.ai/api/v1/"), key,
                settings.TextConsent, settings.Budget, usage),
            ProviderKind.OpenAI => new CompatibleProvider(new("https://api.openai.com/v1/"), key,
                settings.TextConsent, settings.Budget, usage),
            _ => throw new ArgumentException("Nhà cung cấp không được hỗ trợ.")
        }) { }

    public StudioService(string root, MediaEngine media,
        Func<string, TranslationOptions, Action<ApiUsage>, ITextProvider> createProvider)
    {
        this.root = Path.GetFullPath(root);
        this.media = media;
        this.createProvider = createProvider;
    }

    public string LoadKey() => KeyStore.Load();
    public void SaveKey(string key)
    {
        if (string.IsNullOrWhiteSpace(key)) KeyStore.Clear();
        else KeyStore.Save(key);
    }

    public async Task<string[]> ListModelsAsync(string key, CancellationToken ct, ProviderKind provider = ProviderKind.Gemini)
    {
        var client = createProvider(key, new("", false, new(0, 0, 0), Provider: provider), _ => { });
        using var lifetime = client as IDisposable;
        return await client.ListModelsAsync(ct).ConfigureAwait(false);
    }

    public Task<VideoInfo> ProbeAsync(string video, CancellationToken ct) => media.ProbeAsync(video, ct);
    public Task<byte[]> FrameAsync(string video, long timeMs, CancellationToken ct) =>
        media.FrameAsync(video, timeMs, ct);

    private static string Hash(object identity) => Convert.ToHexString(
        SHA256.HashData(JsonSerializer.SerializeToUtf8Bytes(identity)));

    private static object Identity(string file)
    {
        if (!Path.IsPathFullyQualified(file) || file.StartsWith(@"\\", StringComparison.Ordinal))
            throw new ArgumentException("Hãy chọn đường dẫn đầy đủ trên máy.");
        var info = new FileInfo(file);
        if (!info.Exists) throw new FileNotFoundException("Không tìm thấy tệp nguồn.");
        return new { path = info.FullName.ToUpperInvariant(), info.Length, info.LastWriteTimeUtc.Ticks };
    }

    private static string SourceKey(RecognitionOptions options)
    {
        if (options.CheckCoverage && (!string.IsNullOrWhiteSpace(options.SubtitlePath) || options.SubtitleIndex != null))
        {
            var text = SourceKey(options with { CheckCoverage = false });
            var asr = SourceKey(options with { CheckCoverage = false, SubtitlePath = null, SubtitleIndex = null });
            return Hash(new { engine = "check-coverage-v1", text, asr });
        }
        if (!string.IsNullOrWhiteSpace(options.SubtitlePath))
        {
            var file = Identity(options.SubtitlePath);
            using var stream = File.OpenRead(options.SubtitlePath);
            return Hash(new { file, bytes = SHA256.HashData(stream) });
        }
        if (options.SubtitleIndex.HasValue) return Hash(new { options.SubtitleIndex });
        var model = Identity(options.WhisperModel);
        string vad = Path.Combine(Path.GetDirectoryName(options.WhisperModel)!, "ggml-silero-v6.2.0.bin");
        return Hash(new
        {
            engine = "whisper-v1", options.AudioIndex, model,
            cli = string.IsNullOrWhiteSpace(options.WhisperExe) ? null : Identity(options.WhisperExe),
            vad = File.Exists(vad) ? Identity(vad) : null
        });
    }

    private string Folder(string video) => Path.Combine(root, Hash(Identity(video)));

    // SQLite's provider is synchronous. Queue complete jobs off the dispatcher, including open and commit.
    private async Task<T> Queue<T>(Func<Task<T>> action, CancellationToken ct)
    {
        await worker.WaitAsync(ct).ConfigureAwait(false);
        try { return await Task.Run(action, ct).ConfigureAwait(false); }
        finally { worker.Release(); }
    }

    public Task<Project?> OpenAsync(string video, CancellationToken ct) => Queue(() =>
    {
        string folder = Folder(video);
        if (!File.Exists(Path.Combine(folder, "film.sqlite"))) return Task.FromResult<Project?>(null);
        using var db = new FilmStore(folder, video);
        return Task.FromResult(db.Open());
    }, ct);

    private Task<T> Run<T>(string video, string stage, Func<FilmStore, string, Task<T>> action, CancellationToken ct)
        => Queue(async () =>
        {
            string folder = Folder(video);
            using var db = new FilmStore(folder, video);
            db.Begin(stage);
            try
            {
                T result = await action(db, folder).ConfigureAwait(false);
                db.Finish("completed");
                return result;
            }
            catch (Exception e)
            {
                try { db.Finish(e is OperationCanceledException ? "cancelled" : "failed"); }
                catch (Microsoft.Data.Sqlite.SqliteException) { /* Recovery marks an unfinished job on next open. */ }
                throw;
            }
        }, ct);

    public Task<Project> RecognizeAsync(string video, RecognitionOptions options,
        IProgress<JobProgress>? progress, CancellationToken ct) => Run(video, "recognize", async (db, folder) =>
    {
        string key = SourceKey(options);
        var existing = db.Open(key);
        if (existing != null) return existing;
        var info = await media.ProbeAsync(video, ct).ConfigureAwait(false);
        var cues = await media.RecognizeAsync(video, info, options, folder, progress, ct).ConfigureAwait(false);
        ct.ThrowIfCancellationRequested();
        if (key != SourceKey(options) || folder != Folder(video))
            throw new InvalidOperationException("Nguồn đã thay đổi trong lúc nhận diện.");
        return db.Create(key, info, cues);
    }, ct);

    public Task<Cue[]> PreviewImportAsync(Project project, string path, CancellationToken ct) =>
        Queue(() => VietnameseImport.PreviewAsync(project, path, ct), ct);

    public Task<Project> SaveAsync(Project project, CancellationToken ct) => Queue(() =>
    {
        using var db = new FilmStore(Folder(project.Video), project.Video);
        return Task.FromResult(db.Edit(project));
    }, ct);

    public Task<Project> ApplyPreviewAsync(Project draft, CancellationToken ct) => Queue(() =>
    {
        using var db = new FilmStore(Folder(draft.Video), draft.Video);
        return Task.FromResult(db.Edit(draft, EditKind.Preview));
    }, ct);

    public Task<RevisionInfo[]> HistoryAsync(Project project, CancellationToken ct) => Queue(() =>
    {
        using var db = new FilmStore(Folder(project.Video), project.Video);
        return Task.FromResult(db.History(project, ct));
    }, ct);

    public Task<Project> PreviewRevisionAsync(Project project, long revision, CancellationToken ct) =>
        ReadRevisionAsync(project, revision, false, ct);

    public Task<Project> RestoreRevisionAsync(Project project, long revision, CancellationToken ct) =>
        ReadRevisionAsync(project, revision, true, ct);

    private Task<Project> ReadRevisionAsync(Project project, long revision, bool apply, CancellationToken ct) => Queue(() =>
    {
        using var db = new FilmStore(Folder(project.Video), project.Video);
        var prior = db.ReadRevision(project, revision, ct);
        ct.ThrowIfCancellationRequested();
        return Task.FromResult(apply ? db.Edit(prior, EditKind.Restore) : prior);
    }, ct);

    public Task<Project> TranslateAsync(Project project, TranslationOptions options, string apiKey,
        IProgress<JobProgress>? progress, CancellationToken ct, string[]? ids = null) =>
        TranslateCoreAsync(project, options, apiKey, progress, ct, ids, false);

    public Task<Project> PreviewAsync(Project project, TranslationOptions options, string apiKey,
        IProgress<JobProgress>? progress, CancellationToken ct, string[] ids) =>
        TranslateCoreAsync(project, options, apiKey, progress, ct, ids, true);

    private Task<Project> TranslateCoreAsync(Project project, TranslationOptions options, string apiKey,
        IProgress<JobProgress>? progress, CancellationToken ct, string[]? ids, bool preview) =>
        Run(project.Video, preview ? "preview" : "translate", async (db, _) =>
        {
            if (!options.TextConsent) throw new InvalidOperationException("Chưa cho phép gửi văn bản tới nhà cung cấp.");
            var saved = db.Require(project);
            if (!preview) db.Backup();
            var provider = createProvider(apiKey, options, db.RecordUsage);
            using var lifetime = provider as IDisposable;
            var draft = preview ? new PreviewMemory(db) : null;
            var translator = new FilmTranslator(provider, (IFilmMemory?)draft ?? db);
            await translator.TranslateAsync(saved, options, progress, ct, ids).ConfigureAwait(false);
            var latest = db.Open()!;
            return draft == null ? latest : latest with { Cues = draft.ApplyTo(latest.Cues) };
        }, ct);

    public Task ExportAsync(Project project, string destination, RenderOptions options, CancellationToken ct) =>
        Run(project.Video, "export", async (db, _) =>
        {
            var saved = db.Require(project);
            await media.ExportAsync(saved.Video, saved.Cues, destination, options, ct).ConfigureAwait(false);
            return true;
        }, ct);
}
