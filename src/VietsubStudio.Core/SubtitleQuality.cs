using System.Text.RegularExpressions;

namespace VietsubStudio.Core;

public static partial class SubtitleQuality
{
    [GeneratedRegex(@"[\u3400-\u9fff\uf900-\ufaff]")]
    private static partial Regex Han();

    [GeneratedRegex(@"[0-9]+")]
    private static partial Regex Numbers();

    public static bool ContainsHan(string text) => Han().IsMatch(text);

    public static void Validate(IReadOnlyList<Cue> cues, long durationMs)
    {
        if (cues.Count == 0) throw new InvalidDataException("Không có câu phụ đề.");
        HashSet<string> ids = new(StringComparer.Ordinal);
        long last = -1;
        foreach (var cue in cues)
        {
            if (string.IsNullOrWhiteSpace(cue.Id) || cue.Id.Length > 64 || !ids.Add(cue.Id) ||
                cue.StartMs < 0 || cue.StartMs < last || cue.StartMs >= cue.EndMs || cue.EndMs > durationMs ||
                cue.Chinese is null || cue.Vietnamese is null ||
                (string.IsNullOrWhiteSpace(cue.Vietnamese) && (cue.Locked || string.IsNullOrWhiteSpace(cue.Chinese))))
                throw new InvalidDataException("Kiểm tra ID, thứ tự, thời gian và nội dung phụ đề.");
            last = cue.StartMs;
        }
    }

    public static string Check(Cue cue, Cue? next = null)
    {
        List<string> warnings = [];
        string text = cue.Vietnamese;
        if (string.IsNullOrWhiteSpace(text)) warnings.Add("Chưa dịch");
        else
        {
            if (ContainsHan(text)) warnings.Add("Còn chữ Trung");
            if (Numbers().Matches(cue.Chinese).Any(m => !Numbers().Matches(text).Any(n => n.Value == m.Value)))
                warnings.Add("Kiểm tra số liệu");
            if (text.Length * 1000L > 20 * (cue.EndMs - cue.StartMs)) warnings.Add("Đọc nhanh");
            var lines = text.Split('\n');
            if (lines.Length > 2 || lines.Any(line => line.TrimEnd().Length > 44)) warnings.Add("Dòng dài");
        }
        if (next?.StartMs < cue.EndMs) warnings.Add("Chồng thời gian");
        if (cue.EndMs - cue.StartMs < 550) warnings.Add("Hiện quá ngắn");
        return string.Join(" · ", warnings);
    }

    public static string Wrap(string text)
    {
        text = string.Join(' ', text.Split((char[]?)null, StringSplitOptions.RemoveEmptyEntries));
        if (text.Length <= 42) return text;
        var split = Enumerable.Range(0, text.Length).Where(i => text[i] == ' ')
            .DefaultIfEmpty(-1).MinBy(i => i <= 0 ? int.MaxValue :
                Math.Abs(text.Length - 2 * i) - (",.!?…".Contains(text[i - 1]) ? 6 : 0));
        return split > 0 ? text[..split] + "\n" + text[(split + 1)..] : text;
    }
}
