using VietsubStudio.Core;

namespace VietsubStudio.Infrastructure;

// API usage and checkpoints persist even if the editor rejects a preview.
// Scene suggestions cannot change the user's working revision before approval.
internal sealed class PreviewMemory(IFilmMemory store) : IFilmMemory
{
    private readonly Dictionary<string, Cue> suggestions = [];

    public string? Find(string fingerprint) => store.Find(fingerprint);
    public void Remember(string fingerprint, string response) => store.Remember(fingerprint, response);
    public void StoreAnalysis(FilmAnalysis analysis) { }

    public void StoreBatch(IReadOnlyList<Cue> batch)
    {
        foreach (var cue in batch) suggestions.Add(cue.Id, cue);
    }

    public Cue[] ApplyTo(Cue[] original) => original.Select(cue =>
        !cue.Locked && suggestions.TryGetValue(cue.Id, out var proposal) &&
        !string.IsNullOrWhiteSpace(proposal.Vietnamese) ? proposal : cue).ToArray();
}
