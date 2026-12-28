using System.Text.Json;
using VietsubStudio.Core;
using VietsubStudio.Infrastructure;
using VietsubStudio.Media;

namespace VietsubStudio.Tests;

public sealed class WorkflowTests : IDisposable
{
    private readonly ScratchDirectory scratch = new();
    private readonly ScriptedProvider provider = new();
    private string Video => Path.Combine(scratch.Path, "phim thử.mp4");
    private string Srt => Path.Combine(scratch.Path, "source.srt");
    private string Root => Path.Combine(scratch.Path, "projects");
    private static readonly TranslationOptions Standard = new("test", true, new(0, 0, 0), Quality.Fast);
    private StudioService Service() => new(Root, new MediaEngine(), (_, _, usage) =>
    {
        provider.OnUsage = usage;
        return provider;
    });

    private async Task<Project> Start(int count = 3)
    {
        await NativeTool.FfmpegAsync(["-f", "lavfi", "-i", $"color=s=160x90:r=1:d={count + 1}",
            "-f", "lavfi", "-i", $"sine=duration={count + 1}", "-c:v", "libx264", "-c:a", "aac", Video], default);
        await File.WriteAllTextAsync(Srt, string.Concat(Enumerable.Range(0, count).Select(i =>
            $"{i + 1}\n{TimeSpan.FromSeconds(i):hh\\:mm\\:ss},000 --> {TimeSpan.FromSeconds(i):hh\\:mm\\:ss},940\n你好吗\n\n")));
        var service = Service();
        Assert.Null(await service.OpenAsync(Video, default));
        return await service.RecognizeAsync(Video, new(-1, "", "", Srt), null, default);
    }

    [Fact]
    public async Task FilmContextDoesNotLeakLaterRevelationAndRoundTripsToVideo()
    {
        var input = await Start();
        var service = Service();
        var finished = await service.TranslateAsync(input, Standard, "", null, default);
        Assert.Equal(1, provider.Analyses);
        Assert.Equal(2, provider.Inputs.Count);
        Assert.DoesNotContain("bí mật", provider.Inputs[0]);
        Assert.Contains("bí mật", provider.Inputs[1]);
        Assert.Contains("người lạ", provider.Inputs[0]);
        Assert.DoesNotContain("người lạ", provider.Inputs[1]);
        Assert.Contains("bí mật", finished.Summary);
        Assert.Equal(33, finished.Tokens);
        Assert.Equal(0.03m, finished.EstimatedUsd);
        Assert.All(finished.Cues, c => Assert.Equal("Xin chào!", c.Vietnamese));
        var first = finished.Cues[0] with { Vietnamese = "Chào bạn!", Locked = true };
        var saved = await service.SaveAsync(finished with { Cues = [first, .. finished.Cues[1..]], Notes = "朋友=bạn" }, default);
        var resumed = await Service().RecognizeAsync(Video, new(-1, "", "", Srt), null, default);
        Assert.Equal(saved.Cues, resumed.Cues);
        var selected = await Service().TranslateAsync(resumed, Standard, "", null, default, [first.Id, resumed.Cues[1].Id]);
        Assert.Equal(first, selected.Cues[0]);
        Assert.Contains("Chào bạn!", provider.Inputs.Last());
        Assert.Contains("朋友=bạn", provider.Inputs.Last());
        string srt = Path.Combine(scratch.Path, "out.srt");
        await service.ExportAsync(selected, srt, new(), default);
        Assert.Contains("Chào bạn!", await File.ReadAllTextAsync(srt));
        string mkv = Path.Combine(scratch.Path, "out.mkv");
        await service.ExportAsync(selected, mkv, new(), default);
        var info = await service.ProbeAsync(mkv, default);
        Assert.Equal("vie", Assert.Single(info.Subtitles).Language);
        Assert.Single(info.Audio);
        Assert.Single(Directory.GetFiles(Root, "previous.sqlite", SearchOption.AllDirectories));
    }

