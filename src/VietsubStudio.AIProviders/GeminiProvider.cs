using System.Text;
using System.Text.Json;
using VietsubStudio.Core;

namespace VietsubStudio.AIProviders;

public sealed class GeminiProvider : ITextProvider, IDisposable
{
    private readonly ProviderTransport http;
    private readonly bool textConsent;

    public GeminiProvider(string apiKey, bool textConsent, ApiBudget budget, Action<ApiUsage> onUsage,
        HttpMessageHandler? handler = null)
    {
        var key = KeyStore.Validate(apiKey);
        this.textConsent = textConsent;
        var limits = new GenerationBudget(budget);
        http = new ProviderTransport("Gemini", new Uri("https://generativelanguage.googleapis.com/v1beta/"),
            headers => headers.Add("x-goog-api-key", key), limits, limits.MeasureGemini, onUsage, handler);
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

            token = await http.SendAsync(path, null, null, root =>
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
        var body = ProviderTransport.BuildRequest(instruction, jsonInput, jsonSchema, schema => new
        {
            systemInstruction = new { parts = new[] { new { text = instruction } } },
            contents = new[] { new { role = "user", parts = new[] { new { text = jsonInput } } } },
            generationConfig = new
            {
                maxOutputTokens = ProviderTransport.OutputLimit,
                responseFormat = new { text = new { mimeType = "APPLICATION_JSON", schema } }
            }
        });
        return await http.SendAsync($"models/{model}:generateContent", model, body, ReadCandidate, ct)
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
        using var document = JsonDocument.Parse(result, ProviderTransport.Strict);
        if (document.RootElement.ValueKind is not (JsonValueKind.Object or JsonValueKind.Array))
            throw new InvalidDataException("Gemini trả về JSON không đúng định dạng.");
        return result;
    }

    public void Dispose() => http.Dispose();
}
