using System.Collections.ObjectModel;
using System.Diagnostics;
using System.Globalization;
using System.IO;
using VietsubStudio.Core;

namespace VietsubStudio.App;

internal sealed record InputTrack(int? Index, string Label)
{
    public static InputTrack Describe(Track t) => new(t.Index, $"#{t.Index}   {t.Language}   ·   {t.Codec}   {t.Title}".Trim());
}

internal sealed partial class StudioViewModel(IStudioService service) : ObservableModel
{
    private CancellationTokenSource? _job;
    private readonly SemaphoreSlim _writes = new(1, 1);
    private readonly Stopwatch _watch = new();
    private JobProgress? _progress;
    private string _status = "Chọn video để tạo dự án hoặc mở lại bản đã lưu.";
    private string _notes = "";
    private string _subtitlePath = "";
    private string _model = "", _analysisModel = "", _reviewModel = "";
    private bool _confirmedFree, _consent;
    private string _whisperExe = "";
    private string _modelPath = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
        "VietsubStudio", "models", "ggml-base.bin");
    private Cue[]? _saved;
    private int _page;

    public event Action? NotesChanged;
    public event Action? ProviderChanged;
    public event Action? VideoChanged;
    public EditorViewModel Editor { get; } = new();
    public FilmViewModel Film { get; } = new();
    public ObservableCollection<string> Log { get; } = [];
    public Project? Project { get; private set; }
    public VideoInfo? Info { get; private set; }
    public string Video { get; private set; } = "";
    public bool HasVideo => Info is not null;
    public Task<byte[]> FrameAsync(long timeMs, CancellationToken ct) => service.FrameAsync(Video, timeMs, ct);
    public bool HasProject => Project is not null;
    public bool Busy => _job is not null;
    public bool Idle => !Busy;
    public int Page { get => _page; set => Set(ref _page, value); }
    public string FileName => HasVideo ? Path.GetFileName(Video) : "Chưa chọn phim";
    public string Metadata => Info is { } v ?
        $"{v.Width} × {v.Height}    •    {v.Codec}    •    {SubtitleTimeline.Stamp(v.DurationMs)}    •    {v.Audio.Length} âm thanh    •    {v.Subtitles.Length} phụ đề"
        : "MP4, MKV, MOV, AVI, WEBM hoặc TS trên máy";
    public string Summary => string.IsNullOrWhiteSpace(Project?.Summary)
        ? "Chưa có phân tích phim. Nội dung này sẽ được cập nhật sau khi dịch theo ngữ cảnh."
        : Project.Summary;
    public string Stats => Project is { } p
        ? $"Bản {p.Revision}    •    {Editor.Timeline.Cues.Length:N0} câu    •    {p.Tokens:N0} token    •    ~{p.EstimatedUsd:0.######} USD"
        : "Dự án cục bộ";
    public string Status { get => _status; private set => Set(ref _status, value); }
    public string Hardware { get; private set; } = "Đang kiểm tra máy…";
    public async Task InspectHardwareAsync(CancellationToken ct)
    {
        try { Hardware = await Infrastructure.HardwareProbe.InspectAsync(ct); }
        catch (OperationCanceledException) { return; }
        catch (Exception) { Hardware = "Không đọc được cấu hình. Kiểm tra FFmpeg và driver trên máy."; }
        Notify(nameof(Hardware));
    }
    public int Percent => _progress is { Total: > 0 } p ? (int)(100d * p.Completed / p.Total) : 0;
    public bool Indeterminate => Busy && _progress is not { Total: > 0 };
    public string Clock
    {
        get
        {
            if (!Busy) return "";
            var elapsed = _watch.Elapsed;
            var eta = _progress is { Completed: > 0 } p && p.Completed < p.Total
                ? $"   •   Còn ~{TimeSpan.FromSeconds(elapsed.TotalSeconds * (p.Total - p.Completed) / p.Completed):g}"
                : "";
            return $"{elapsed:hh\\:mm\\:ss}{eta}";
        }
    }

    public InputTrack[] Audio { get; private set; } = [];
    public InputTrack[] Subtitles { get; private set; } = [];
    public InputTrack? SelectedAudio { get; set; }
    public InputTrack? SelectedSubtitle { get; set; }
    public string SubtitlePath { get => _subtitlePath; set => Set(ref _subtitlePath, value); }
    public string WhisperExe { get => _whisperExe; set => Set(ref _whisperExe, value); }
    public string ModelPath { get => _modelPath; set => Set(ref _modelPath, value); }
    public string Notes { get => _notes; set { if (Set(ref _notes, value)) NotesChanged?.Invoke(); } }
    public string[] Models { get; private set; } = [];
    private ProviderKind _provider;
    public ProviderKind[] Providers { get; } = Enum.GetValues<ProviderKind>();
    public bool IsGemini => Provider == ProviderKind.Gemini;
    public string ConsentLabel => Provider == ProviderKind.OpenRouter
        ? "Cho phép gửi lời thoại, ghi chú và bản dịch tới OpenRouter và dịch vụ xử lý mô hình trong lần dịch này."
        : $"Cho phép gửi lời thoại, ghi chú và bản dịch của phim đang mở tới {Provider} trong lần dịch này.";
    public ProviderKind Provider
    {
        get => _provider;
        set
        {
            if (!Set(ref _provider, value)) return;
            ClearConsent();
            Models = [];
            Model = AnalysisModel = ReviewModel = InputRate = OutputRate = UsdLimit = "";
            ProviderChanged?.Invoke();
            Notify("");
        }
    }
    public string Model { get => _model; set { if (Set(ref _model, value)) ClearConsent(); } }
    public string AnalysisModel { get => _analysisModel; set { if (Set(ref _analysisModel, value)) ClearConsent(); } }
    public string ReviewModel { get => _reviewModel; set { if (Set(ref _reviewModel, value)) ClearConsent(); } }
    public string InputRate { get; set; } = "";
    public string OutputRate { get; set; } = "";
    public string UsdLimit { get; set; } = "";
    public string Requests { get; set; } = "100";
    public bool ConfirmedFree { get => _confirmedFree; set => Set(ref _confirmedFree, value); }
    public bool Consent { get => _consent; set => Set(ref _consent, value); }
    public void ClearConsent() { Consent = false; ConfirmedFree = false; }
    public int QualityIndex { get; set; } = 1;
    public int FontSize { get; set; } = 36;
    public int MaskPercent { get; set; }
    public bool Bilingual { get; set; }
    public bool CheckCoverage { get; set; }
    public bool Gpu { get; set; }

    public void Tick() { if (Busy) Notify(nameof(Clock)); }

    public void Report(string message)
    {
        Status = message;
        Log.Insert(0, $"{DateTime.Now:HH:mm:ss}    {message}");
        if (Log.Count > 300) Log.RemoveAt(Log.Count - 1);
    }

    public void ReportError(Exception ex)
    {
        Report(ex switch
        {
            OperationCanceledException => "Đã dừng tác vụ. Có thể chạy lại để tiếp tục.",
            UnauthorizedAccessException => "Không có quyền đọc hoặc ghi tệp.",
            FileNotFoundException => "Thiếu tệp. Kiểm tra nguồn, đường dẫn mô hình và FFmpeg/FFprobe trong PATH.",
            IOException => "Không đọc hoặc ghi được dữ liệu. Kiểm tra tệp, khóa dự án và dung lượng đĩa.",
            TimeoutException or System.Net.Http.HttpRequestException => ex.Message,
            ArgumentException or FormatException or InvalidDataException or InvalidOperationException => ex.Message,
            _ => "Không hoàn thành thao tác. Kiểm tra cấu hình, dữ liệu đầu vào và kết nối."
        });
    }

    public async Task SaveAsync(bool force = false)
    {
        await _writes.WaitAsync();
        try
        {
            if (Project is null) return;
            Editor.CommitDraft();
            var cues = Editor.Timeline.Cues;
            if (_saved == cues && Notes == Project.Notes)
            {
                if (force) Report("Mọi thay đổi đã được lưu.");
                return;
            }
            var next = Project with { Notes = Notes, Cues = cues };
            Project = await service.SaveAsync(next, CancellationToken.None);
            Film.Refresh(Project);
            _saved = cues;
            Notify(nameof(Stats));
            Notify(nameof(Summary));
            Report($"Đã lưu bản {Project.Revision} trên máy.");
        }
        finally { _writes.Release(); }
    }

    public void Cancel() => _job?.Cancel();

    private async Task RunAsync(string stage, Func<CancellationToken, Task> action)
    {
        if (Busy) return;
        using var job = new CancellationTokenSource();
        _job = job;
        _watch.Restart();
        NotifyActivity();
        try
        {
            await SaveAsync();
            Report(stage);
            await action(job.Token);
        }
        catch (Exception ex) { ReportError(ex); }
        finally
        {
            _watch.Stop();
            _job = null;
            _progress = null;
            NotifyActivity();
        }
    }

    private void NotifyActivity()
    {
        Notify(nameof(Busy));
        Notify(nameof(Idle));
        Notify(nameof(Percent));
        Notify(nameof(Indeterminate));
        Notify(nameof(Clock));
    }

    private sealed class InlineProgress(Action<JobProgress> update) : IProgress<JobProgress>
    {
        public void Report(JobProgress value) => update(value);
    }

    private IProgress<JobProgress> Monitor(CancellationToken token)
    {
        void Update(JobProgress p)
        {
            if (_job?.Token != token || token.IsCancellationRequested) return;
            _progress = p;
            var count = p.Total > 0 ? $"   {p.Completed}/{p.Total}" : "";
            Report($"{p.Stage}{count}   {p.Detail}".Trim());
            NotifyActivity();
        }

        // WPF serializes notifications on the dispatcher. Without it Progress<T>
        // queues callbacks to the thread pool, where they can race the final error.
        return SynchronizationContext.Current is System.Windows.Threading.DispatcherSynchronizationContext
            ? new Progress<JobProgress>(Update) : new InlineProgress(Update);
    }

    private void SetProject(Project? project)
    {
        Project = project;
        Film.Refresh(project);
        Editor.Load(project);
        _saved = Editor.Timeline.Cues;
        _notes = project?.Notes ?? "";
        Notify(nameof(Notes));
        Notify(nameof(Stats));
        Notify(nameof(Summary));
        Notify(nameof(HasProject));
    }

    public Task OpenAsync(string video) => RunAsync("Đang đọc thông tin phim…", async ct =>
    {
        var info = await service.ProbeAsync(video, ct);
        var restored = await service.OpenAsync(video, ct);
        Video = video;
        Info = info;
        SubtitlePath = "";
        CheckCoverage = false;
        ClearConsent();
        Audio = info.Audio.Select(InputTrack.Describe).ToArray();
        Subtitles = [new(null, "Nhận diện giọng nói trên máy"), .. info.Subtitles.Select(InputTrack.Describe)];
        var chinese = info.Audio.FirstOrDefault(t =>
            t.Language.ToLowerInvariant() is "zho" or "zh" or "chi" or "cmn" or "yue");
        Notify(nameof(Audio));
        Notify(nameof(Subtitles));
        SelectedAudio = Audio.FirstOrDefault(a => a.Index == chinese?.Index) ?? Audio.FirstOrDefault();
        SelectedSubtitle = Subtitles[0];
        SetProject(restored);
        Page = restored is null ? 0 : 2;
        Notify("");
        VideoChanged?.Invoke();
        Report(restored is null ? "Chọn nguồn tiếng Trung rồi bắt đầu nhận diện." : "Đã mở lại bản lưu gần nhất.");
    });

    public Task RecognizeAsync(bool translate, string key) => RunAsync("Đang chuẩn bị lời thoại…", async ct =>
    {
        if (!HasVideo) throw new InvalidOperationException("Hãy chọn phim trước.");
        var options = new RecognitionOptions(SelectedAudio?.Index ?? -1, WhisperExe.Trim(), ModelPath.Trim(),
            string.IsNullOrWhiteSpace(SubtitlePath) ? null : SubtitlePath.Trim(),
            string.IsNullOrWhiteSpace(SubtitlePath) ? SelectedSubtitle?.Index : null, CheckCoverage);
        var restored = await service.RecognizeAsync(Video, options, Monitor(ct), ct);
        SetProject(restored);
        Page = 2;
        Report($"Đã nạp {restored.Cues.Length} câu tiếng Trung.");
        if (translate) await TranslateCoreAsync(key, null, ct);
    });

    public Task TranslateAsync(string key, string[]? ids = null) =>
        RunAsync("Đang chuẩn bị dịch…", ct => TranslateCoreAsync(key, ids, ct));

    private static string[] DescribeChanges(Project project, Cue[] draft) => draft
        .Select((cue, index) => (cue, index))
        .Where(x => x.cue.Vietnamese != project.Cues[x.index].Vietnamese)
        .Select(x => $"{x.index + 1}. {x.cue.Chinese}\n{project.Cues[x.index].Vietnamese}\n→ {x.cue.Vietnamese}")
        .ToArray();

    public Task ImportVietnameseAsync(string path, Func<string[], bool> approve) =>
        RunAsync("Đang đối chiếu mốc thời gian…", async ct =>
        {
            if (Project is not { } project) throw new InvalidOperationException("Hãy nạp lời thoại Trung trước.");
            var draft = await service.PreviewImportAsync(project, path, ct);
            var changes = DescribeChanges(project, draft);
            ct.ThrowIfCancellationRequested();
            if (!approve(changes))
            {
                Report("Đã hủy nhập. Bản hiện tại được giữ nguyên.");
                return;
            }
            SetProject(await service.SaveAsync(project with { Cues = draft }, ct));
            ClearConsent();
            Page = 2;
            Report($"Đã nhập {changes.Length}/{draft.Length} câu, bỏ qua câu khóa, trùng, lệch mốc hoặc chưa dịch.");
        });

    public Task ConfirmFactAsync(FactItem item) => RunAsync("Đang lưu thông tin đã kiểm tra…", async ct =>
    {
        if (Project is not { } project) return;
        Fact[] confirmed = item.Confirmed
            ? project.Confirmed.Where(f => f != item.Data).ToArray()
            : [.. project.Confirmed, item.Data];
        Project = await service.SaveAsync(project with { Confirmed = confirmed }, ct);
        Film.Refresh(Project);
        Notify(nameof(Stats));
        Report(item.Confirmed ? "Đã bỏ xác nhận." : "Đã xác nhận. Lượt dịch tiếp theo sẽ dùng thông tin từ mốc này.");
    });

    public Task PreviewSceneAsync(string key, SceneItem scene, Func<string[], bool> approve) =>
        RunAsync("Đang dịch thử cảnh đã chọn…", async ct =>
        {
            if (Project is not { } project || !Film.Scenes.Contains(scene))
                throw new InvalidOperationException("Cảnh đã thay đổi. Hãy kiểm tra lại dữ liệu phim.");
            var settings = TranslationSettings(key);
            var ids = project.Cues[scene.First..(scene.Last + 1)]
                .Where(c => !c.Locked && !string.IsNullOrWhiteSpace(c.Chinese)).Select(c => c.Id).ToArray();
            if (ids.Length == 0) throw new InvalidOperationException("Cảnh không có câu nguồn chưa khóa.");
            try
            {
                var draft = await service.PreviewAsync(project, settings, key, Monitor(ct), ct, ids);
                var changes = DescribeChanges(project, draft.Cues);
                ct.ThrowIfCancellationRequested();
                if (changes.Length == 0 || !approve(changes))
                {
                    Project = project with { Tokens = draft.Tokens, EstimatedUsd = draft.EstimatedUsd };
                    Notify(nameof(Stats));
                    Report(changes.Length == 0 ? "Không có đề xuất mới." : "Đã giữ bản đang biên tập.");
                    return;
                }
                SetProject(await service.ApplyPreviewAsync(draft, ct));
                Editor.Select(scene.First);
                Page = 2;
                Report($"Đã áp dụng {changes.Length} thay đổi. Câu khóa được giữ nguyên.");
            }
            catch
            {
                await RefreshAfterFailureAsync(project, usageOnly: true);
                throw;
            }
            finally { Consent = false; }
        });

    private async Task RefreshAfterFailureAsync(Project expected, bool usageOnly)
    {
        try
        {
            var latest = await service.OpenAsync(expected.Video, CancellationToken.None);
            if (latest == null || latest.ProjectId != expected.ProjectId) return;
            if (usageOnly)
            {
                Project = expected with { Tokens = latest.Tokens, EstimatedUsd = latest.EstimatedUsd };
                Notify(nameof(Stats));
            }
            else SetProject(latest);
        }
        catch (Exception)
        {
            Report("Không thể tải lại bản lưu sau lỗi. Hãy mở lại phim để kiểm tra tiến độ và chi phí.");
        }
    }

    private async Task TranslateCoreAsync(string key, string[]? ids, CancellationToken ct)
    {
        if (Project is null) throw new InvalidOperationException("Hãy nhận diện hoặc nhập phụ đề trước.");
        var settings = TranslationSettings(key);
        try
        {
            var translated = await service.TranslateAsync(Project, settings, key, Monitor(ct), ct, ids);
            SetProject(translated);
            if (ids?.Length > 0) Editor.Select(Array.FindIndex(translated.Cues, c => c.Id == ids[0]));
            Page = 2;
            Report("Đã kết thúc lượt dịch. Kiểm tra những câu cần rà soát.");
        }
        catch
        {
            await RefreshAfterFailureAsync(Project, usageOnly: false);
            throw;
        }
        finally { Consent = false; }
    }

    internal TranslationOptions TranslationSettings(string key)
    {
        if (!Consent) throw new InvalidOperationException("Mở Dịch vụ AI và đồng ý gửi văn bản cho lần dịch này.");
        if (string.IsNullOrWhiteSpace(key) || string.IsNullOrWhiteSpace(Model))
            throw new InvalidOperationException("Cần khóa API và mô hình dịch trong trang Dịch vụ AI.");
        if (!int.TryParse(Requests, out int requests) || requests < 1)
            throw new InvalidOperationException("Giới hạn số yêu cầu không hợp lệ.");
        static decimal Amount(string text) => decimal.TryParse(text.Trim().Replace(',', '.'),
            NumberStyles.AllowDecimalPoint, CultureInfo.InvariantCulture, out var value) && value > 0
            ? value : throw new InvalidOperationException("Nhập đơn giá và ngân sách lớn hơn 0 hoặc xác nhận gói miễn phí.");
        var budget = IsGemini && ConfirmedFree ? new ApiBudget(0, 0, 0, requests)
            : new ApiBudget(Amount(InputRate), Amount(OutputRate), Amount(UsdLimit), requests);
        return new(Model.Trim(), Consent, budget, (Quality)QualityIndex,
            string.IsNullOrWhiteSpace(AnalysisModel) ? null : AnalysisModel.Trim(),
            string.IsNullOrWhiteSpace(ReviewModel) ? null : ReviewModel.Trim(), Provider);
    }

    public Task GetModelsAsync(string key) => RunAsync($"Đang kết nối {Provider}…", async ct =>
    {
        Models = await service.ListModelsAsync(key, ct, Provider);
        Notify(nameof(Models));
        Report($"Kết nối thành công. Tìm được {Models.Length} mô hình. Kiểm tra hỗ trợ JSON trước khi dùng.");
    });

    public Task ExportAsync(string path) => RunAsync("Đang xuất kết quả…", async ct =>
    {
        if (Project is null) throw new InvalidOperationException("Chưa có phụ đề.");
        await service.ExportAsync(Project, path, new(FontSize, MaskPercent, Bilingual, Gpu), ct);
        Report($"Đã xuất {Path.GetFileName(path)}.");
    });
}
