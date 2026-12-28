using System.Net;
using System.Text.Json;
using VietsubStudio.AIProviders;
using VietsubStudio.Core;

namespace VietsubStudio.Tests;

public sealed class CompatibleProviderTests
{
    private static readonly Uri OpenAI = new("https://api.openai.com/v1/");
    private static readonly Uri Router = new("https://openrouter.ai/api/v1/");
    private const string Model = "publisher/model";
    private const string Input = """{"line":"你好"}""";
    private const string Schema = """{"type":"object","properties":{"line":{"type":"string"}},"required":["line"],"additionalProperties":false}""";
    private readonly string key = Guid.NewGuid().ToString("N");
    private readonly List<ApiUsage> events = [];

    private sealed class Handler(Func<HttpRequestMessage, Task<HttpResponseMessage>> send) : HttpMessageHandler
    {
        protected override Task<HttpResponseMessage> SendAsync(HttpRequestMessage request, CancellationToken ct)
            => send(request);
    }

    private static HttpResponseMessage Reply(string body, int status = 200) =>
        new((HttpStatusCode)status) { Content = new StringContent(body) };

    private static HttpResponseMessage Generated(string content = """{"line":"Xin chào"}""",
        string reason = "stop", string? refusal = null, decimal? cost = null) => Reply(JsonSerializer.Serialize(new
    {
        choices = new[] { new { finish_reason = reason, message = new { role = "assistant", content, refusal } } },
        usage = new { prompt_tokens = 100, completion_tokens = 15, completion_tokens_details = new { reasoning_tokens = 5 }, cost }
    }));

    private CompatibleProvider Make(Uri endpoint, Func<HttpRequestMessage, Task<HttpResponseMessage>> send,
        bool consent = true, ApiBudget? budget = null)
        => new(endpoint, key, consent, budget ?? new(1, 2, 1), events.Add, new Handler(send));

    private static Task<string> Generate(CompatibleProvider provider, string model = Model)
        => provider.GenerateAsync(model, "Dịch.", Input, Schema, default);

    [Theory]
    [InlineData("http://api.openai.com/v1/")]
    [InlineData("https://api.openai.com.example.org/v1/")]
    [InlineData("https://api.openai.com@evil.invalid/v1/")]
    [InlineData("https://api.openai.com/v1/?x=1")]
    [InlineData("https://openrouter.ai:8888/api/v1/")]
    [InlineData("https://openrouter.ai/api/v1/../")]
    public void RefusesUnexpectedEndpoint(string address)
        => Assert.Throws<ArgumentException>(() => Make(new Uri(address), _ => throw new Exception()));

    [Theory]
    [InlineData(true)]
    [InlineData(false)]
    public async Task SendsBearerAndStrictSchemaOnlyToSelectedEndpoint(bool router)
    {
        Uri endpoint = router ? Router : OpenAI;
        using var provider = Make(endpoint, async request =>
        {
            Assert.Equal("Bearer", request.Headers.Authorization!.Scheme);
            Assert.Equal(key, request.Headers.Authorization.Parameter);
            Assert.Equal(new Uri(endpoint, "chat/completions"), request.RequestUri);
            Assert.Equal(HttpMethod.Post, request.Method);
            string body = await request.Content!.ReadAsStringAsync();
            Assert.DoesNotContain(key, body);
            using var doc = JsonDocument.Parse(body);
            var root = doc.RootElement;
            Assert.Equal(Model, root.GetProperty("model").GetString());
            Assert.Equal("Dịch.", root.GetProperty("messages")[0].GetProperty("content").GetString());
            Assert.Equal(router ? "system" : "developer", root.GetProperty("messages")[0].GetProperty("role").GetString());
            Assert.Equal(Input, root.GetProperty("messages")[1].GetProperty("content").GetString());
            var schema = root.GetProperty("response_format").GetProperty("json_schema");
            Assert.True(schema.GetProperty("strict").GetBoolean());
            Assert.Equal(Schema, schema.GetProperty("schema").GetRawText());
            Assert.Equal(8192, root.GetProperty("max_completion_tokens").GetInt32());
            Assert.Equal(router, root.TryGetProperty("provider", out var routing));
            if (router)
            {
                Assert.True(routing.GetProperty("require_parameters").GetBoolean());
                Assert.False(routing.GetProperty("allow_fallbacks").GetBoolean());
                Assert.Equal("deny", routing.GetProperty("data_collection").GetString());
                Assert.Equal(2, routing.GetProperty("max_price").GetProperty("completion").GetInt32());
                Assert.Equal(0, routing.GetProperty("max_price").GetProperty("request").GetInt32());
            }
            return Generated(cost: router ? 0.0002m : null);
        });
        Assert.Equal(endpoint.AbsoluteUri, provider.CacheIdentity);
        Assert.Equal("""{"line":"Xin chào"}""", await Generate(provider));
        Assert.Equal(new ApiUsage(Model, 100, 15, router ? 0.0002m : 0.00013m, "ok"), Assert.Single(events));
    }