    [Fact]
    public async Task ScenePreviewPersistsOnlyAfterApprovalAndRespectsEvidenceAndLocks()
    {
        var service = Service();
        var original = await Start();
        var draft = await service.TranslateAsync(original, Standard, "", null, default);
        Assert.Single(draft.Scenes);
        var evidence = draft.Facts[1];
        var locked = draft.Cues[2] with { Vietnamese = "Giữ nguyên", Locked = true };
        var reviewed = await service.SaveAsync(draft with
        {
            Cues = [draft.Cues[0], draft.Cues[1] with { Vietnamese = "Bản cũ" }, locked],
            Confirmed = [evidence]
        }, default);
        Assert.Equal(evidence, Assert.Single(reviewed.Confirmed));
        provider.Inputs.Clear();
        var preview = await service.PreviewAsync(reviewed, Standard with { Model = "new" }, "", null,
            default, reviewed.Cues.Select(c => c.Id).ToArray());
        Assert.Equal(locked, preview.Cues[2]);
        Assert.Equal("Xin chào!", preview.Cues[1].Vietnamese);
        using var early = JsonDocument.Parse(provider.Inputs.First());
        using var later = JsonDocument.Parse(provider.Inputs.Last());
        Assert.Equal(0, early.RootElement.GetProperty("context").GetProperty("verified").GetArrayLength());
        Assert.Equal(1, later.RootElement.GetProperty("context").GetProperty("verified").GetArrayLength());
        var unchanged = (await service.OpenAsync(Video, default))!;
        Assert.Equal(reviewed.Revision, unchanged.Revision);
        Assert.Equal("Bản cũ", unchanged.Cues[1].Vietnamese);
        var saved = await service.SaveAsync(preview, default);
        Assert.Equal("Xin chào!", saved.Cues[1].Vietnamese);
        var retimed = await service.SaveAsync(saved with { Cues = [saved.Cues[0], locked] }, default);
        Assert.Empty(retimed.Scenes);
        Assert.Empty(retimed.Confirmed);
        Assert.Empty(retimed.Summary);
    }

    [Fact]
    public async Task NetworkFailureCommitsOnlyCompletedGroupsAndReusesAnalysis()
    {
        var project = await Start();
        provider.FailAt = 2;
        await Assert.ThrowsAsync<HttpRequestException>(() =>
            Service().TranslateAsync(project, Standard, "", null, default));
        var restored = (await Service().OpenAsync(Video, default))!;
        Assert.NotEmpty(restored.Cues[0].Vietnamese);
        Assert.Empty(restored.Cues[1].Vietnamese);
        var done = await Service().TranslateAsync(restored, Standard, "", null, default);
        Assert.Equal(1, provider.Analyses);
        Assert.Equal(3, provider.Inputs.Count);
        using var last = JsonDocument.Parse(provider.Inputs.Last());
        Assert.Equal(2, last.RootElement.GetProperty("targets").GetArrayLength());
        Assert.All(done.Cues, c => Assert.NotEmpty(c.Vietnamese));
    }

    [Fact]
    public async Task ConsentAndRevisionProtectManualContent()
    {
        var original = await Start();
        var service = Service();
        await Assert.ThrowsAsync<InvalidOperationException>(() =>
            service.TranslateAsync(original, Standard with { TextConsent = false }, "", null, default));
        Assert.Equal(0, provider.Analyses);
        var locked = original.Cues[0] with { Locked = true, Vietnamese = "Đã duyệt" };
        var saved = await service.SaveAsync(original with { Cues = [locked, .. original.Cues[1..]] }, default);
        await Assert.ThrowsAsync<InvalidOperationException>(() => service.SaveAsync(original, default));
        await Assert.ThrowsAsync<InvalidOperationException>(() =>
            service.SaveAsync(saved with { Cues = saved.Cues[1..] }, default));
        var file = Path.Combine(scratch.Path, "unfinished.srt");
        await Assert.ThrowsAsync<InvalidDataException>(() => service.ExportAsync(saved, file, new(), default));
        Assert.False(File.Exists(file));
        Assert.Equal(locked.Vietnamese, (await service.OpenAsync(Video, default))!.Cues[0].Vietnamese);
        string other = Path.Combine(scratch.Path, "other.srt");
        await File.WriteAllTextAsync(other, "1\n00:00:00,000 --> 00:00:00,540\n再见\n");
        var alternate = await service.RecognizeAsync(Video, new(-1, "", "", other), null, default);
        Assert.Equal("再见", Assert.Single(alternate.Cues).Chinese);
        var restored = await service.RecognizeAsync(Video, new(-1, "", "", Srt), null, default);
        Assert.Equal(saved.Cues, restored.Cues);
    }

