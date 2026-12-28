using VietsubStudio.Core;
using VietsubStudio.Media;

namespace VietsubStudio.Tests;

public sealed class MediaTests
{
    private static readonly VideoInfo Landscape = new(3724000, 1920, 1080, "h264", [], []);
    private readonly MediaEngine engine = new();

    [Fact]
    public void SrtRoundTripPreservesLiteralArrowsAndTiming()
    {
        Cue[] cues = [
            new("a", 123, 2001, "左 --> 右", "Rẽ --> phải\n--> Đi tiếp"),
            new("b", 3080, 4200, "慢点", "Từ 00:00:03,080 --> 00:00:04,200")
        ];
        string data = SubtitleFile.Format(cues, Landscape, new(Bilingual: true), false);
        var parsed = SubtitleFile.Parse(data, false, "srt");
        Assert.Equal(cues.Length, parsed.Length);
        for (int i = 0; i < cues.Length; i++)
        {
            Assert.Equal(cues[i].StartMs, parsed[i].StartMs);
            Assert.Equal(cues[i].EndMs, parsed[i].EndMs);
            Assert.Equal(cues[i].Vietnamese + "\n" + cues[i].Chinese, parsed[i].Chinese);
        }
    }

    [Theory]
    [InlineData("2\n00:00:02,000 --> 00:00:03,000")]
    [InlineData("   0:00:02.00-->0:00:03.00")]
    [InlineData("<i>00:00:02,000 --> 00:00:03,000</i>")]
    public void AdditionalTimingLineInSrtDialogueIsRejectedOnReadAndWrite(string timing)
    {
        string text = $"Đi thôi\n{timing}\nChờ tôi";
        var cue = new Cue("a", 0, 1000, "走吧", text);
        Assert.Throws<InvalidDataException>(() =>
            SubtitleFile.Parse("1\n00:00:00,000 --> 00:00:01,000\n" + text, false, "srt"));
        Assert.Throws<InvalidDataException>(() => SubtitleFile.Format([cue], Landscape, new(), false));
        Assert.Throws<InvalidDataException>(() => SubtitleFile.Format(
            [cue with { Chinese = text, Vietnamese = "Đi thôi" }], Landscape, new(Bilingual: true), false));
        Assert.Equal(text, cue.Vietnamese);
    }

    [Fact]
    public void ParseSrtHandlesWhisperZeroIndexAndPreservesMultiline()
    {
        var cues = SubtitleFile.Parse("0\r\n01:02:03,004 --> 01:02:03,405\r\n<i>你好</i>\r\n再见\r\n", false, "whisper:1");
        var cue = Assert.Single(cues);
        Assert.Equal(3723004, cue.StartMs);
        Assert.Equal(3723405, cue.EndMs);
        Assert.Equal("你好\n再见", cue.Chinese);
        Assert.Equal("whisper:1", cue.Origin);
        string output = SubtitleFile.Format([cue with { Vietnamese = "Xin chào" }], Landscape, new(Bilingual: true), false);
        Assert.Equal("Xin chào\n你好\n再见", Assert.Single(SubtitleFile.Parse(output, false, "srt")).Chinese);
    }

    [Fact]
    public void ParseAssHonoursDeclaredColumnsAndEscapesUntrustedStyle()
    {
        var cue = Assert.Single(SubtitleFile.Parse(
            "[Events]\nFormat: End, Start, Text\nDialogue: 0:00:03.50,0:00:00.01,{\\i1}你好,世界\\N再见", true, "ass"));
        Assert.Equal(10, cue.StartMs);
        Assert.Equal(3500, cue.EndMs);
        Assert.Equal("你好,世界\n再见", cue.Chinese);
        var ass = SubtitleFile.Format([cue with { Vietnamese = @"{\p1}A\NB" }], Landscape, new(), true);
        Assert.DoesNotContain(@"{\p1}", ass);
        Assert.Contains("PlayResX: 1280", ass);
        Assert.Contains("｛＼p1｝A＼NB", Assert.Single(SubtitleFile.Parse(ass, true, "ass")).Chinese);
    }

