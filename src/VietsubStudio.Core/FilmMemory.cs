namespace VietsubStudio.Core;

public sealed record Scene(string FirstId, string LastId, string Summary, string Tone);
public sealed record Fact(string Kind, string Subject, string Target, string Value, string EvidenceId, int Confidence);
public sealed record FilmAnalysis(string Summary, Scene[] Scenes, Fact[] Facts);

public interface IFilmMemory
{
    string? Find(string fingerprint);
    void Remember(string fingerprint, string response);
    void StoreAnalysis(FilmAnalysis analysis);
    void StoreBatch(IReadOnlyList<Cue> batch);
}

// A future voice track is derived from a reviewed script. No synthesis runs in the subtitle workflow.
public sealed record VoiceLine(Cue Subtitle, string CharacterId, string VoiceId, string Emotion);
public interface IVoiceRenderer
{
    Task RenderAsync(IReadOnlyList<VoiceLine> script, Stream destination, CancellationToken ct);
}
