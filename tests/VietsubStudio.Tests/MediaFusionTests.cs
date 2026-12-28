using VietsubStudio.Core;
using VietsubStudio.Media;

namespace VietsubStudio.Tests;

public sealed class MediaFusionTests
{
    private static Cue Speech(long from, long to, string text) =>
        new($"c{from:D6}", from, to, text, Origin: "whisper:3");

    [Theory]
    [InlineData("srt")]
    [InlineData("ass")]
    [InlineData("track:7")]
    public void AddsOnlyGapsWithStableDistinctIdsAndPreservesConfirmedSources(string origin)
    {
        Cue[] source = [
            new("c000001", 1000, 2000, "下雨了。", "Mưa rồi.", true, origin),
            new("c000002", 4000, 5000, "回家吧", Origin: origin)
        ];
        Cue[] speech = [
            Speech(0, 1000, "走吧"), Speech(1000, 2000, "下雨了"),
            Speech(2200, 3900, "快跑"), Speech(4100, 4900, "回家吧！"), Speech(5000, 5800, "好")
        ];
        var merged = SourceFusion.Merge(source, speech, 6000, default);
        SubtitleQuality.Validate(merged, 6000);
        Assert.Equal(5, merged.Length);
        Assert.Equal(source[0], merged[1]);
        Assert.Equal(source[1], merged[3]);
        Assert.Equal("a000003", merged[2].Id);
        Assert.Equal(2200, merged[2].StartMs);
        Assert.Equal(3900, merged[2].EndMs);
        Assert.All(merged.Where(c => c.Origin == "whisper:3"), c => Assert.StartsWith("ASR", c.Issue));
        Assert.Equal(merged, SourceFusion.Merge(source, speech, 6000, default));
    }

    [Fact]
    public void PartialOverlapWithoutWordTimestampsDoesNotFabricateAnotherCue()
    {
        var original = new Cue("keep", 900, 1200, "你好", "Chào.", true, "srt", "Đã xác nhận");
        Cue[] speech = [Speech(100, 1700, "你好，你去哪儿？")];
        var cue = Assert.Single(SourceFusion.Merge([original], speech, 2000, default));
        Assert.Equal(original, cue with { Issue = original.Issue });
        Assert.StartsWith("ASR", cue.Issue);
        Assert.Contains("một phần", cue.Issue);
        Assert.Contains("whisper:3", cue.Issue);
        Assert.Contains(original.Issue, cue.Issue);
    }

    [Fact]
    public void ConflictsFlagAllOverlappingSourcesAndKeepLaterSpeech()
    {
        Cue[] source = [new("1", 100, 1000, "他来了"), new("2", 1000, 2000, "快走")];
        Cue[] speech = [Speech(100, 1100, "我来了"), Speech(1100, 2300, "别走"), Speech(2450, 3000, "等一下")];
        var merged = SourceFusion.Merge(source, speech, 3000, default);
        Assert.Equal(3, merged.Length);
        Assert.Contains("khác phụ đề", merged[0].Issue);
        Assert.Contains("khác phụ đề", merged[1].Issue);
        Assert.Equal("等一下", merged[2].Chinese);
        Assert.Equal(2450, merged[2].StartMs);
    }

    [Fact]
    public void SplitOrJoinedSpeechWithSameTextDoesNotCreateConflicts()
    {
        Cue[] source = [
            new("1", 150, 1000, "好，走吧"), new("2", 1100, 1500, "等"), new("3", 1600, 2100, "一下！")
        ];
        Cue[] speech = [Speech(0, 500, "好"), Speech(500, 1100, "走吧"), Speech(1150, 2000, "等一下")];
        Assert.Equal(source, SourceFusion.Merge(source, speech, 3000, default));
    }

    [Fact]
    public void IgnoresTimestampJitterAndNoiseButKeepsLaterRepetitions()
    {
        Cue[] source = [new("1", 1000, 1500, "走吧！"), new("2", 5000, 6000, "好")];
        Cue[] speech = [
            Speech(0, 800, "走吧"), Speech(1600, 2000, "走吧"), Speech(2200, 2800, "走吧"),
            Speech(3000, 3600, "[BLANK_AUDIO]"), Speech(4700, 4950, "好")
        ];
        var merged = SourceFusion.Merge(source, speech, 6000, default);
        Assert.Equal([1000L, 2200L, 4700L, 5000L], merged.Select(c => c.StartMs).ToArray());
        Assert.Equal(source, SourceFusion.Merge(source, [], 6000, default));
    }

    [Fact]
    public void BadInputsAndCancellationDoNotMutateSource()
    {
        var source = new Cue("1", 0, 1000, "你好");
        Assert.Throws<InvalidDataException>(() => SourceFusion.Merge([source], [Speech(50, 2000, "坏")], 1900, default));
        Assert.Throws<OperationCanceledException>(() => SourceFusion.Merge([source], [], 1900, new CancellationToken(true)));
        Assert.Empty(source.Issue);
    }

    [Fact]
    public async Task RealSilentTrackLeavesEmbeddedSubtitleAloneAndCachesSilence()
    {
        using var folder = new ScratchDirectory();
        string video = Path.Combine(folder.Path, "quiet.mkv");
        string path = Path.Combine(folder.Path, "zh.srt");
        string model = Path.Combine(folder.Path, "unused.bin");
        await File.WriteAllTextAsync(path, "1\n00:00:00,100 --> 00:00:01,000\n你好\n");
        // A silent PCM chunk must be rejected before the model can be opened.
        await File.WriteAllTextAsync(model, "invalid model");
        await NativeTool.FfmpegAsync(["-f", "lavfi", "-i", "color=s=64x64:r=5:d=2",
            "-f", "lavfi", "-i", "anullsrc=r=16000:cl=mono:d=2", "-i", path,
            "-map", "0:v", "-map", "1:a", "-map", "2:s", "-c:v", "libx264", "-c:a", "pcm_s16le",
            "-c:s", "srt", video], default);
        var engine = new MediaEngine();
        var info = await engine.ProbeAsync(video, default);
        var options = new RecognitionOptions(1, "", model, SubtitleIndex: 2, CheckCoverage: true);
        string cache = Path.Combine(folder.Path, "whisper");
        try
        {
            var result = await engine.RecognizeAsync(video, info, options, folder.Path, null, default);
            Assert.Equal("track:2", Assert.Single(result).Origin);
            Assert.Equal("你好", result[0].Chinese);
            Assert.Empty(result[0].Issue);
            Assert.Single(Directory.GetFiles(cache, "*.json", SearchOption.AllDirectories));
        }
        finally
        {
            if (Directory.Exists(cache)) Directory.Delete(cache, recursive: true);
        }
    }

    [Fact]
    public async Task CoverageIsOptInAndRequiresTheSelectedAudioStream()
    {
        using var folder = new ScratchDirectory();
        var engine = new MediaEngine();
        string path = Path.Combine(folder.Path, "source.srt");
        await File.WriteAllTextAsync(path, "1\n00:00:00,000 --> 00:00:01,000\n你好\n");
        var info = new VideoInfo(4000, 256, 128, "h264", [], []);
        var options = new RecognitionOptions(-1, "", "", path);
        var source = await engine.RecognizeAsync("video.mp4", info, options, folder.Path, null, default);
        Assert.Equal("srt", Assert.Single(source).Origin);
        await Assert.ThrowsAsync<InvalidDataException>(() => engine.RecognizeAsync(
            "video.mp4", info, options with { CheckCoverage = true }, folder.Path, null, default));
    }
}
