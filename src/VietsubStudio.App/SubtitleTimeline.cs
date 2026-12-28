using System.Globalization;
using System.Text.RegularExpressions;
using VietsubStudio.Core;

namespace VietsubStudio.App;

internal sealed class SubtitleTimeline(Cue[] cues, long durationMs)
{
    private sealed record Snapshot(Cue[] Cues, int Index);
    private readonly List<Snapshot> _undo = [];
    private readonly List<Snapshot> _redo = [];
    public Cue[] Cues { get; private set; } = cues;
    public int Index { get; private set; } = cues.Length > 0 ? 0 : -1;
    public Cue? Current => Index < 0 ? null : Cues[Index];
    public bool CanUndo => _undo.Count > 0;
    public bool CanRedo => _redo.Count > 0;

    public static string Stamp(long ms) =>
        $"{ms / 3600000:00}:{ms / 60000 % 60:00}:{ms / 1000 % 60:00},{ms % 1000:000}";

    public static long Parse(string text)
    {
        var match = Regex.Match(text.Trim(),
            @"^(?:(?<h>\d{1,6}):(?<m>[0-5]\d):(?<s>[0-5]\d)|(?<s>\d{1,10}))(?:[.,](?<f>\d{1,3}))?$",
            RegexOptions.NonBacktracking);
        if (!match.Success)
            throw new FormatException("Nhập thời gian dạng 00:00:00,000 hoặc số giây.");
        long Part(string part) => long.Parse("0" + match.Groups[part].Value, CultureInfo.InvariantCulture);
        return (Part("h") * 3600 + Part("m") * 60 + Part("s")) * 1000
               + long.Parse(match.Groups["f"].Value.PadRight(3, '0'), CultureInfo.InvariantCulture);
    }

    public int At(long ms)
    {
        int low = 0, high = Cues.Length;
        while (low < high)
        {
            int mid = low + (high - low) / 2;
            if (Cues[mid].StartMs <= ms) low = mid + 1;
            else high = mid;
        }
        return low > 0 && ms < Cues[low - 1].EndMs ? low - 1 : -1;
    }

    public void Select(int index)
    {
        if (index >= 0 && index < Cues.Length) Index = index;
    }

    public void Edit(string text, long start, long end)
    {
        var current = Editable();
        var updated = current with { Vietnamese = text.Trim(), StartMs = start, EndMs = end };
        if (current == updated) return;
        if (string.IsNullOrWhiteSpace(updated.Vietnamese) && !string.IsNullOrWhiteSpace(current.Vietnamese))
            throw new InvalidOperationException("Bản dịch không được để trống. Dùng Xóa câu để bỏ hẳn dòng này.");
        if (current.StartMs != start || current.EndMs != end)
            CheckInterval(start, end, Index, Index + 1);
        var next = Cues.ToArray();
        next[Index] = ResetReview(updated);
        Commit(next, Index);
    }

    public void ToggleLock()
    {
        if (Current is not { } current) return;
        if (!current.Locked && string.IsNullOrWhiteSpace(current.Vietnamese))
            throw new InvalidOperationException("Hãy dịch câu này trước khi khóa.");
        var next = Cues.ToArray();
        next[Index] = current with { Locked = !current.Locked };
        Commit(next, Index);
    }

    public void Insert(long start, long end, string text)
    {
        if (string.IsNullOrWhiteSpace(text)) throw new InvalidOperationException("Thiếu lời Việt.");
        int index = Array.FindIndex(Cues, c => c.StartMs >= start);
        if (index < 0) index = Cues.Length;
        CheckInterval(start, end, index, index);
        var inserted = new Cue(Guid.NewGuid().ToString("N"), start, end, "", text.Trim(), Origin: "manual");
        Commit([.. Cues[..index], inserted, .. Cues[index..]], index);
    }

    public void Delete()
    {
        Editable();
        if (Cues.Length < 2) throw new InvalidOperationException("Cần giữ lại ít nhất một câu.");
        Commit([.. Cues[..Index], .. Cues[(Index + 1)..]], Math.Min(Index, Cues.Length - 2));
    }

