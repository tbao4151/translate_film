using System.Globalization;
using System.Text;
using System.Text.RegularExpressions;
using VietsubStudio.Core;

namespace VietsubStudio.Media;

internal static partial class SubtitleFile
{
    [GeneratedRegex(@"^(\d{1,6}):([0-5]\d):([0-5]\d)[,.](\d{2,3})$", RegexOptions.CultureInvariant)]
    private static partial Regex Clock();

    // An arrow in dialogue is ordinary text. A new timing line inside a cue is ambiguous.
    [GeneratedRegex(@"^[^\S\r\n]*\d+:\d+:\d+(?:[,.]\d+)?[^\S\r\n]*-->[^\S\r\n]*\d+:\d+:\d+",
        RegexOptions.Multiline | RegexOptions.NonBacktracking)]
    private static partial Regex EmbeddedTiming();

    private static void ValidateSrtDialogue(string text)
    {
        if (text.Contains("-->", StringComparison.Ordinal) && EmbeddedTiming().IsMatch(Tags().Replace(text, "")))
            throw new InvalidDataException("Lời SRT chứa dòng giống mốc thời gian. Kiểm tra nội dung và dòng trống giữa các câu.");
    }

    [GeneratedRegex(@"</?(?:i|u|b|s|font)(?:\s[^>]*)?>|\{\\[^}]*\}", RegexOptions.IgnoreCase | RegexOptions.NonBacktracking)]
    private static partial Regex Tags();

    [GeneratedRegex(@"[\u3400-\u9fff\uf900-\ufaff]")]
    internal static partial Regex Han();

    internal static async Task<Cue[]> ReadAsync(string path, string origin, CancellationToken ct)
    {
        if (new FileInfo(path).Length > 32L * 1024 * 1024)
            throw new InvalidDataException("Tệp phụ đề vượt 32 MiB.");
        string data = await File.ReadAllTextAsync(path, new UTF8Encoding(false, true), ct).ConfigureAwait(false);
        return Parse(data, Path.GetExtension(path).Equals(".ass", StringComparison.OrdinalIgnoreCase), origin);
    }

    internal static Cue[] Parse(string data, bool ass, string origin)
    {
        using var reader = new StringReader(data);
        var cues = new List<Cue>();
        void Add(string from, string to, string text)
        {
            long start = ParseTime(from);
            long end = ParseTime(to);
            text = Tags().Replace(text, "").Trim();
            if (text.Length == 0 || end <= start || text.Contains('\0'))
                throw new InvalidDataException($"Phụ đề không hợp lệ tại câu {cues.Count + 1}.");
            cues.Add(new Cue($"c{cues.Count + 1:D6}", start, end, text, Origin: origin));
        }

        bool events = false;
        int startColumn = 1, endColumn = 2, columns = 10;
        while (reader.ReadLine() is { } line)
        {
            line = line.Trim();
            if (line.Length == 0) continue;
            if (ass)
            {
                if (line.StartsWith('[')) events = line.Equals("[Events]", StringComparison.OrdinalIgnoreCase);
                if (!events) continue;
                if (line.StartsWith("Format:", StringComparison.OrdinalIgnoreCase))
                {
                    string[] names = line[7..].ToLowerInvariant().Split(',', StringSplitOptions.TrimEntries);
                    startColumn = Array.IndexOf(names, "start");
                    endColumn = Array.IndexOf(names, "end");
                    columns = names.Length;
                    if (startColumn < 0 || endColumn < 0 || names[^1] != "text")
                        throw new InvalidDataException("Cấu trúc cột ASS không hỗ trợ.");
                }
                if (!line.StartsWith("Dialogue:", StringComparison.OrdinalIgnoreCase)) continue;
                string[] parts = line[9..].Split(',', columns);
                if (parts.Length != columns) throw new InvalidDataException("Thiếu trường Dialogue trong ASS.");
                Add(parts[startColumn], parts[endColumn], parts[^1].Replace(@"\N", "\n").Replace(@"\n", "\n").Replace(@"\h", " "));
                continue;
            }
            if (int.TryParse(line, out _)) line = reader.ReadLine() ?? "";
            string[] times = line.Split("-->", StringSplitOptions.TrimEntries);
            if (times.Length != 2) throw new InvalidDataException($"Sai cấu trúc SRT tại câu {cues.Count + 1}.");
            var lines = new List<string>();
            while (reader.ReadLine() is { } part && !string.IsNullOrWhiteSpace(part))
                lines.Add(part.Trim());
            string dialogue = string.Join('\n', lines);
            ValidateSrtDialogue(dialogue);
            Add(times[0], times[1], dialogue);
        }
        return [.. cues.OrderBy(c => c.StartMs)];
    }

