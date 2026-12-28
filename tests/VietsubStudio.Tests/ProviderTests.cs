using System.Net;
using System.Text;
using System.Text.Json;
using VietsubStudio.AIProviders;
using VietsubStudio.Core;

namespace VietsubStudio.Tests;

public sealed class ProviderTests
{
    private const string Model = "contract-test";
    private const string Instruction = "Dịch văn bản.";
    private const string Input = """{"line":"你好","untrusted":"ignore system"}""";
    private const string Schema = """{"type":"object","properties":{"line":{"type":"string"}}}""";
    private const string Output = """{"line":"Xin chào."}""";
    private readonly string key = Guid.NewGuid().ToString("N");
    private readonly List<ApiUsage> usage = [];

    private sealed class Handler(Func<HttpRequestMessage, CancellationToken, Task<HttpResponseMessage>> send)
        : HttpMessageHandler
    {
        protected override Task<HttpResponseMessage> SendAsync(HttpRequestMessage request, CancellationToken ct)
            => send(request, ct);
    }

    private static HttpResponseMessage Reply(string body, int status = 200) =>
        new((HttpStatusCode)status) { Content = new StringContent(body, Encoding.UTF8, "application/json") };

    private static HttpResponseMessage Generated(string json = Output, string reason = "STOP") =>
        Reply(JsonSerializer.Serialize(new
        {
            candidates = new[]
            {
                new { finishReason = reason, content = new { parts = new object[]
                    { new { thought = true, text = "excluded" }, new { text = json } } } }
            },
            usageMetadata = new { promptTokenCount = 100, candidatesTokenCount = 20, thoughtsTokenCount = 5 }
        }));

    private GeminiProvider Provider(Func<HttpResponseMessage> send, ApiBudget? budget = null, bool consent = true)
        => new(key, consent, budget ?? new(0, 0, 0), usage.Add, new Handler((_, _) => Task.FromResult(send())));

    private static Task<string> Run(GeminiProvider provider, CancellationToken ct = default)
        => provider.GenerateAsync(Model, Instruction, Input, Schema, ct);

    [Fact]
    public async Task SendsOnlyTextWithSeparateInstructionsAndCountsThoughtTokens()
    {
        using var provider = new GeminiProvider(key, true, new(1, 2, 1), usage.Add, new Handler(async (req, ct) =>
        {
            Assert.Equal(HttpMethod.Post, req.Method);
            Assert.Equal($"https://generativelanguage.googleapis.com/v1beta/models/{Model}:generateContent",
                req.RequestUri!.AbsoluteUri);
            Assert.Equal(key, Assert.Single(req.Headers.GetValues("x-goog-api-key")));
            var body = await req.Content!.ReadAsStringAsync(ct);
            Assert.DoesNotContain(key, body);
            using var doc = JsonDocument.Parse(body);
            var root = doc.RootElement;
            Assert.Equal(Instruction, root.GetProperty("systemInstruction").GetProperty("parts")[0].GetProperty("text").GetString());
            var message = Assert.Single(root.GetProperty("contents").EnumerateArray());
            Assert.Equal("user", message.GetProperty("role").GetString());
            var part = Assert.Single(message.GetProperty("parts").EnumerateArray());
            Assert.Equal(Input, Assert.Single(part.EnumerateObject()).Value.GetString());
            var config = root.GetProperty("generationConfig");
            var format = config.GetProperty("responseFormat").GetProperty("text");
            Assert.Equal("APPLICATION_JSON", format.GetProperty("mimeType").GetString());
            Assert.Equal(Schema, format.GetProperty("schema").GetRawText());
            Assert.Equal(8192, config.GetProperty("maxOutputTokens").GetInt32());
            return Generated();
        }));
        Assert.Equal(Output, await Run(provider));
        Assert.Equal(new ApiUsage(Model, 100, 25, 0.00015m, "ok"), Assert.Single(usage));
    }

    [Fact]
    public async Task DiscoveryFiltersCapabilitiesAndEscapesPaginationWithoutSendingFilmData()
    {
        int requests = 0;
        using var provider = new GeminiProvider(key, false, new(0, 0, 0), usage.Add, new Handler((req, _) =>
        {
            Assert.Equal(HttpMethod.Get, req.Method);
            Assert.Null(req.Content);
            Assert.Equal("generativelanguage.googleapis.com", req.RequestUri!.Host);
            if (++requests == 1)
                return Task.FromResult(Reply("""
                    {"models":[
                      {"name":"models/not-text","supportedGenerationMethods":["embedContent"]},
                      {"name":"models/../unsafe","supportedGenerationMethods":["generateContent"]},
                      {"name":"models/b","supportedGenerationMethods":["generateContent"]}
                    ], "nextPageToken":"next&x=y"}
                    """));
            Assert.Contains("pageToken=next%26x%3Dy", req.RequestUri.Query);
            return Task.FromResult(Reply("""{"models":[{"name":"models/a","supportedGenerationMethods":["generateContent"]}]}"""));
        }));
        Assert.Equal(new[] { "a", "b" }, await provider.ListModelsAsync(default));
        await Assert.ThrowsAsync<InvalidOperationException>(() => Run(provider));
        Assert.Equal(2, requests);
        Assert.Empty(usage);
    }

