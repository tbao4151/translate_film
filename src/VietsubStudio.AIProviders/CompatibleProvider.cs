using System.Net.Http.Headers;
using System.Text.Json;
using VietsubStudio.Core;

namespace VietsubStudio.AIProviders;

public sealed class CompatibleProvider : ITextProvider, IDisposable
{
    private readonly bool openRouter;
    private readonly bool textConsent;
    private readonly ApiBudget budget;
    private readonly ProviderTransport http;

    public Uri Endpoint { get; }
    public string CacheIdentity => Endpoint.AbsoluteUri;

    public CompatibleProvider(Uri endpoint, string apiKey, bool textConsent, ApiBudget budget,
        Action<ApiUsage> onUsage, HttpMessageHandler? handler = null)
    {
        // Construct a fresh canonical URL. Neither the model ID nor any response may select a host.
        Endpoint = endpoint.OriginalString switch
        {
            "https://api.openai.com/v1/" or "https://api.openai.com/v1" => new("https://api.openai.com/v1/"),
            "https://openrouter.ai/api/v1/" or "https://openrouter.ai/api/v1" => new("https://openrouter.ai/api/v1/"),
            _ => throw new ArgumentException("Chỉ hỗ trợ địa chỉ HTTPS chính thức của OpenAI hoặc OpenRouter.")
        };
        openRouter = Endpoint.Host == "openrouter.ai";
        this.textConsent = textConsent;
        this.budget = budget;
        string key = apiKey.Trim();
        if (key.Length is 0 or > 1024 || key.Any(c => c is < '!' or > '~'))
            throw new ArgumentException("Kiểm tra lại khóa API.");
        var authorization = new AuthenticationHeaderValue("Bearer", key);
        var limits = new GenerationBudget(budget);
        http = new ProviderTransport(openRouter ? "OpenRouter" : "OpenAI", Endpoint,
            headers => headers.Authorization = authorization, limits, limits.MeasureCompatible, onUsage, handler);
    }

    private bool IsModelId(string? id)
    {
        if (id is not { Length: > 0 and <= 256 } || !char.IsAsciiLetterOrDigit(id[0]) ||
            id.Any(c => !char.IsAsciiLetterOrDigit(c) && !"./_-:".Contains(c)) ||
            id.Split('/').Any(s => s is "." or ".." or "")) return false;
        // Avoid optional routing extensions such as online searches and automatic model selection.
        if (!openRouter) return true;
        return id.Contains('/') && !id.StartsWith("openrouter/", StringComparison.OrdinalIgnoreCase)
            && id.Split(':') is [_] or [_, "free"];
    }

    public async Task<string[]> ListModelsAsync(CancellationToken ct)
    {
        var ids = new SortedSet<string>(StringComparer.Ordinal);
        var pages = new HashSet<string>(StringComparer.Ordinal);
        string? after = null;
        do
        {
            string path = openRouter ? "models?supported_parameters=structured_outputs" : "models";
            if (after != null)
            {
                if (pages.Count >= 100 || !pages.Add(after))
                    throw new InvalidDataException("Phân trang danh sách model không hợp lệ.");
                path += "?after=" + Uri.EscapeDataString(after);
            }
            after = await http.SendAsync(path, null, null, root =>
            {
                foreach (var item in root.GetProperty("data").EnumerateArray())
                {
                    string? id = item.GetProperty("id").GetString();
                    if (!IsModelId(id)) continue;
                    if (openRouter && item.TryGetProperty("supported_parameters", out var supported)
                        && !supported.EnumerateArray().Any(p => p.GetString() == "structured_outputs")) continue;
                    ids.Add(id!);
                }
                if (openRouter || !root.TryGetProperty("has_more", out var more) || !more.GetBoolean()) return null;
                string? cursor = root.GetProperty("last_id").GetString();
                if (cursor is not { Length: > 0 and <= 1024 }) throw new InvalidDataException();
                return cursor;
            }, ct).ConfigureAwait(false);
        } while (after != null);
        return ids.ToArray();
    }

    public Task<string> GenerateAsync(string model, string instruction, string jsonInput, string jsonSchema,
        CancellationToken ct)
    {
        ct.ThrowIfCancellationRequested();
        if (!textConsent) throw new InvalidOperationException("Chưa cho phép gửi văn bản phim tới dịch vụ đã chọn.");
        if (budget.MaxUsd <= 0) throw new InvalidOperationException("Cần xác nhận ngân sách và đơn giá API.");
        if (!IsModelId(model)) throw new ArgumentException("Chọn model cụ thể hỗ trợ JSON Schema.");
        var body = ProviderTransport.BuildRequest(instruction, jsonInput, jsonSchema, schema => new
        {
            model,
            stream = false,
            max_completion_tokens = ProviderTransport.OutputLimit,
            messages = new[]
            {
                new { role = openRouter ? "system" : "developer", content = instruction },
                new { role = "user", content = jsonInput }
            },
            response_format = new
            {
                type = "json_schema",
                json_schema = new { name = "film_response", strict = true, schema }
            },
            provider = openRouter ? new
            {
                require_parameters = true,
                allow_fallbacks = false,
                data_collection = "deny",
                max_price = new { prompt = budget.InputUsdPerMillion, completion = budget.OutputUsdPerMillion, request = 0 }
            } : null
        });
        return http.SendAsync("chat/completions", model, body, ReadChoice, ct);
    }

    private static string ReadChoice(JsonElement root)
    {
        var choices = root.GetProperty("choices");
        if (root.TryGetProperty("error", out _) || choices.GetArrayLength() != 1 ||
            choices[0].GetProperty("finish_reason").GetString() != "stop")
            throw new InvalidDataException();
        var message = choices[0].GetProperty("message");
        if (message.GetProperty("role").GetString() != "assistant" ||
            message.TryGetProperty("refusal", out var refusal) && refusal.ValueKind != JsonValueKind.Null)
            throw new InvalidDataException();
        string? text = message.GetProperty("content").GetString();
        if (string.IsNullOrWhiteSpace(text)) throw new InvalidDataException();
        using var doc = JsonDocument.Parse(text, ProviderTransport.Strict);
        if (doc.RootElement.ValueKind != JsonValueKind.Object) throw new InvalidDataException();
        return text;
    }

    public void Dispose() => http.Dispose();
}
