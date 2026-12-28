using VietsubStudio.Core;

namespace VietsubStudio.Translation;

// Summaries cover disjoint ranges. Only completed ranges are eligible for retrieval at a given cue.
internal sealed class FilmContext
{
    private sealed record Summary(int Start, int End, string Text);
    private readonly List<Summary> summaries = [];
    private readonly List<Scene> scenes = [];
    private readonly List<Fact> facts = [];
    private readonly Dictionary<string, int> position;
    private readonly Cue[] source;
    private readonly Fact[] confirmed;

    public FilmContext(Cue[] source, Fact[] confirmed)
    {
        this.source = source;
        this.confirmed = confirmed;
        position = source.Select((c, i) => (c.Id, i)).ToDictionary(x => x.Id, x => x.i);
    }

    private bool Valid(AnalysisBlock block, int first, int last)
    {
        if (!StructuredTask.ValidText(block.Summary, 2500) || block.Scenes.Length == 0 ||
            block.Facts.Length > 64 || block.Scenes[0]?.FirstId != source[first].Id) return false;
        int previous = first - 1;
        foreach (var scene in block.Scenes)
        {
            if (scene == null || !position.TryGetValue(scene.FirstId, out int i) || i <= previous || i > last ||
                !StructuredTask.ValidText(scene.Summary, 1000) || scene.Tone.Length > 120) return false;
            previous = i;
        }
        return block.Facts.All(f => f != null && position.TryGetValue(f.EvidenceId, out int i)
            && i >= first && i <= last && f.Confidence is >= 0 and <= 100
            && f.Kind is "character" or "relationship" or "alias" or "glossary" or "event"
            && StructuredTask.ValidText(f.Subject, 120) && f.Target.Length <= 120
            && (f.Kind != "relationship" || !string.IsNullOrWhiteSpace(f.Target) && f.Subject != f.Target)
            && StructuredTask.ValidText(f.Value, 500));
    }

    private int EndOfWindow(int first)
    {
        int length = 0, i = first;
        while (i < source.Length && i < first + 64)
        {
            var line = source[i];
            if (i > first && (length + line.Chinese.Length > 6000 ||
                i - first >= 20 && line.StartMs - source[i - 1].EndMs >= 5000)) break;
            length += line.Chinese.Length;
            i++;
        }
        return i - 1;
    }

    public async Task<FilmAnalysis> BuildAsync(StructuredTask task, string model, string notes,
        IProgress<JobProgress>? progress, CancellationToken ct)
    {
        for (int first = 0; first < source.Length;)
        {
            int last = EndOfWindow(first);
            progress?.Report(new("Phân tích phim", first, source.Length));
            var lines = source[first..(last + 1)];
            var block = await task.AskAsync<AnalysisBlock>("analyze", model, new
            {
                notes,
                known = ActiveFacts(first - 1, lines),
                previous = summaries.LastOrDefault()?.Text,
                dialogue = lines.Select(c => new { c.Id, c.StartMs, c.EndMs, c.Chinese })
            }, data => Valid(data, first, last), ct).ConfigureAwait(false);
            summaries.Add(new(first, last, block.Summary));
            facts.AddRange(block.Facts.OrderBy(f => position[f.EvidenceId]));
            for (int k = 0; k < block.Scenes.Length; k++)
            {
                var boundary = block.Scenes[k];
                int end = k + 1 == block.Scenes.Length ? last : position[block.Scenes[k + 1].FirstId] - 1;
                scenes.Add(new(boundary.FirstId, source[end].Id, boundary.Summary, boundary.Tone));
            }
            first = last + 1;
        }

        var level = summaries.ToArray();
        while (level.Length > 1)
        {
            var next = new List<Summary>();
            foreach (var range in level.Chunk(8))
            {
                if (range.Length == 1) { next.Add(range[0]); continue; }
                progress?.Report(new("Tổng hợp bối cảnh", range[0].Start, source.Length));
                var digest = await task.AskAsync<Digest>("synthesize", model, new
                {
                    summaries = range.Select(s => s.Text)
                }, x => StructuredTask.ValidText(x.Summary, 2500), ct).ConfigureAwait(false);
                var summary = new Summary(range[0].Start, range[^1].End, digest.Summary);
                summaries.Add(summary);
                next.Add(summary);
            }
            level = [.. next];
        }
        return new(level[0].Text, [.. scenes], [.. facts]);
    }

    private IEnumerable<string> History(int before)
    {
        int start = 0;
        foreach (var item in summaries.Where(s => s.End < before)
                     .OrderBy(s => s.Start).ThenByDescending(s => s.End))
        {
            if (item.Start < start) continue;
            yield return item.Text;
            start = item.End + 1;
        }
    }

    internal Fact[] ActiveFacts(int at, Cue[] lines)
    {
        string dialogue = string.Join(' ', lines.Select(c => c.Chinese));
        return facts.Where(f => position[f.EvidenceId] <= at)
            .GroupBy(f => (f.Kind, f.Subject, f.Target))
            .Select(group => group.Last())
            .OrderByDescending(f => dialogue.Contains(f.Subject, StringComparison.Ordinal)
                || (f.Target.Length > 0 && dialogue.Contains(f.Target, StringComparison.Ordinal)))
            .ThenByDescending(f => position[f.EvidenceId])
            .Take(24).ToArray();
    }

    public IEnumerable<(int Start, int End)> Batches()
    {
        var changes = facts.Concat(confirmed).Select(f => position[f.EvidenceId]).ToHashSet();
        foreach (var scene in scenes)
        {
            int first = position[scene.FirstId];
            int last = position[scene.LastId];
            while (first <= last)
            {
                int end = first;
                int length = source[first].Chinese.Length;
                while (end < last && end - first < 11 && !changes.Contains(end + 1)
                    && source[end + 1].StartMs - source[end].EndMs < 5000
                    && (length += source[end + 1].Chinese.Length) < 2500) end++;
                yield return (first, end);
                first = end + 1;
            }
        }
    }

    public object Retrieve(int first, int end, Cue[] work, string notes)
    {
        var prior = work.Take(first);
        var range = work[first..(end + 1)];
        var active = ActiveFacts(first, range);
        var scene = scenes.Last(s => position[s.FirstId] <= first);
        return new
        {
            notes,
            story = History(first).TakeLast(5),
            recentScenes = scenes.Where(s => position[s.LastId] < first).TakeLast(2),
            tone = position[scene.LastId] == end ? scene.Tone : null,
            active,
            verified = confirmed.Where(f => position[f.EvidenceId] <= first)
                .GroupBy(f => (f.Kind, f.Subject, f.Target))
                .Select(g => g.MaxBy(f => position[f.EvidenceId]))
                .OrderByDescending(f => position[f!.EvidenceId]).Take(32),
            confirmed = prior.Where(c => c.Locked).TakeLast(6).Select(c => new { c.Chinese, c.Vietnamese }),
            before = prior.TakeLast(4).Select(c => new { c.Chinese, c.Vietnamese }),
            after = work.Skip(end + 1).TakeWhile(c => position[c.Id] <= position[scene.LastId] &&
                !facts.Concat(confirmed).Any(f => f.EvidenceId == c.Id)).Take(2).Select(c => c.Chinese),
            fixedLines = range.Where(c => c.Locked).Select(c => new { c.Id, c.Chinese, c.Vietnamese })
        };
    }
}
