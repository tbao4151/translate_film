namespace VietsubStudio.Core;

public sealed record Cue(string Id, long StartMs, long EndMs, string Chinese, string Vietnamese = "",
    bool Locked = false, string Origin = "", string Issue = "");
public sealed record Track(int Index, string Codec, string Language, string Title);
public sealed record VideoInfo(long DurationMs, int Width, int Height, string Codec, Track[] Audio, Track[] Subtitles);
public sealed record RecognitionOptions(int AudioIndex, string WhisperExe, string WhisperModel,
    string? SubtitlePath = null, int? SubtitleIndex = null, bool CheckCoverage = false);
public sealed record RenderOptions(int FontSize = 36, int MaskPercent = 0, bool Bilingual = false, bool UseGpu = false);
public sealed record JobProgress(string Stage, int Completed, int Total, string Detail = "");
public sealed record ApiUsage(string Model, int InputTokens, int OutputTokens, decimal EstimatedUsd, string Status);
public sealed record ApiBudget(decimal InputUsdPerMillion, decimal OutputUsdPerMillion, decimal MaxUsd, int MaxRequests = 100);
public sealed record RevisionInfo(long Id, string Kind, DateTime CreatedUtc);

public interface ITextProvider
{
    string CacheIdentity => GetType().FullName!;
    Task<string[]> ListModelsAsync(CancellationToken ct);
    Task<string> GenerateAsync(string model, string instruction, string jsonInput, string jsonSchema, CancellationToken ct);
}

public enum Quality { Fast, Balanced, Professional }
public enum ProviderKind { Gemini, OpenRouter, OpenAI }
public sealed record TranslationOptions(string Model, bool TextConsent, ApiBudget Budget, Quality Quality = Quality.Balanced,
    string? AnalysisModel = null, string? ReviewModel = null, ProviderKind Provider = ProviderKind.Gemini);

public sealed record Project(string Video, VideoInfo Info, Cue[] Cues, long Revision, string Notes = "", string Summary = "",
    long Tokens = 0, decimal EstimatedUsd = 0)
{
    public string ProjectId { get; init; } = "";
    public Scene[] Scenes { get; init; } = [];
    public Fact[] Facts { get; init; } = [];
    public Fact[] Confirmed { get; init; } = [];
}

public interface IStudioService
{
    string LoadKey();
    void SaveKey(string key);
    Task<string[]> ListModelsAsync(string key, CancellationToken ct, ProviderKind provider = ProviderKind.Gemini);
    Task<VideoInfo> ProbeAsync(string video, CancellationToken ct);
    Task<byte[]> FrameAsync(string video, long timeMs, CancellationToken ct);
    Task<Project?> OpenAsync(string video, CancellationToken ct);
    Task<Project> RecognizeAsync(string video, RecognitionOptions options, IProgress<JobProgress>? progress, CancellationToken ct);
    Task<Project> TranslateAsync(Project project, TranslationOptions options, string apiKey,
        IProgress<JobProgress>? progress, CancellationToken ct, string[]? ids = null);
    Task<Project> PreviewAsync(Project project, TranslationOptions options, string apiKey,
        IProgress<JobProgress>? progress, CancellationToken ct, string[] ids);
    Task<Project> SaveAsync(Project project, CancellationToken ct);
    Task<Project> ApplyPreviewAsync(Project draft, CancellationToken ct);
    Task<RevisionInfo[]> HistoryAsync(Project project, CancellationToken ct);
    Task<Project> PreviewRevisionAsync(Project project, long revision, CancellationToken ct);
    Task<Project> RestoreRevisionAsync(Project project, long revision, CancellationToken ct);
    Task<Cue[]> PreviewImportAsync(Project project, string path, CancellationToken ct);
    Task ExportAsync(Project project, string destination, RenderOptions options, CancellationToken ct);
}
