using System.Text;
using System.Text.RegularExpressions;
using VietsubStudio.Core;

namespace VietsubStudio.Media;

public static partial class VietnameseImport
{
    // Python's placeholder can be split by a subtitle line break or styled in ASS.
    [GeneratedRegex(@"\[\s*CHƯA\s+DỊCH\s*\]|^CHƯA\s+DỊCH(?:\s|:|$)", RegexOptions.IgnoreCase | RegexOptions.CultureInvariant)]
    private static partial Regex Untranslated();

    public static async Task<Cue[]> PreviewAsync(Project project, string path, CancellationToken ct)
    {
        ct.ThrowIfCancellationRequested();
        string local = NativeTool.LocalPath(path);
        if (Path.GetExtension(local).ToLowerInvariant() is not (".srt" or ".ass"))
            throw new InvalidDataException("Chọn tệp phụ đề Việt SRT hoặc ASS.");

        var preview = project.Cues.ToArray();
        var imported = await SubtitleFile.ReadAsync(local, "vi", ct).ConfigureAwait(false);
        // Count both sides before excluding locks and placeholders. Even one invalid
        // duplicate makes the pairing ambiguous. Never guess from order or proximity.
        var targets = new Dictionary<(long, long), int>();
        for (int i = 0; i < preview.Length; i++)
        {
            ct.ThrowIfCancellationRequested();
            var key = (preview[i].StartMs, preview[i].EndMs);
            if (!targets.TryAdd(key, i)) targets[key] = -1;
        }

        bool changed = false;
        foreach (var group in imported.GroupBy(c => (c.StartMs, c.EndMs)))
        {
            ct.ThrowIfCancellationRequested();
            if (group.Count() != 1 || !targets.TryGetValue(group.Key, out int index) || index < 0) continue;
            var target = preview[index];
            if (target.Locked || target.EndMs > project.Info.DurationMs) continue;
            // The common subtitle reader returns the parsed text in Cue.Chinese.
            string text = group.Single().Chinese.Normalize(NormalizationForm.FormC);
            if (text == target.Vietnamese || !IsUsable(text)) continue;
            preview[index] = target with { Vietnamese = text };
            changed = true;
        }
        ct.ThrowIfCancellationRequested();
        if (!changed)
            throw new InvalidDataException("Không có lời Việt mới hợp lệ khớp duy nhất cả hai mốc thời gian của câu chưa khóa.");
        return preview;
    }

    private static bool IsUsable(string text)
    {
        if (Untranslated().IsMatch(text) || SubtitleQuality.ContainsHan(text) || !text.Any(char.IsLetter))
            return false;
        foreach (Rune rune in text.EnumerateRunes())
            if (rune.Value is >= 0x20000 and <= 0x323af) return false;
        return true;
    }
}