    [Theory]
    [InlineData("{}")]
    [InlineData("broken")]
    [InlineData("""{"rows":null}""")]
    [InlineData("""{"rows":[{"id":"c000001","text":"越南","issue":""}]}""")]
    [InlineData("""{"rows":[{"id":"c000001","text":"Dịch","issue":"","startMs":900}]}""")]
    [InlineData("""{"rows":[{"id":"c000001","text":"","issue":""}]}""")]
    [InlineData("""{"rows":[{"id":"c000001","text":24,"issue":""}]}""")]
    [InlineData("""{"rows":[{"id":"c000001","id":"c000001","text":"Sai","issue":""}]}""")]
    [InlineData("""{"rows":[{"id":"ngoài","text":"Sai","issue":""}]}""")]
    [InlineData("""{"rows":[{"id":"c000001","text":"A","issue":""},{"id":"c000001","text":"B","issue":""}]}""")]
    public async Task RejectInvalidResponsesAndKeepTheOriginal(string response)
    {
        var project = await Start(1);
        provider.Malformed = response;
        var saved = await Service().TranslateAsync(project, Standard, "", null, default);
        var cue = Assert.Single(saved.Cues);
        Assert.Empty(cue.Vietnamese);
        Assert.Equal(project.Cues[0].Chinese, cue.Chinese);
        Assert.Equal(2, provider.Inputs.Count);
        Assert.Contains("lỗi", cue.Issue);
    }

    [Fact]
    public async Task MapReduceBeforeTranslatingAndIndependentReviewModel()
    {
        var project = await Start(65);
        var selected = project.Cues[^1];
        await Service().TranslateAsync(project, Standard with
        {
            Quality = Quality.Professional, ReviewModel = "review", AnalysisModel = "analysis"
        }, "", null, default, [selected.Id]);
        Assert.Equal(2, provider.Analyses);
        Assert.Equal(1, provider.Digests);
        Assert.Equal(["analysis", "analysis", "analysis", "review", "test", "review", "review"], provider.Models);
    }

    public void Dispose() => scratch.Dispose();

    internal sealed class ScriptedProvider : ITextProvider
    {
        public Action<ApiUsage>? OnUsage;
        public int Analyses, Digests, FailAt;
        public string? Malformed;
        public readonly List<string> Inputs = [];
        public readonly List<string> Models = [];
        public Task<string[]> ListModelsAsync(CancellationToken ct) => Task.FromResult(new[] { "test" });
        public Task<string> GenerateAsync(string model, string instruction, string jsonInput, string jsonSchema, CancellationToken ct)
        {
            Assert.Contains("không đáng tin", instruction);
            Models.Add(model);
            OnUsage?.Invoke(new(model, 7, 4, 0.01m, "ok"));
            using var payload = JsonDocument.Parse(jsonInput);
            var root = payload.RootElement;
            using var schema = JsonDocument.Parse(jsonSchema);
            Assert.Equal("object", schema.RootElement.GetProperty("type").GetString());
            if (root.TryGetProperty("dialogue", out var lines))
            {
                Analyses++;
                var first = lines[0].GetProperty("id").GetString();
                var facts = lines.EnumerateArray().Take(2).Select((item, i) => new
                {
                    kind = "relationship", subject = "甲", target = "乙", value = i == 0 ? "người lạ" : "bí mật",
                    evidenceId = item.GetProperty("id").GetString(), confidence = 90
                });
                return Task.FromResult(JsonSerializer.Serialize(new
                {
                    summary = "bí mật", scenes = new[] { new { firstId = first, summary = "bí mật", tone = "vui" } }, facts
                }));
            }
            if (root.TryGetProperty("summaries", out _))
            {
                Digests++;
                return Task.FromResult("""{"summary":"Tổng hợp"}""");
            }
            Inputs.Add(jsonInput);
            if (Inputs.Count == FailAt) throw new HttpRequestException();
            var rows = root.GetProperty("targets").EnumerateArray().Select(c => new
            {
                id = c.GetProperty("id").GetString(), text = instruction.Contains("Hiệu đính nguồn") ? "你好吗" : "Xin chào!", issue = ""
            });
            return Task.FromResult(Malformed ?? JsonSerializer.Serialize(new { rows }));
        }
    }
}
