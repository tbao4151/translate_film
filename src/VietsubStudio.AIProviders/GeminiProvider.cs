using System.Net;
using System.Text;
using System.Text.Encodings.Web;
using System.Text.Json;
using VietsubStudio.Core;

namespace VietsubStudio.AIProviders;

public sealed class GeminiProvider : ITextProvider, IDisposable
{
    private const int OutputLimit = 8192;
    private const int MaxAttempts = 3;
    private readonly HttpClient client;
    private readonly bool textConsent;
    private readonly GenerationBudget budget;
    private readonly Action<ApiUsage> onUsage;
    private readonly SemaphoreSlim gate = new(1, 1);
    private long nextAttemptMs;
    private static readonly JsonDocumentOptions Strict = new() { AllowDuplicateProperties = false };
    // This JSON is sent as UTF-8 over HTTP only. Keep CJK and Vietnamese text compact.
    private static readonly JsonSerializerOptions Wire = new() { Encoder = JavaScriptEncoder.UnsafeRelaxedJsonEscaping };

    public GeminiProvider(string apiKey, bool textConsent, ApiBudget budget, Action<ApiUsage> onUsage,
        HttpMessageHandler? handler = null)
    {
        var key = KeyStore.Validate(apiKey);
        this.textConsent = textConsent;
        this.budget = new GenerationBudget(budget);
        this.onUsage = onUsage ?? throw new ArgumentNullException(nameof(onUsage));
        client = new HttpClient(handler ?? new HttpClientHandler { AllowAutoRedirect = false, UseCookies = false })
        {
            BaseAddress = new Uri("https://generativelanguage.googleapis.com/v1beta/"),
            Timeout = TimeSpan.FromSeconds(90),
            MaxResponseContentBufferSize = 2 * 1024 * 1024
        };
        client.DefaultRequestHeaders.Add("x-goog-api-key", key);
    }

    private static bool IsModelId(string? id) => id is { Length: > 0 and <= 256 }
        && char.IsAsciiLetterOrDigit(id[0])
        && id.All(c => char.IsAsciiLetterOrDigit(c) || c is '.' or '_' or '-');

    public async Task<string[]> ListModelsAsync(CancellationToken ct)
    {
        var models = new SortedSet<string>(StringComparer.Ordinal);
        var pages = new HashSet<string>(StringComparer.Ordinal);
        string? token = null;
        do
        {
            var path = "models?pageSize=100";
            if (token != null)
            {
                if (token.Length > 4096 || pages.Count >= 100 || !pages.Add(token))
                    throw new InvalidDataException("Phân trang danh sách model Gemini không hợp lệ.");
                path += "&pageToken=" + Uri.EscapeDataString(token);
            }

            token = await SendAsync(path, null, null, root =>
            {
                foreach (var item in root.GetProperty("models").EnumerateArray())
                {
                    var name = item.GetProperty("name").GetString();
                    if (name?.StartsWith("models/", StringComparison.Ordinal) == true && IsModelId(name[7..])
                        && item.TryGetProperty("supportedGenerationMethods", out var capabilities)
                        && capabilities.EnumerateArray().Any(m => m.GetString() == "generateContent"))
                        models.Add(name[7..]);
                }
                return root.TryGetProperty("nextPageToken", out var page) ? page.GetString() : null;
            }, ct).ConfigureAwait(false);
        } while (!string.IsNullOrEmpty(token));
        return models.ToArray();
    }

    public async Task<string> GenerateAsync(string model, string instruction, string jsonInput, string jsonSchema,
        CancellationToken ct)
    {
        ct.ThrowIfCancellationRequested();
        if (!textConsent) throw new InvalidOperationException("Chưa cho phép gửi văn bản phim tới Gemini.");
        if (!IsModelId(model)) throw new ArgumentException("Tên model Gemini không hợp lệ.");
        ArgumentException.ThrowIfNullOrWhiteSpace(instruction);
        using var input = JsonDocument.Parse(jsonInput, Strict);
        using var schema = JsonDocument.Parse(jsonSchema, Strict);
        if (schema.RootElement.ValueKind != JsonValueKind.Object ||
            input.RootElement.ValueKind is not (JsonValueKind.Object or JsonValueKind.Array))
            throw new ArgumentException("Dữ liệu đầu vào hoặc lược đồ JSON không hợp lệ.");

        var body = JsonSerializer.SerializeToUtf8Bytes(new
        {
            systemInstruction = new { parts = new[] { new { text = instruction } } },
            contents = new[] { new { role = "user", parts = new[] { new { text = jsonInput } } } },
            generationConfig = new
            {
                maxOutputTokens = OutputLimit,
                responseFormat = new { text = new { mimeType = "APPLICATION_JSON", schema = schema.RootElement } }
            }
        }, Wire);
        return await SendAsync($"models/{model}:generateContent", model, body, ReadCandidate, ct)
            .ConfigureAwait(false);
    }

    private static string ReadCandidate(JsonElement root)
    {
        var candidates = root.GetProperty("candidates");
        if (candidates.GetArrayLength() != 1 || candidates[0].GetProperty("finishReason").GetString() != "STOP")
            throw new InvalidDataException("Gemini đã chặn hoặc chưa trả lời đầy đủ. Kiểm tra lại nhóm câu.");
        var text = new StringBuilder();
        foreach (var part in candidates[0].GetProperty("content").GetProperty("parts").EnumerateArray())
        {
            if (part.TryGetProperty("thought", out var thought) && thought.GetBoolean()) continue;
            text.Append(part.GetProperty("text").GetString());
        }
        var result = text.ToString();
        using var document = JsonDocument.Parse(result, Strict);
        if (document.RootElement.ValueKind is not (JsonValueKind.Object or JsonValueKind.Array))
            throw new InvalidDataException("Gemini trả về JSON không đúng định dạng.");
        return result;
    }

    private async Task<T> SendAsync<T>(string path, string? model, byte[]? body, Func<JsonElement, T> read,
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
                            if (usage != null) usage = budget.Measure(doc.RootElement, usage);
                            return read(doc.RootElement);
                        }
                        catch (Exception e) when (e is JsonException or InvalidOperationException or KeyNotFoundException
                            or InvalidDataException or OverflowException)
                        {
                            if (usage != null) usage = usage with { Status = "invalid-response" };
                            throw new InvalidDataException("Phản hồi Gemini không hợp lệ, bị chặn hoặc bị cắt.");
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
                    if (attempt >= MaxAttempts) throw new TimeoutException("Gemini không phản hồi trong thời gian chờ.");
                }
                catch (HttpRequestException ex) when (ex.StatusCode == null)
                {
                    if (usage != null) usage = usage with { Status = "network" };
                    if (attempt >= MaxAttempts) throw new HttpRequestException("Không thể kết nối với Gemini.");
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

    private static HttpRequestException HttpError(HttpStatusCode code) =>
        new($"Gemini HTTP {(int)code}. " + (code switch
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
