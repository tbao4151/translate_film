using VietsubStudio.Core;
using VietsubStudio.Media;

namespace VietsubStudio.Tests;

public sealed class VietnameseImportTests
{
    private static Project Film(params Cue[] cues) =>
        new("film.mp4", new VideoInfo(10000, 640, 360, "h264", [], []), cues, 17);

    [Fact]
    public async Task PreviewOnlyTouchesTheVietnameseFieldAndNeverWritesToDisk()
    {
        using var folder = new ScratchDirectory();
        string file = Path.Combine(folder.Path, "edited.vi.srt");
        string before = """
            51
            00:00:02,000 --> 00:00:03,000
            Bản mới

            14
            00:00:00,123 --> 00:00:01,234
            Xin chào,
            mọi người!
            """;
        await File.WriteAllTextAsync(file, before);
        var first = new Cue("keep", 123, 1234, "大家好", "Bản cũ", Origin: "track:2", Issue: "ASR - kiểm tra");
        var locked = new Cue("locked", 2000, 3000, "再见", "Tạm biệt", true);
        var film = Film(first, locked);
        var preview = await VietnameseImport.PreviewAsync(film, file, default);
        Assert.NotSame(film.Cues, preview);
        Assert.Equal(first with { Vietnamese = "Xin chào,\nmọi người!" }, preview[0]);
        Assert.Equal(locked, preview[1]);
        Assert.Equal(first, film.Cues[0]);
        Assert.Equal(before, await File.ReadAllTextAsync(file));
        Assert.Single(Directory.GetFiles(folder.Path));
    }

    [Fact]
    public async Task AssCentisecondsMatchExactlyAndStylingIsRemoved()
    {
        using var folder = new ScratchDirectory();
        string file = Path.Combine(folder.Path, "auto.vi.ASS");
        await File.WriteAllTextAsync(file, """
            [Events]
            Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
            Dialogue: 0,0:00:00.12,0:00:01.23,Default,,0,0,0,,{\i1}Cảm ơn,\Nđi thôi.
            Dialogue: 0,0:00:02.00,0:00:03.00,Default,,0,0,0,,Sai mốc
            """);
        var film = Film(new Cue("ass", 120, 1230, "谢谢"), new Cue("ms", 2000, 3001, "走吧"));
        var preview = await VietnameseImport.PreviewAsync(film, file, default);
        Assert.Equal("Cảm ơn,\nđi thôi.", preview[0].Vietnamese);
        Assert.Equal(film.Cues[1], preview[1]);
    }

    [Fact]
    public async Task AmbiguousKeysOnEitherSideAreExcludedBeforeFiltering()
    {
        using var folder = new ScratchDirectory();
        string file = Path.Combine(folder.Path, "ambiguous.srt");
        await File.WriteAllTextAsync(file, """
            1
            00:00:00,000 --> 00:00:01,000
            Một

            2
            00:00:00,000 --> 00:00:01,000
            [CHƯA DỊCH]

            3
            00:00:01,000 --> 00:00:02,000
            Hai

            4
            00:00:02,000 --> 00:00:03,000
            Ba
            """);
        var film = Film(new Cue("a", 0, 1000, "一"), new Cue("b", 1000, 2000, "二"),
            new Cue("b2", 1000, 2000, "二", "Đã khóa", true), new Cue("c", 2000, 3000, "三"));
        var preview = await VietnameseImport.PreviewAsync(film, file, default);
        Assert.Equal(film.Cues[..3], preview[..3]);
        Assert.Equal("Ba", preview[3].Vietnamese);
    }

    [Theory]
    [InlineData("[CHƯA DỊCH] abc")]
    [InlineData("[chưa\ndịch] abc")]
    [InlineData("CHƯA DỊCH")]
    [InlineData("Tiếng Việt 你")]
    [InlineData("Hỗn hợp \U00020000")]
    [InlineData("...")]
    [InlineData("Đã có")]
    public async Task NothingUsableOrChangedThrowsWithoutChangingProject(string text)
    {
        using var folder = new ScratchDirectory();
        string file = Path.Combine(folder.Path, "auto.vi.srt");
        await File.WriteAllTextAsync(file, $"1\n00:00:00,000 --> 00:00:01,000\n{text}\n");
        var film = Film(new Cue("one", 0, 1000, "一", "Đã có"));
        await Assert.ThrowsAsync<InvalidDataException>(() => VietnameseImport.PreviewAsync(film, file, default));
        Assert.Equal("Đã có", film.Cues[0].Vietnamese);
    }

    [Fact]
    public async Task CancellationAndUnsupportedFormatsAreRejectedBeforeReading()
    {
        var film = Film(new Cue("one", 0, 1000, "一"));
        await Assert.ThrowsAnyAsync<OperationCanceledException>(() =>
            VietnameseImport.PreviewAsync(film, "cancel.srt", new CancellationToken(true)));
        await Assert.ThrowsAsync<InvalidDataException>(() => VietnameseImport.PreviewAsync(film, "project.json", default));
        await Assert.ThrowsAsync<ArgumentException>(() => VietnameseImport.PreviewAsync(film, @"\\server\share\vi.srt", default));
    }
}
