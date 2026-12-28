using System.Security.Cryptography;
using System.Text;
using System.Text.Json;
using System.Text.Json.Serialization;
using VietsubStudio.Core;

namespace VietsubStudio.Translation;

internal sealed record Boundary(string FirstId, string Summary, string Tone);
internal sealed record AnalysisBlock(string Summary, Boundary[] Scenes, Fact[] Facts);
internal sealed record Digest(string Summary);
internal sealed record Line(string Id, string Text, string Issue);
internal sealed record Lines(Line[] Rows);

internal sealed class StructuredTask(ITextProvider provider, IFilmMemory memory)
{
    private static readonly JsonSerializerOptions Json = new()
    {
        Encoder = System.Text.Encodings.Web.JavaScriptEncoder.UnsafeRelaxedJsonEscaping,
        PropertyNamingPolicy = JsonNamingPolicy.CamelCase,
        UnmappedMemberHandling = JsonUnmappedMemberHandling.Disallow,
        RespectNullableAnnotations = true,
        RespectRequiredConstructorParameters = true,
        AllowDuplicateProperties = false,
        MaxDepth = 16
    };

    private static string Load(string name)
    {
        using var stream = typeof(StructuredTask).Assembly.GetManifestResourceStream(
            $"VietsubStudio.Translation.Prompts.{name}.v1.txt") ?? throw new InvalidOperationException("Thiếu chỉ thị AI.");
        using var reader = new StreamReader(stream, Encoding.UTF8);
        return reader.ReadToEnd();
    }

    private static object Shape(params (string Field, object Value)[] fields) => new
    {
        type = "object",
        properties = fields.ToDictionary(f => f.Field, f => f.Value),
        required = fields.Select(f => f.Field).ToArray(),
        additionalProperties = false
    };

    private static readonly object Text = new { type = "string" };
    private static object ArrayOf(object item) => new { type = "array", items = item };
    private static readonly string AnalysisSchema = JsonSerializer.Serialize(Shape(
        ("summary", Text),
        ("scenes", ArrayOf(Shape(("firstId", Text), ("summary", Text), ("tone", Text)))),
        ("facts", ArrayOf(Shape(("kind", Text), ("subject", Text), ("target", Text),
            ("value", Text), ("evidenceId", Text), ("confidence", new { type = "integer" }))))));
    private static readonly string DigestSchema = JsonSerializer.Serialize(Shape(("summary", Text)));
    private static readonly string RowsSchema = JsonSerializer.Serialize(Shape(
        ("rows", ArrayOf(Shape(("id", Text), ("text", Text), ("issue", Text))))));

    public async Task<T> AskAsync<T>(string stage, string model, object payload, Func<T, bool> valid,
        CancellationToken ct) where T : class
    {
        var schema = typeof(T) == typeof(AnalysisBlock) ? AnalysisSchema : typeof(T) == typeof(Digest) ? DigestSchema : RowsSchema;
        string instruction = Load("guard") + "\n" + Load(stage);
        string input = JsonSerializer.Serialize(payload, Json);
        string key = Convert.ToHexString(SHA256.HashData(JsonSerializer.SerializeToUtf8Bytes(
            new[] { provider.GetType().FullName, model, instruction, schema, input })));
        T Read(string json)
        {
            var result = JsonSerializer.Deserialize<T>(json, Json);
            if (result is null || !valid(result)) throw new InvalidDataException("AI trả dữ liệu không hợp lệ.");
            return result;
        }

        ct.ThrowIfCancellationRequested();
        var cached = memory.Find(key);
        if (cached != null)
        {
            try { return Read(cached); }
            catch (Exception e) when (e is JsonException or InvalidDataException) { /* Fetch a validated replacement. */ }
        }
        for (int attempt = 0; attempt < 2; attempt++)
        {
            ct.ThrowIfCancellationRequested();
            try
            {
                string response = await provider.GenerateAsync(model, instruction, input, schema, ct).ConfigureAwait(false);
                T result = Read(response);
                memory.Remember(key, response);
                return result;
            }
            catch (Exception e) when (e is JsonException or InvalidDataException)
            {
                if (attempt == 1) throw new InvalidDataException("Hai phản hồi AI không đạt kiểm tra cấu trúc hoặc nội dung.");
            }
        }
        throw new InvalidOperationException();
    }

    public static bool ValidText(string? text, int length) => !string.IsNullOrWhiteSpace(text) &&
        text.Length <= length && !text.Contains('\0') && !text.Contains("-->") && !text.Contains("```");

    public static bool ValidLines(Lines result, Cue[] requested, bool chinese = false)
    {
        if (result.Rows.Length != requested.Length) return false;
        var ids = requested.Select(c => c.Id).ToHashSet(StringComparer.Ordinal);
        return result.Rows.All(row => row != null && ids.Remove(row.Id) && ValidText(row.Text, 1000) &&
            row.Issue.Length <= 250 && !row.Text.Contains('{') && !row.Text.Contains('}') &&
            (chinese ? SubtitleQuality.ContainsHan(row.Text) :
                !SubtitleQuality.ContainsHan(row.Text) && row.Text.Any(char.IsLetterOrDigit)));
    }
}