    [Theory]
    [InlineData("00:61:00,000 --> 00:62:00,000\n你好")]
    [InlineData("00:00:01,000 --> 00:00:00,000\n你好")]
    [InlineData("1\n00:00:00,000 --> 00:00:01,000\n2\n00:00:01,000 --> 00:00:02,000\n你好")]
    [InlineData("00:00:00,000 --> 00:00:01,000\n")]
    public void InvalidSubtitleFailsClosed(string data) =>
        Assert.Throws<InvalidDataException>(() => SubtitleFile.Parse(data, false, "srt"));

    [Fact]
    public void RejectsOverlapOutOfRangeAndMissingVietnamese()
    {
        var first = new Cue("1", 0, 900, "你");
        var second = new Cue("2", 700, 1200, "好");
        Assert.Throws<InvalidDataException>(() => SubtitleFile.Validate([first, second], 2000, false));
        Assert.Throws<InvalidDataException>(() => SubtitleFile.Validate([second], 1000, false));
        Assert.Throws<InvalidDataException>(() => SubtitleFile.Validate([first], 1000, true));
    }

    [Fact]
    public void ChunkOverlapHasOneOwnerAndKeepsSeparateRepetitions()
    {
        var cues = new List<Cue>();
        WhisperRecognition.AppendChunk(cues, [new("1", 299000, 300100, "好"), new("2", 300200, 301000, "好")],
            0, 0, 300000, 600000);
        WhisperRecognition.AppendChunk(cues, [new("1", 2000, 3100, "好"), new("2", 3200, 4000, "好")],
            297000, 300000, 600000, 600000);
        Assert.Equal(2, cues.Count);
        Assert.Equal(299000, cues[0].StartMs);
        Assert.Equal(300200, cues[1].StartMs);
        Assert.NotEqual(cues[0].Id, cues[1].Id);
    }

    [Fact]
    public void OppositeTimestampShiftsDoNotLoseAStraddlingUtterance()
    {
        var cues = new List<Cue>();
        WhisperRecognition.AppendChunk(cues, [new("1", 299600, 301000, "好")],
            0, 0, 300000, 600000);
        WhisperRecognition.AppendChunk(cues, [new("1", 2000, 3400, "好")],
            297000, 300000, 600000, 600000);
        Assert.Equal("好", Assert.Single(cues).Chinese);
        Assert.Equal(301000, cues[0].EndMs);
    }

    [Fact]
    public void ConflictingBoundarySpeechRetainsBothAndFlagsForReview()
    {
        var cues = new List<Cue>();
        WhisperRecognition.AppendChunk(cues, [new("1", 299600, 301000, "你好")],
            0, 0, 300000, 600000);
        WhisperRecognition.AppendChunk(cues, [new("1", 2000, 3400, "好吧")],
            297000, 300000, 600000, 600000);
        Assert.Equal(2, cues.Count);
        Assert.All(cues, cue => Assert.StartsWith("ASR", cue.Issue));
        Assert.Equal(cues[0].EndMs, cues[1].StartMs);
        SubtitleFile.Validate([.. cues], 600000, false);
    }

    [Fact]
    public async Task CancellationAndExistingOutputAreSafe()
    {
        using var scratch = new ScratchDirectory();
        string path = Path.Combine(scratch.Path, "source.mp4");
        await File.WriteAllTextAsync(path, "untouched");
        await Assert.ThrowsAsync<IOException>(() => engine.ExportAsync(path, [], path, new(), default));
        await Assert.ThrowsAnyAsync<OperationCanceledException>(() => engine.ProbeAsync(path, new CancellationToken(true)));
        await Assert.ThrowsAnyAsync<InvalidOperationException>(() => engine.ProbeAsync(path, default));
        Assert.Equal("untouched", await File.ReadAllTextAsync(path));
        Assert.Throws<ArgumentException>(() => NativeTool.LocalPath(@"\\server\share\source.mp4"));
    }