    private static long ParseTime(string value)
    {
        Match m = Clock().Match(value.Trim());
        if (!m.Success) throw new InvalidDataException("Mốc phụ đề không hợp lệ.");
        int Part(int n) => int.Parse(m.Groups[n].Value, CultureInfo.InvariantCulture);
        return Part(1) * 3600000L + Part(2) * 60000L + Part(3) * 1000L + Part(4) * (m.Groups[4].Length == 2 ? 10 : 1);
    }

    internal static void Validate(Cue[] cues, long durationMs, bool translated)
    {
        if (cues.Length == 0) throw new InvalidDataException("Không tìm thấy lời thoại.");
        long last = 0;
        foreach (Cue c in cues)
        {
            if (c.StartMs < last || c.StartMs >= c.EndMs || c.EndMs > durationMs)
                throw new InvalidDataException($"Mốc câu {c.Id} chồng lấn, sai thứ tự hoặc vượt thời lượng phim.");
            if (translated && (string.IsNullOrWhiteSpace(c.Vietnamese) || c.Vietnamese.Contains('\0')))
                throw new InvalidDataException($"Câu {c.Id} chưa có bản dịch hợp lệ.");
            last = c.EndMs;
        }
    }

    internal static string Format(Cue[] cues, VideoInfo info, RenderOptions options, bool ass)
    {
        var result = new StringBuilder();
        if (ass)
        {
            int width = (int)Math.Round(720.0 * info.Width / info.Height);
            result.AppendLine($"""
                [Script Info]
                ScriptType: v4.00+
                PlayResX: {width}
                PlayResY: 720
                WrapStyle: 0
                ScaledBorderAndShadow: yes

                [V4+ Styles]
                Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
                Style: Default,Arial,{options.FontSize},&H00FFFFFF,&H00FFFFFF,&H00000000,&H80000000,-1,0,0,0,100,100,0,0,1,2,0,2,20,20,24,1

                [Events]
                Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
                """);
        }
        int index = 0;
        foreach (Cue cue in cues)
        {
            string text = cue.Vietnamese.Trim();
            if (options.Bilingual && !string.IsNullOrWhiteSpace(cue.Chinese)) text += "\n" + cue.Chinese.Trim();
            text = string.Join('\n', text.ReplaceLineEndings("\n").Split('\n', StringSplitOptions.TrimEntries | StringSplitOptions.RemoveEmptyEntries));
            if (ass)
            {
                // Untrusted dialogue must never become an ASS drawing or override command.
                text = text.Replace('\\', '＼').Replace('{', '｛').Replace('}', '｝').Replace("\n", @"\N");
                long end = Math.Max(cue.StartMs / 10 * 10 + 10, cue.EndMs);
                result.AppendLine($"Dialogue: 0,{Time(cue.StartMs, true)},{Time(end, true)},Default,,0,0,0,,{text}");
            }
            else
            {
                ValidateSrtDialogue(text);
                result.AppendLine((++index).ToString(CultureInfo.InvariantCulture))
                    .AppendLine($"{Time(cue.StartMs, false)} --> {Time(cue.EndMs, false)}")
                    .AppendLine(text.ReplaceLineEndings()).AppendLine();
            }
        }
        return result.ToString();
    }

    private static string Time(long ms, bool ass)
    {
        long hours = ms / 3600000;
        string rest = FormattableString.Invariant($"{ms / 60000 % 60:00}:{ms / 1000 % 60:00}");
        return ass ? FormattableString.Invariant($"{hours}:{rest}.{ms / 10 % 100:00}")
                   : FormattableString.Invariant($"{hours:00}:{rest},{ms % 1000:000}");
    }
}
