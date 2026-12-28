using System.Net;
using System.Net.Http.Headers;
using System.Text.Encodings.Web;
using System.Text.Json;
using VietsubStudio.Core;

namespace VietsubStudio.AIProviders;

internal sealed class ProviderTransport : IDisposable
{
    internal const int OutputLimit = 8192;
    private const int MaxAttempts = 3;
    private readonly HttpClient client;
    private readonly string service;
    private readonly GenerationBudget budget;
    private readonly Func<JsonElement, ApiUsage, ApiUsage> measure;
    private readonly Action<ApiUsage> onUsage;
    private readonly SemaphoreSlim gate = new(1, 1);
    private long nextAttemptMs;
    internal static readonly JsonDocumentOptions Strict = new() { AllowDuplicateProperties = false };
    // Only used for UTF-8 HTTP bodies, never embedded into HTML.
    private static readonly JsonSerializerOptions Wire = new()
    {
        Encoder = JavaScriptEncoder.UnsafeRelaxedJsonEscaping,
        DefaultIgnoreCondition = System.Text.Json.Serialization.JsonIgnoreCondition.WhenWritingNull
    };

    internal ProviderTransport(string service, Uri endpoint, Action<HttpRequestHeaders> authorize,
        GenerationBudget budget, Func<JsonElement, ApiUsage, ApiUsage> measure, Action<ApiUsage> onUsage,
        HttpMessageHandler? handler)
    {
        this.service = service;
        this.budget = budget;
        this.measure = measure;
        this.onUsage = onUsage ?? throw new ArgumentNullException(nameof(onUsage));
        client = new HttpClient(handler ?? new HttpClientHandler { AllowAutoRedirect = false, UseCookies = false })
        {
            BaseAddress = endpoint,
            Timeout = TimeSpan.FromSeconds(90),
            MaxResponseContentBufferSize = 2 * 1024 * 1024
        };
        authorize(client.DefaultRequestHeaders);
    }

    internal static byte[] BuildRequest(string instruction, string jsonInput, string jsonSchema,
        Func<JsonElement, object> makePayload)
    {
        ArgumentException.ThrowIfNullOrWhiteSpace(instruction);
        using var input = JsonDocument.Parse(jsonInput, Strict);
        using var schema = JsonDocument.Parse(jsonSchema, Strict);
        if (schema.RootElement.ValueKind != JsonValueKind.Object ||
            input.RootElement.ValueKind is not (JsonValueKind.Object or JsonValueKind.Array))
            throw new ArgumentException("Dữ liệu đầu vào hoặc lược đồ JSON không hợp lệ.");
        return JsonSerializer.SerializeToUtf8Bytes(makePayload(schema.RootElement), Wire);
    }

    internal async Task<T> SendAsync<T>(string path, string? model, byte[]? body, Func<JsonElement, T> read,
        CancellationToken ct)
    {
        await gate.WaitAsync(ct).ConfigureAwait(false);
        try
        {
            for (var attempt = 1; ; attempt++)
            {
                var delay = nextAttemptMs - Environment.TickCount64;
                if (delay > 0) await Task.Delay(TimeSpan.FromMilliseconds(delay), ct).ConfigureAwait(false);
                ct.ThrowIfCancellationRequested();
                using var request = new HttpRequestMessage(body == null ? HttpMethod.Get : HttpMethod.Post, path);
                if (body != null)
                {
                    request.Content = new ByteArrayContent(body);
                    request.Content.Headers.ContentType = new("application/json");
                }
                var usage = body == null ? null : budget.Begin(model!, body.Length, OutputLimit);
                var backoff = TimeSpan.FromMilliseconds((1000 << (attempt - 1)) + Random.Shared.Next(500));
                nextAttemptMs = Environment.TickCount64 + 1000;
                try
                {
                    using var response = await client.SendAsync(request, ct).ConfigureAwait(false);
                    if (response.IsSuccessStatusCode)
                    {
                        try
                        {
                            var bytes = await response.Content.ReadAsByteArrayAsync(ct).ConfigureAwait(false);
                            using var doc = JsonDocument.Parse(bytes, Strict);
                            if (usage != null) usage = measure(doc.RootElement, usage);
                            return read(doc.RootElement);
                        }
                        catch (Exception e) when (e is JsonException or InvalidOperationException or KeyNotFoundException
                            or InvalidDataException or OverflowException)
                        {
                            if (usage != null) usage = usage with { Status = "invalid-response" };
                            throw new InvalidDataException($"Phản hồi {service} không hợp lệ, bị chặn hoặc bị cắt.");
                        }
                    }

                    int status = (int)response.StatusCode;
                    if (usage != null) usage = new(usage.Model, 0, 0, 0, $"http-{status}");
                    var retry = response.Headers.RetryAfter;
                    var wait = retry?.Delta ?? (retry?.Date - DateTimeOffset.UtcNow);
                    if (wait > backoff) backoff = wait.Value;
                    if (attempt >= MaxAttempts || status is not (408 or 429 or >= 500 and <= 599)
                        || backoff > TimeSpan.FromSeconds(60))
                        throw HttpError(response.StatusCode);
                }
                catch (OperationCanceledException)
                {
                    if (ct.IsCancellationRequested)
                    {
                        if (usage != null) usage = usage with { Status = "cancelled" };
                        throw;
                    }
                    if (usage != null) usage = usage with { Status = "timeout" };
                    if (attempt >= MaxAttempts) throw new TimeoutException($"{service} không phản hồi trong thời gian chờ.");
                }
                catch (HttpRequestException ex) when (ex.StatusCode == null)
                {
                    if (usage != null) usage = usage with { Status = "network" };
                    if (attempt >= MaxAttempts) throw new HttpRequestException($"Không thể kết nối với {service}.");
                }
                finally
                {
                    if (usage != null)
                    {
                        budget.Complete(usage);
                        onUsage(usage);
                    }
                }
                await Task.Delay(backoff, ct).ConfigureAwait(false);
            }
        }
        finally { gate.Release(); }
    }

    private HttpRequestException HttpError(HttpStatusCode code) =>
        new($"{service} HTTP {(int)code}. " + (code switch
        {
            HttpStatusCode.BadRequest => "Kiểm tra khóa, model và hỗ trợ đầu ra JSON.",
            HttpStatusCode.Unauthorized or HttpStatusCode.Forbidden => "Kiểm tra khóa API và quyền truy cập.",
            HttpStatusCode.NotFound => "Hãy tải lại danh sách model.",
            HttpStatusCode.TooManyRequests => "Đã chạm giới hạn yêu cầu hoặc hạn ngạch. Hãy thử lại sau.",
            _ => "Hãy kiểm tra dịch vụ trước khi thử lại."
        }), null, code);

    public void Dispose()
    {
        client.Dispose();
        gate.Dispose();
    }
}