    [Fact]
    public async Task ProbeExtractImportAndRenderWithRealFfmpeg()
    {
        using var scratch = new ScratchDirectory();
        string At(string name) => Path.Combine(scratch.Path, name);
        string video = At("phim & '試'.mkv");
        string source = At("zh.srt");
        await File.WriteAllTextAsync(source, "1\n00:00:00,100 --> 00:00:01,900\n你好\n");
        await NativeTool.FfmpegAsync(["-f", "lavfi", "-i", "color=white:s=320x192:r=10:d=2",
            "-f", "lavfi", "-i", "sine=duration=2", "-i", source,
            "-map", "0:v", "-map", "1:a", "-map", "1:a", "-map", "2:s",
            "-c:v", "libx264", "-c:a", "aac", "-c:s", "srt",
            "-metadata:s:a:1", "language=zho", "-metadata:s:s:0", "language=zho", video], default);
        var info = await engine.ProbeAsync(video, default);
        Assert.Equal(320, info.Width);
        byte[] frame = await engine.FrameAsync(video, 500, default);
        Assert.Equal(new byte[] { 137, 80, 78, 71, 13, 10, 26, 10 }, frame[..8]);
        await Assert.ThrowsAnyAsync<OperationCanceledException>(() =>
            engine.FrameAsync(video, 500, new CancellationToken(true)));
        Assert.Equal(2, info.Audio.Length);
        Assert.Equal("zho", info.Audio[1].Language);
        Assert.Equal(3, Assert.Single(info.Subtitles).Index);
        var track = await engine.RecognizeAsync(video, info, new(-1, "", "", SubtitleIndex: 3), scratch.Path, null, default);
        Assert.Equal("track:3", Assert.Single(track).Origin);
        Assert.Equal("你好", track[0].Chinese);

        await File.WriteAllTextAsync(source, "1\n00:00:00,100 --> 00:00:01,900\n早上好\n");
        var imported = await engine.RecognizeAsync(video, info, new(-1, "", "", source, 3), scratch.Path, null, default);
        Assert.Equal("早上好", Assert.Single(imported).Chinese);
        Cue[] translated = [imported[0] with { Vietnamese = "Chào buổi sáng!" }];
        foreach (string ext in new[] { "srt", "ass", "mp4", "mkv" })
        {
            string path = At("kết quả." + ext);
            await engine.ExportAsync(video, translated, path, new(MaskPercent: 15), default);
            Assert.True(new FileInfo(path).Length > 0);
            if (ext is "srt" or "ass")
                Assert.Equal(translated[0].Vietnamese, Assert.Single(await SubtitleFile.ReadAsync(path, ext, default)).Chinese);
            else
            {
                VideoInfo result = await engine.ProbeAsync(path, default);
                Assert.Equal(2, result.Audio.Length);
                if (ext == "mkv") Assert.Equal("vie", Assert.Single(result.Subtitles).Language);
                else
                {
                    Assert.Empty(result.Subtitles);
                    await NativeTool.FfmpegAsync(["-ss", "1", "-i", path, "-frames:v", "1", "-pix_fmt", "gray",
                        "-f", "rawvideo", At("frame.raw")], default);
                    byte[] pixels = await File.ReadAllBytesAsync(At("frame.raw"));
                    Assert.True(pixels[0] > 200);
                    Assert.True(pixels[^1] < 30);
                }
            }
        }
        Assert.Empty(Directory.GetFiles(scratch.Path, ".partial-*"));
    }

    [Theory]
    [InlineData(5)]
    [InlineData(30)]
    [InlineData(90)]
    [InlineData(121)]
    public async Task LongSyntheticVideoKeepsLastCueAfterRemux(int minutes)
    {
        using var scratch = new ScratchDirectory();
        string video = Path.Combine(scratch.Path, "synthetic.mp4");
        string output = Path.Combine(scratch.Path, "soft.mkv");
        long duration = minutes * 60000L;
        await NativeTool.FfmpegAsync(["-f", "lavfi", "-i", $"color=s=64x64:r=1/10:d={minutes * 60}",
            "-c:v", "libx264", "-bf", "0", video], default);
        var info = await engine.ProbeAsync(video, default);
        Assert.Equal(duration, info.DurationMs);
        await engine.ExportAsync(video, [new("1", duration - 1500, duration - 100, "再见", "Hẹn gặp lại")], output,
            new(Bilingual: true), default);
        var rendered = await engine.ProbeAsync(output, default);
        Assert.Equal(duration, rendered.DurationMs);
        var options = new RecognitionOptions(-1, "", "", SubtitleIndex: Assert.Single(rendered.Subtitles).Index);
        var cues = await engine.RecognizeAsync(output, rendered, options, scratch.Path, null, default);
        Assert.Equal(duration - 1500, Assert.Single(cues).StartMs);
        Assert.Contains("再见", cues[0].Chinese);
    }
}
