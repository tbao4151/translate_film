using VietsubStudio.Core;

namespace VietsubStudio.App;

internal sealed record SceneItem(int First, int Last, string Title, string Detail)
{
    public static SceneItem[] From(Project project)
    {
        var positions = project.Cues.Select((c, i) => (c.Id, i)).ToDictionary(p => p.Id, p => p.i);
        return project.Scenes.Select(s =>
        {
            int first = positions[s.FirstId], last = positions[s.LastId];
            string time = SubtitleTimeline.Stamp(project.Cues[first].StartMs);
            return new SceneItem(first, last, $"{time}    ·    Câu {first + 1} – {last + 1}    ·    {s.Tone}", s.Summary);
        }).ToArray();
    }
}

internal sealed record FactItem(Fact Data, int Index, string Title, string Detail, bool Confirmed)
{
    public static FactItem[] From(Project project)
    {
        var positions = project.Cues.Select((c, i) => (c.Id, i)).ToDictionary(p => p.Id, p => p.i);
        var verified = project.Confirmed.ToHashSet();
        return project.Facts.Concat(verified).Distinct().Where(f => positions.ContainsKey(f.EvidenceId))
            .OrderBy(f => positions[f.EvidenceId]).Select(f =>
            {
                int i = positions[f.EvidenceId];
                string kind = f.Kind switch
                {
                    "character" => "Nhân vật",
                    "alias" => "Bí danh",
                    "relationship" => "Quan hệ",
                    "glossary" => "Thuật ngữ",
                    _ => "Sự kiện"
                };
                string target = f.Target.Length > 0 ? " → " + f.Target : "";
                bool confirmed = verified.Contains(f);
                string state = confirmed ? "Đã xác nhận" : $"AI tự đánh giá {f.Confidence}%";
                return new FactItem(f, i, $"{kind}    ·    Câu {i + 1}    ·    {state}",
                    $"{f.Subject}{target}    ·    {f.Value}\n{project.Cues[i].Chinese}", confirmed);
            }).ToArray();
    }
}

internal sealed class FilmViewModel : ObservableModel
{
    private SceneItem? _scene;
    private FactItem? _fact;
    public SceneItem[] Scenes { get; private set; } = [];
    public FactItem[] Facts { get; private set; } = [];
    public SceneItem? Scene { get => _scene; set => Set(ref _scene, value); }
    public FactItem? Fact
    {
        get => _fact;
        set { if (Set(ref _fact, value)) Notify(nameof(Confirmation)); }
    }

    public string Confirmation => Fact?.Confirmed == true ? "Bỏ xác nhận" : "Xác nhận từ mốc này";
    public void Refresh(Project? project)
    {
        var id = Fact?.Data;
        int? first = Scene?.First;
        Scenes = project == null ? [] : SceneItem.From(project);
        Facts = project == null ? [] : FactItem.From(project);
        _scene = Scenes.FirstOrDefault(s => s.First == first) ?? Scenes.FirstOrDefault();
        _fact = Facts.FirstOrDefault(f => f.Data == id) ?? Facts.FirstOrDefault();
        Notify("");
    }
}
