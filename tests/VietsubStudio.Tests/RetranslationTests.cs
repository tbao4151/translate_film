using VietsubStudio.Core;
using VietsubStudio.Translation;

namespace VietsubStudio.Tests;

public sealed class RetranslationTests
{
    private static readonly Project Film = new("test.mp4", new(3000, 160, 90, "h264", [], []),
        [new("a", 0, 1000, "你好吗"), new("b", 1000, 2000, "你好", "Đã duyệt", Locked: true)], 1);
    private static readonly TranslationOptions Options = new("translate", true, new(0, 0, 0),
        Quality.Professional, "analysis", "review");

    [Theory]
    [InlineData(Quality.Fast, 1)]
    [InlineData(Quality.Balanced, 2)]
    [InlineData(Quality.Professional, 4)]
    public async Task ExplicitLineOrSceneRefreshesAllLinePassesButRetainsAutomaticCheckpoints(Quality quality, int passes)
    {
        var provider = new WorkflowTests.ScriptedProvider();
        var memory = new Memory();
        var translator = new FilmTranslator(provider, memory);
        var options = Options with { Quality = quality };
        await translator.TranslateAsync(Film, options, null, default);
        var translated = Film with { Cues = [Assert.Single(memory.Batch), Film.Cues[1]] };

        await translator.TranslateAsync(translated, options, null, default, ["a"]);
        Assert.Equal(2 * passes, provider.Inputs.Count);
        await translator.TranslateAsync(translated, options, null, default, ["a", "b"]);
        Assert.Equal("a", Assert.Single(memory.Batch).Id);
        Assert.Equal(3 * passes, provider.Inputs.Count);

        await translator.TranslateAsync(Film, options, null, default);
        Assert.Equal(3 * passes, provider.Inputs.Count);
        Assert.Equal(1, provider.Analyses);
        Assert.Equal(1 + passes, memory.Writes);
    }

    [Fact]
    public async Task AutomaticResumeRetriesFailedReviewWithoutRepeatingTranslation()
    {
        var provider = new WorkflowTests.ScriptedProvider { FailAt = 3 };
        var memory = new Memory();
        await Assert.ThrowsAsync<HttpRequestException>(() =>
            new FilmTranslator(provider, memory).TranslateAsync(Film, Options, null, default));
        Assert.Empty(memory.Batch);
        provider.Models.Clear();

        await new FilmTranslator(provider, memory).TranslateAsync(Film, Options, null, default);
        Assert.Equal(["review", "review"], provider.Models);
        Assert.Equal("Xin chào!", Assert.Single(memory.Batch).Vietnamese);
    }

    private sealed class Memory : IFilmMemory
    {
        private readonly Dictionary<string, string> cache = [];
        public int Writes { get; private set; }
        public IReadOnlyList<Cue> Batch { get; private set; } = [];
        public string? Find(string fingerprint) => cache.GetValueOrDefault(fingerprint);
        public void Remember(string fingerprint, string response)
        {
            cache[fingerprint] = response;
            Writes++;
        }

        public void StoreAnalysis(FilmAnalysis analysis) { }
        public void StoreBatch(IReadOnlyList<Cue> batch) => Batch = batch;
    }
}