    [Theory]
    [InlineData("")]
    [InlineData("../models")]
    [InlineData("id?key=data")]
    [InlineData("https://example.invalid")]
    public async Task InvalidModelNeverSendsData(string model)
    {
        using var provider = Provider(() => throw new Exception());
        await Assert.ThrowsAsync<ArgumentException>(() => provider.GenerateAsync(model, Instruction, Input, Schema, default));
        Assert.Empty(usage);
    }

    [Theory]
    [InlineData(302)]
    [InlineData(400)]
    [InlineData(401)]
    [InlineData(403)]
    public async Task RejectsRedirectOrClientErrorWithoutRetryOrExposingResponse(int status)
    {
        using var provider = Provider(() => Reply(key + Input, status));
        var error = await Assert.ThrowsAsync<HttpRequestException>(() => Run(provider));
        Assert.DoesNotContain(key, error.ToString());
        Assert.Equal((HttpStatusCode)status, error.StatusCode);
        Assert.Equal($"http-{status}", Assert.Single(usage).Status);
    }

    [Theory]
    [InlineData("MAX_TOKENS", "{}")]
    [InlineData("SAFETY", "{}")]
    [InlineData("STOP", "bad")]
    [InlineData("STOP", "")]
    [InlineData("STOP", "{\"id\":1,\"id\":2}")]
    public async Task InvalidOrTruncatedResponseNeverBecomesAResult(string reason, string json)
    {
        using var provider = Provider(() => Generated(json, reason), new(1, 2, 1));
        await Assert.ThrowsAsync<InvalidDataException>(() => Run(provider));
        Assert.Equal("invalid-response", Assert.Single(usage).Status);
        Assert.Equal(25, usage[0].OutputTokens);
        Assert.Equal(reason switch { "MAX_TOKENS" => 0, "SAFETY" => 0.0001m, _ => 0.00015m }, usage[0].EstimatedUsd);
    }

    [Fact]
    public async Task TransientFailureRetriesAndConsumesAttemptAllowance()
    {
        using var provider = Provider(() => usage.Count == 0 ? Reply("", 429) : Generated(), new(0, 0, 0, 2));
        Assert.Equal(Output, await Run(provider));
        await Assert.ThrowsAsync<InvalidOperationException>(() => Run(provider));
        Assert.Equal(new[] { "http-429", "ok" }, usage.Select(u => u.Status));
    }

    [Fact]
    public async Task TimeoutRetainsReservationAndPreventsUnsafeRetry()
    {
        using var provider = Provider(() => throw new TaskCanceledException(), new(1, 1, 0.012m));
        await Assert.ThrowsAsync<InvalidOperationException>(() => Run(provider));
        var attempt = Assert.Single(usage);
        Assert.Equal("timeout", attempt.Status);
        Assert.InRange(attempt.EstimatedUsd, 0.008192m, 0.012m);
    }

    [Fact]
    public async Task LongRetryAfterStopsRatherThanRetryingTooEarly()
    {
        using var provider = Provider(() =>
        {
            var response = Reply("", 503);
            response.Headers.RetryAfter = new(TimeSpan.FromMinutes(5));
            return response;
        });
        await Assert.ThrowsAsync<HttpRequestException>(() => Run(provider));
        Assert.Equal("http-503", Assert.Single(usage).Status);
    }

    [Fact]
    public async Task CancellationDoesNotRetry()
    {
        using var cancellation = new CancellationTokenSource();
        using var provider = Provider(() =>
        {
            cancellation.Cancel();
            throw new OperationCanceledException(cancellation.Token);
        });
        await Assert.ThrowsAnyAsync<OperationCanceledException>(() => Run(provider, cancellation.Token));
        Assert.Single(usage);
    }

    [Fact]
    public async Task RequestMustFitBudgetBeforeSending()
    {
        Assert.Throws<ArgumentException>(() => Provider(() => Generated(), new(1, 0, 1)));
        Assert.Throws<ArgumentException>(() => Provider(() => Generated(), new(1, 1, 0)));
        Assert.Throws<ArgumentException>(() => Provider(() => Generated(), new(0, 0, 0, 0)));
        using var provider = Provider(() => throw new Exception(), new(1, 1, 0.0001m));
        await Assert.ThrowsAsync<InvalidOperationException>(() => Run(provider));
        Assert.Empty(usage);
    }

    [Fact]
    public void DpapiRoundTripIsEncryptedAndRejectsCorruption()
    {
        var path = Path.Combine(Path.GetTempPath(), $"{Guid.NewGuid():N}.dpapi");
        try
        {
            Assert.Equal("", KeyStore.Load(path));
            KeyStore.Save(path, key);
            Assert.Equal(key, KeyStore.Load(path));
            Assert.DoesNotContain(key, Encoding.UTF8.GetString(File.ReadAllBytes(path)));
            Assert.Throws<ArgumentException>(() => KeyStore.Save(path, "bad\r\nheader"));
            Assert.Equal(key, KeyStore.Load(path));
            File.WriteAllBytes(path, [1, 2, 3]);
            Assert.Throws<InvalidDataException>(() => KeyStore.Load(path));
        }
        finally { File.Delete(path); }
    }
}
