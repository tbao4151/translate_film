using System.Text;
using VietsubStudio.Core;

namespace VietsubStudio.Media;

internal static class SourceFusion
{
    private const int JitterMs = 350;

    // Both inputs are chronological, non-overlapping timelines. Never infer word timings
    // by cutting a Whisper sentence to fit a partially covered gap.
    internal static Cue[] Merge(Cue[] source, Cue[] speech, long durationMs, CancellationToken ct)
    {
        ct.ThrowIfCancellationRequested();
        SubtitleFile.Validate(source, durationMs, false);
        if (speech.Length == 0) return source;
        SubtitleFile.Validate(speech, durationMs, false);

        var output = new List<Cue>(source.Length);
        var ids = source.Select(c => c.Id).ToHashSet(StringComparer.Ordinal);
        int s = 0, a = 0;
        while (a < speech.Length)
        {
            ct.ThrowIfCancellationRequested();
            Cue voice = speech[a];
            while (s < source.Length && source[s].EndMs <= voice.StartMs)
                output.Add(source[s++]);

            if (s == source.Length || source[s].StartMs >= voice.EndMs)
            {
                // Suppress an exact duplicate close to a boundary, but retain short
                // repeated interjections and repetitions after a meaningful pause.
                if (SubtitleQuality.ContainsHan(voice.Chinese) &&
                    !(s > 0 && IsDuplicate(voice, source[s - 1], voice.StartMs - source[s - 1].EndMs)) &&
                    !(s < source.Length && IsDuplicate(voice, source[s], source[s].StartMs - voice.EndMs)))
                {
                    string id = $"a{a + 1:D6}";
                    if (!ids.Add(id)) throw new InvalidDataException("ID nhận diện trùng với ID phụ đề.");
                    output.Add(Flag(voice with { Id = id }, "Bổ sung khoảng trống, cần nghe lại"));
                }
                a++;
                continue;
            }

            // Compare a connected run of overlapping intervals together. One subtitle
            // may correspond to several ASR segments and vice versa.
            int firstSource = s, firstSpeech = a, afterSource = s, afterSpeech = a;
            long overlap = 0, speechDuration = 0;
            while (s < source.Length && a < speech.Length &&
                   source[s].StartMs < speech[a].EndMs && speech[a].StartMs < source[s].EndMs)
            {
                ct.ThrowIfCancellationRequested();
                afterSource = s + 1;
                afterSpeech = a + 1;
                long subEnd = source[s].EndMs, audioEnd = speech[a].EndMs;
                overlap += Math.Min(subEnd, audioEnd) - Math.Max(source[s].StartMs, speech[a].StartMs);
                if (subEnd <= audioEnd) s++;
                if (audioEnd <= subEnd) a++;
            }
            // If an interval extends past its last intersecting partner, consume that
            // whole interval. The unmatched tail is not a separate utterance.
            s = afterSource;
            a = afterSpeech;

            for (int i = firstSpeech; i < a; i++) speechDuration += speech[i].EndMs - speech[i].StartMs;
            bool agrees = Compact(source.AsSpan(firstSource, s - firstSource)) ==
                          Compact(speech.AsSpan(firstSpeech, a - firstSpeech));
            string reason = overlap < speechDuration * 0.65
                ? "Chỉ khớp một phần thời gian, cần kiểm tra lời thiếu"
                : "Lời nghe khác phụ đề, cần đối chiếu";
            reason += $" ({speech[firstSpeech].Origin}, {speech[firstSpeech].StartMs}–{speech[a - 1].EndMs} ms)";
            for (int i = firstSource; i < s; i++) output.Add(agrees ? source[i] : Flag(source[i], reason));
        }
        while (s < source.Length) output.Add(source[s++]);
        return [.. output];
    }

    private static bool IsDuplicate(Cue voice, Cue neighbour, long gap)
    {
        if (gap > JitterMs) return false;
        string text = Compact([voice]);
        return text.Length >= 2 && text == Compact([neighbour]);
    }

    private static string Compact(ReadOnlySpan<Cue> cues)
    {
        var text = new StringBuilder();
        foreach (Cue cue in cues)
            foreach (char ch in cue.Chinese)
                if (char.IsLetterOrDigit(ch)) text.Append(char.ToUpperInvariant(ch));
        return text.ToString();
    }

    private static Cue Flag(Cue cue, string reason) =>
        cue with { Issue = $"ASR - {reason}" + (cue.Issue.Length == 0 ? "" : $" · {cue.Issue}") };
}
