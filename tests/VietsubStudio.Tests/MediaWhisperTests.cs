using System.Diagnostics;
using VietsubStudio.Core;
using VietsubStudio.Media;
using VietsubStudio.Infrastructure;
using Xunit.Abstractions;

namespace VietsubStudio.Tests;

public sealed class MediaWhisperTests(ITestOutputHelper output)
{
    private sealed class WhisperFactAttribute : FactAttribute
    {
        public WhisperFactAttribute()
        {
            if (string.IsNullOrEmpty(Environment.GetEnvironmentVariable("VSS_WHISPER_VIDEO")) ||
                string.IsNullOrEmpty(Environment.GetEnvironmentVariable("VSS_WHISPER_MODEL")))
                Skip = "Chạy scripts/whisper-smoke.ps1 để chuẩn bị dữ liệu AISHELL và chọn model.";
        }
    }

    private sealed class Reports : IProgress<JobProgress>
    {
        public List<JobProgress> Events { get; } = [];
        public void Report(JobProgress value) => Events.Add(value);
    }

    [WhisperFact]
    public async Task MandarinVideoWithoutSubtitlesUsesWhisperAndResumes()
    {
        string video = Environment.GetEnvironmentVariable("VSS_WHISPER_VIDEO")!;
        string model = Environment.GetEnvironmentVariable("VSS_WHISPER_MODEL")!;
        var engine = new MediaEngine();
        var meta = await engine.ProbeAsync(video, default);
        Assert.Empty(meta.Subtitles);
        var options = new RecognitionOptions(Assert.Single(meta.Audio).Index, "", model);
        using var cache = new ScratchDirectory();
        try
        {
            var watch = Stopwatch.StartNew();
            var studio = new StudioService(cache.Path, engine, (_, _, _) => new WorkflowTests.ScriptedProvider());
            var project = await studio.RecognizeAsync(video, options, null, default);
            var cues = project.Cues;
            watch.Stop();
            Assert.NotEmpty(cues);
            Assert.All(cues, c => Assert.StartsWith("whisper:", c.Origin));

            // AISHELL-1 (SLR33), AudioLLMs/aishell_1_zh_test, test rows 0–2. No script conversion.
            const string reference = "甚至出现交易几乎停滞的情况一二线城市虽然也处于调整中但因为聚集了过多公共资源";
            string text = string.Concat(cues.Select(c => c.Chinese).SelectMany(s => s.Where(ch => ch is >= '\u3400' and <= '\u9fff')));
            Assert.NotEmpty(text);
            int edits = Distance(reference, text);
            output.WriteLine($"ASR {watch.Elapsed.TotalSeconds:F3}s, {cues.Length} cues, CER {edits}/{reference.Length} = {edits / (double)reference.Length:P2}.");
            var reports = new Reports();
            var projectFolder = Assert.Single(Directory.GetDirectories(cache.Path));
            var resumed = await engine.RecognizeAsync(video, meta, options, projectFolder, reports, default);
            Assert.Equal(cues.Select(c => c.Chinese), resumed.Select(c => c.Chinese));
            Assert.Contains(reports.Events, e => e.Detail == "Dùng lại checkpoint");

            // Exercise the real ASR -> film memory -> editing path, without sending any data to a provider.
            var translated = await studio.TranslateAsync(project, new("fixture", true, new(0, 0, 0)), "", null, default);
            Assert.All(translated.Cues, cue => Assert.NotEmpty(cue.Vietnamese));
            var edited = translated.Cues[0] with { Vietnamese = "Câu đã kiểm tra.", Locked = true };
            var saved = await studio.SaveAsync(translated with { Cues = [edited, .. translated.Cues[1..]] }, default);
            var srt = Path.Combine(cache.Path, "test.vi.srt");
            await studio.ExportAsync(saved, srt, new(), default);
            Assert.Contains(edited.Vietnamese, await File.ReadAllTextAsync(srt));
            var restored = await studio.OpenAsync(video, default);
            Assert.Equal(saved.Cues, restored!.Cues);
        }
        finally
        {
            foreach (string generated in Directory.GetDirectories(cache.Path))
                Directory.Delete(generated, recursive: true);
        }
    }

    private static int Distance(string reference, string hypothesis)
    {
        int[] costs = Enumerable.Range(0, hypothesis.Length + 1).ToArray();
        foreach (char target in reference)
        {
            int diagonal = costs[0]++;
            for (int i = 1; i <= hypothesis.Length; i++)
            {
                int replacement = diagonal + (target == hypothesis[i - 1] ? 0 : 1);
                diagonal = costs[i];
                costs[i] = Math.Min(replacement, Math.Min(costs[i - 1], costs[i]) + 1);
            }
        }
        return costs[^1];
    }
}
