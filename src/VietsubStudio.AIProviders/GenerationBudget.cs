using System.Text.Json;
using VietsubStudio.Core;

namespace VietsubStudio.AIProviders;

// One provider instance serves a single run. The provider serializes attempts, including retries.
internal sealed class GenerationBudget
{
    private readonly ApiBudget limits;
    private int attempts;
    private decimal estimatedUsd;

    public GenerationBudget(ApiBudget limits)
    {
        var free = limits is { MaxUsd: 0, InputUsdPerMillion: 0, OutputUsdPerMillion: 0 };
        var paid = limits is { MaxUsd: > 0, InputUsdPerMillion: > 0 and <= 1_000_000_000,
            OutputUsdPerMillion: > 0 and <= 1_000_000_000 };
        if (limits.MaxRequests <= 0 || !(free || paid))
            throw new ArgumentException("Cần giới hạn số yêu cầu và đủ hai đơn giá khi đặt ngân sách USD.");
        this.limits = limits;
    }

    private decimal Estimate(int input, int output) =>
        (input * limits.InputUsdPerMillion + output * limits.OutputUsdPerMillion) / 1_000_000m;

    // Reserve conservatively before sending. If the response never arrives, retain this estimate
    // without inventing token counts. The service can still bill differently from the entered rates.
    public ApiUsage Begin(string model, int requestBytes, int outputLimit)
    {
        if (attempts >= limits.MaxRequests)
            throw new InvalidOperationException("Đã hết số lượt gọi API cho lần xử lý này.");
        var reservation = Estimate(requestBytes, outputLimit);
        if (estimatedUsd + reservation > limits.MaxUsd)
            throw new InvalidOperationException("Ngân sách còn lại không đủ cho ước tính của yêu cầu API tiếp theo.");
        attempts++;
        return new(model, 0, 0, reservation, "usage-unknown");
    }

    public void Complete(ApiUsage usage) => estimatedUsd += usage.EstimatedUsd;

    public ApiUsage MeasureCompatible(JsonElement root, ApiUsage reservation)
    {
        if (!root.TryGetProperty("usage", out var usage) || usage.ValueKind == JsonValueKind.Null)
            return reservation;
        if (!usage.TryGetProperty("prompt_tokens", out var prompt) ||
            !usage.TryGetProperty("completion_tokens", out var completion))
            return reservation;
        if (!prompt.TryGetInt32(out int input) || !completion.TryGetInt32(out int output) || input < 0 || output < 0)
            throw new InvalidDataException("Báo cáo token API không hợp lệ.");
        // completion_tokens already includes reasoning. Never add completion_tokens_details again.
        if (input == 0 || output == 0)
            return reservation with { InputTokens = input, OutputTokens = output };
        var estimate = Estimate(input, output);
        if (usage.TryGetProperty("cost", out var reported) && reported.ValueKind == JsonValueKind.Number
            && reported.TryGetDecimal(out decimal cost))
            estimate = Math.Max(estimate, cost);
        return new(reservation.Model, input, output, estimate, "ok");
    }

    public ApiUsage MeasureGemini(JsonElement root, ApiUsage reservation)
    {
        // Unary generateContent billing differs for blocked prompts and non-STOP completions.
        // https://ai.google.dev/gemini-api/docs/billing#am-i-charged-for-failed-requests
        if (root.TryGetProperty("promptFeedback", out var feedback)
            && feedback.TryGetProperty("blockReason", out var block) && !string.IsNullOrEmpty(block.GetString()))
            return reservation with { EstimatedUsd = 0 };
        if (!root.TryGetProperty("usageMetadata", out var usage)) return reservation;
        int Tokens(string field)
        {
            if (!usage.TryGetProperty(field, out var count)) return 0;
            if (!count.TryGetInt32(out var value) || value < 0)
                throw new InvalidDataException("Báo cáo token Gemini không hợp lệ.");
            return value;
        }

        var input = Tokens("promptTokenCount");
        var generated = checked(Tokens("candidatesTokenCount") + Tokens("thoughtsTokenCount"));
        var output = Math.Max(generated, Tokens("totalTokenCount") - input);
        string? finish = null;
        if (root.TryGetProperty("candidates", out var results) && results.GetArrayLength() == 1
            && results[0].TryGetProperty("finishReason", out var reason))
            finish = reason.GetString();
        decimal cost = finish switch
        {
            "SAFETY" when input > 0 => Estimate(input, 0),
            "MAX_TOKENS" or "RECITATION" or "LANGUAGE" => 0,
            _ when input > 0 && output > 0 => Estimate(input, output),
            _ => reservation.EstimatedUsd
        };
        return new(reservation.Model, input, output, cost, input > 0 && output > 0 ? "ok" : "usage-unknown");
    }
}