    [Fact]
    public async Task PreflightNeverSendsFilmWithoutConsentAndBudget()
    {
        using var noConsent = Make(OpenAI, _ => throw new Exception(), false);
        using var noBudget = Make(Router, _ => throw new Exception(), budget: new(0, 0, 0));
        using var tooLow = Make(Router, _ => throw new Exception(), budget: new(1, 1, 0.0001m));
        await Assert.ThrowsAsync<InvalidOperationException>(() => Generate(noConsent));
        await Assert.ThrowsAsync<InvalidOperationException>(() => Generate(noBudget));
        await Assert.ThrowsAsync<InvalidOperationException>(() => Generate(tooLow));
        Assert.Empty(events);
    }

    [Fact]
    public async Task OpenRouterDiscoverySkipsUnsupportedAndAutomaticRoutes()
    {
        using var provider = Make(Router, request =>
        {
            Assert.Equal(HttpMethod.Get, request.Method);
            Assert.Null(request.Content);
            Assert.Equal(new Uri(Router, "models?supported_parameters=structured_outputs"), request.RequestUri);
            return Task.FromResult(Reply("""
                {"data":[{"id":"publisher/model","supported_parameters":["structured_outputs"]},
                         {"id":"publisher/plain","supported_parameters":["response_format"]},
                         {"id":"openrouter/auto"},{"id":"publisher/model:online"}]}
                """));
        }, false, new(0, 0, 0));
        Assert.Equal(Model, Assert.Single(await provider.ListModelsAsync(default)));
        Assert.Empty(events);
    }

    [Fact]
    public async Task OpenAiDiscoveryEscapesCursor()
    {
        int calls = 0;
        using var provider = Make(OpenAI, request =>
        {
            if (++calls == 1) return Task.FromResult(Reply("""{"data":[{"id":"a"}],"has_more":true,"last_id":"a&b"}"""));
            Assert.Equal(new Uri(OpenAI, "models?after=a%26b"), request.RequestUri);
            return Task.FromResult(Reply("""{"data":[{"id":"b"}],"has_more":false}"""));
        });
        Assert.Equal(new[] { "a", "b" }, await provider.ListModelsAsync(default));
    }

    [Theory]
    [InlineData("length", "{}", null)]
    [InlineData("stop", "{}", "refused")]
    [InlineData("stop", "{\"id\":1,\"id\":2}", null)]
    [InlineData("stop", "not json", null)]
    public async Task RejectedAnswersStillRecordUsage(string reason, string content, string? refusal)
    {
        using var provider = Make(OpenAI, _ => Task.FromResult(Generated(content, reason, refusal)));
        await Assert.ThrowsAsync<InvalidDataException>(() => Generate(provider));
        Assert.Equal("invalid-response", Assert.Single(events).Status);
        Assert.Equal(0.00013m, events[0].EstimatedUsd);
    }

    [Fact]
    public async Task RetriesCountAgainstRequestCapAndRedirectIsTerminal()
    {
        using var provider = Make(Router, _ => Task.FromResult(Reply(key + Input, events.Count == 0 ? 429 : 307)),
            budget: new(1, 1, 1, 2));
        var error = await Assert.ThrowsAsync<HttpRequestException>(() => Generate(provider));
        Assert.Equal(HttpStatusCode.TemporaryRedirect, error.StatusCode);
        Assert.DoesNotContain(key, error.ToString());
        await Assert.ThrowsAsync<InvalidOperationException>(() => Generate(provider));
        Assert.Equal(new[] { "http-429", "http-307" }, events.Select(e => e.Status));
    }
}