    public void Split(long ms, string left, string right)
    {
        var current = Editable();
        if (ms <= current.StartMs || ms >= current.EndMs)
            throw new InvalidOperationException("Đưa vị trí phát vào giữa câu đang chọn.");
        if (string.IsNullOrWhiteSpace(left) || string.IsNullOrWhiteSpace(right))
            throw new InvalidOperationException("Cần lời Việt cho cả hai phần.");
        // The Chinese transcript belongs to the original interval. Never infer a new ASR boundary.
        var first = ResetReview(current with { EndMs = ms, Vietnamese = left.Trim(), Origin = "manual-split" });
        var second = new Cue(Guid.NewGuid().ToString("N"), ms, current.EndMs, "", right.Trim(), Origin: "manual-split");
        Commit([.. Cues[..Index], first, second, .. Cues[(Index + 1)..]], Index + 1);
    }

    public void MergeNext()
    {
        var first = Editable();
        if (Index + 1 >= Cues.Length) throw new InvalidOperationException("Đã đến câu cuối.");
        var second = Cues[Index + 1];
        if (second.Locked) throw new InvalidOperationException("Câu kế tiếp đang khóa.");
        if (string.IsNullOrWhiteSpace(first.Vietnamese) || string.IsNullOrWhiteSpace(second.Vietnamese))
            throw new InvalidOperationException("Hãy dịch cả hai câu trước khi gộp.");
        var merged = first with
        {
            EndMs = Math.Max(first.EndMs, second.EndMs),
            Chinese = $"{first.Chinese} {second.Chinese}".Trim(),
            Vietnamese = $"{first.Vietnamese} {second.Vietnamese}".Trim(),
            Origin = "manual-merge"
        };
        Commit([.. Cues[..Index], ResetReview(merged), .. Cues[(Index + 2)..]], Index);
    }

    public Cue[] PreviewReplacement(string find, string replacement)
    {
        if (string.IsNullOrWhiteSpace(find)) throw new InvalidOperationException("Nhập cụm từ tiếng Việt cần thay.");
        return Cues.Select(c =>
        {
            if (c.Locked || !c.Vietnamese.Contains(find, StringComparison.Ordinal)) return c;
            var text = c.Vietnamese.Replace(find, replacement, StringComparison.Ordinal).Trim();
            if (text.Length == 0) throw new InvalidOperationException("Thay thế sẽ làm mất nội dung của một câu.");
            return text == c.Vietnamese ? c : ResetReview(c with { Vietnamese = text });
        }).ToArray();
    }

    public void ApplyReplacement(Cue[] preview)
    {
        if (preview.Length != Cues.Length || preview.Where((c, i) =>
                Cues[i].Locked ? c != Cues[i] : c with { Vietnamese = Cues[i].Vietnamese, Issue = Cues[i].Issue } != Cues[i]).Any())
            throw new InvalidOperationException("Danh sách câu đã thay đổi. Hãy xem trước lại.");
        if (!preview.SequenceEqual(Cues)) Commit(preview, Index);
    }

    public void Undo() => Restore(_undo, _redo);
    public void Redo() => Restore(_redo, _undo);

    private static Cue ResetReview(Cue c) => c with
    {
        Issue = string.Join(" · ", c.Issue.Split(" · ").Where(s => s.StartsWith("ASR", StringComparison.Ordinal)))
    };

    private void Restore(List<Snapshot> from, List<Snapshot> to)
    {
        if (from.Count == 0) return;
        to.Add(new(Cues, Index));
        (Cues, Index) = from[^1];
        from.RemoveAt(from.Count - 1);
    }

    private Cue Editable() => Current switch
    {
        null => throw new InvalidOperationException("Chọn một câu trước."),
        { Locked: true } => throw new InvalidOperationException("Câu đã khóa. Mở khóa để chỉnh sửa."),
        _ => Current
    };

    private void CheckInterval(long start, long end, int before, int after)
    {
        if (start < 0 || start >= end || end > durationMs)
            throw new InvalidOperationException("Mốc thời gian không hợp lệ hoặc vượt thời lượng phim.");
        if ((before > 0 && Cues[before - 1].EndMs > start) || (after < Cues.Length && end > Cues[after].StartMs))
            throw new InvalidOperationException("Mốc thời gian chồng lên câu lân cận.");
    }

    private void Commit(Cue[] next, int selected)
    {
        _undo.Add(new(Cues, Index));
        if (_undo.Count > 50) _undo.RemoveAt(0);
        _redo.Clear();
        Cues = next;
        Index = selected;
    }
}
