using VietsubStudio.Core;

namespace VietsubStudio.Translation;

public sealed class FilmTranslator(ITextProvider provider, IFilmMemory memory)
{
    public async Task TranslateAsync(Project project, TranslationOptions options,
        IProgress<JobProgress>? progress, CancellationToken ct, string[]? ids = null)
    {
        if (!options.TextConsent) throw new InvalidOperationException("Thiếu đồng ý xử lý văn bản.");
        var work = project.Cues.ToArray();
        SubtitleQuality.Validate(work, project.Info.DurationMs);
        var requested = ids?.ToHashSet(StringComparer.Ordinal);
        if (ids != null && (requested!.Count != ids.Length || requested.Except(work.Select(c => c.Id)).Any()))
            throw new ArgumentException("Danh sách câu cần dịch không hợp lệ.");
        bool Selected(Cue cue) => !cue.Locked && !string.IsNullOrWhiteSpace(cue.Chinese) &&
            (requested?.Contains(cue.Id) ?? string.IsNullOrWhiteSpace(cue.Vietnamese));
        int total = work.Count(Selected);
        if (total == 0) throw new InvalidOperationException("Không có câu cần dịch. Kiểm tra nguồn và khóa câu.");
        var context = new FilmContext(work, project.Confirmed);
        var analysis = await context.BuildAsync(new StructuredTask(provider, memory), options.AnalysisModel ?? options.Model,
            project.Notes, progress, ct).ConfigureAwait(false);
        memory.StoreAnalysis(analysis);

        // An explicit retranslation must neither replay nor replace automatic translation checkpoints.
        var task = new StructuredTask(provider, cache: requested is null ? memory : null);
        int completed = 0, consecutiveErrors = 0;
        var byId = work.Select((c, i) => (c.Id, i)).ToDictionary(x => x.Id, x => x.i);
        foreach (var (first, end) in context.Batches())
        {
            var targets = work[first..(end + 1)].Where(Selected).ToArray();
            if (targets.Length > 0) await TranslateGroup(targets, first, end).ConfigureAwait(false);
        }

        async Task TranslateGroup(Cue[] targets, int first, int end)
        {
            ct.ThrowIfCancellationRequested();
            progress?.Report(new("Dịch theo cảnh", completed, total, $"Câu {first + 1}–{end + 1}"));
            object info = context.Retrieve(first, end, work, project.Notes);
            Cue[] updated;
            try
            {
                updated = await RunPasses(task, options, info, targets, progress, ct).ConfigureAwait(false);
                consecutiveErrors = 0;
            }
            catch (InvalidDataException) when (targets.Length > 1)
            {
                int mid = targets.Length / 2;
                int boundary = byId[targets[mid].Id];
                await TranslateGroup(targets[..mid], first, boundary - 1).ConfigureAwait(false);
                await TranslateGroup(targets[mid..], boundary, end).ConfigureAwait(false);
                return;
            }
            catch (InvalidDataException)
            {
                updated = [targets[0] with { Issue = "AI trả dữ liệu lỗi · Cần dịch lại" }];
                consecutiveErrors++;
            }
            for (int i = 0; i < updated.Length; i++)
            {
                var cue = updated[i];
                int index = byId[cue.Id];
                var warnings = new[] { cue.Issue, SubtitleQuality.Check(cue, work.ElementAtOrDefault(index + 1)) };
                updated[i] = cue with { Issue = string.Join(" · ", warnings.Where(x => x.Length != 0)) };
            }
            memory.StoreBatch(updated);
            foreach (var cue in updated) work[byId[cue.Id]] = cue;
            completed += updated.Length;
            progress?.Report(new("Đã xử lý", completed, total));
            if (consecutiveErrors >= 3) throw new InvalidDataException("Ba câu liên tiếp không đạt. Kiểm tra model và tiếp tục.");
        }
    }

    private static async Task<Cue[]> RunPasses(StructuredTask task, TranslationOptions options, object context,
        Cue[] targets, IProgress<JobProgress>? progress, CancellationToken ct)
    {
        string reviewer = options.ReviewModel ?? options.Model;
        var corrections = new Dictionary<string, Line>();
        var draft = new Dictionary<string, Line>();
        async Task<Dictionary<string, Line>> Pass(string name, string model, bool chinese = false)
        {
            var result = await task.AskAsync<Lines>(name, model, new
            {
                context,
                targets = targets.Select(c => new
                {
                    c.Id, c.Chinese,
                    durationMs = c.EndMs - c.StartMs,
                    suggestion = corrections.GetValueOrDefault(c.Id),
                    draft = draft.GetValueOrDefault(c.Id)
                })
            }, rows => StructuredTask.ValidLines(rows, targets, chinese), ct).ConfigureAwait(false);
            return result.Rows.ToDictionary(x => x.Id);
        }

        if (options.Quality == Quality.Professional && targets.All(t => SubtitleQuality.ContainsHan(t.Chinese)))
            corrections = await Pass("correct", reviewer, true).ConfigureAwait(false);
        draft = await Pass("translate", options.Model).ConfigureAwait(false);
        bool Risk(Cue c) => draft[c.Id].Issue.Length > 0 ||
            SubtitleQuality.Check(c with { Vietnamese = draft[c.Id].Text }).Length > 0 ||
            c.Chinese.Any(ch => "你我他她您朕臣不没无别非未".Contains(ch));
        if (options.Quality == Quality.Professional || options.Quality == Quality.Balanced && targets.Any(Risk))
        {
            progress?.Report(new("Hiệu đính ngữ nghĩa", 0, 0));
            draft = await Pass("review", reviewer).ConfigureAwait(false);
        }
        if (options.Quality == Quality.Professional)
        {
            progress?.Report(new("Kiểm tra tính nhất quán", 0, 0));
            draft = await Pass("consistency", reviewer).ConfigureAwait(false);
        }
        return targets.Select(c =>
        {
            var line = draft[c.Id];
            var issue = line.Issue;
            if (corrections.TryGetValue(c.Id, out var correction) && correction.Text != c.Chinese)
                issue = $"Kiểm tra nguồn đề xuất {correction.Text} " + issue;
            if (c.Issue.StartsWith("ASR", StringComparison.Ordinal))
                issue = c.Issue.Split(" · ")[0] + " " + issue;
            return c with { Vietnamese = SubtitleQuality.Wrap(line.Text), Issue = issue.Trim() };
        }).ToArray();
    }
}
