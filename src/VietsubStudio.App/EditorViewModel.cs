using System.ComponentModel;
using System.Runtime.CompilerServices;
using VietsubStudio.Core;

namespace VietsubStudio.App;

internal abstract class ObservableModel : INotifyPropertyChanged
{
    public event PropertyChangedEventHandler? PropertyChanged;

    protected void Notify([CallerMemberName] string name = "") =>
        PropertyChanged?.Invoke(this, new PropertyChangedEventArgs(name));

    protected bool Set<T>(ref T property, T value, [CallerMemberName] string name = "")
    {
        if (EqualityComparer<T>.Default.Equals(property, value)) return false;
        property = value;
        Notify(name);
        return true;
    }
}

internal sealed record CueRow(int Index, Cue Cue, Cue? Next)
{
    public string Time => SubtitleTimeline.Stamp(Cue.StartMs);
    public string Source => string.IsNullOrWhiteSpace(Cue.Chinese) ? "—" : Cue.Chinese;
    public string Text => Cue.Vietnamese.Length == 0 ? "Chưa dịch" : Cue.Vietnamese;
    public string Warning { get; } = string.Join(" · ", Cue.Issue.Split(" · ")
        .Concat(SubtitleQuality.Check(Cue, Next).Split(" · ")).Where(s => s.Length > 0).Distinct());
    public string Marker => Cue.Locked ? "Đã khóa" : Warning.Length > 0 ? "Rà soát" : "";
    public bool Matches(string query, bool issuesOnly) =>
        (!issuesOnly || Warning.Length > 0) &&
        (query.Length == 0 || Time.Contains(query) || (Index + 1).ToString() == query ||
         Cue.Chinese.Contains(query, StringComparison.OrdinalIgnoreCase) ||
         Cue.Vietnamese.Contains(query, StringComparison.OrdinalIgnoreCase));
}

internal sealed class EditorViewModel : ObservableModel
{
    private string _query = "", _text = "", _start = "", _end = "";
    private bool _issuesOnly;

    public event Action? Changed;
    public SubtitleTimeline Timeline { get; private set; } = new([], 0);
    public CueRow[] Rows { get; private set; } = [];
    public CueRow? Selected => Rows.FirstOrDefault(r => r.Index == Timeline.Index);
    public bool CanEdit => Timeline.Current?.Locked == false;
    public string Heading => Timeline.Current is { } c
        ? $"Câu {Timeline.Index + 1} / {Timeline.Cues.Length}     •     {c.Origin}"
        : "Chưa có câu nào";
    public string LockAction => Timeline.Current?.Locked == true ? "Mở khóa" : "Khóa câu";
    public string Chinese => Timeline.Current?.Chinese ?? "";
    public string Warning => Timeline.Current is { } c
        ? new CueRow(Timeline.Index, c, Timeline.Cues.ElementAtOrDefault(Timeline.Index + 1)).Warning : "";
    public string Count => $"{Rows.Length:N0} câu";
    public string Text { get => _text; set { if (Set(ref _text, value)) Changed?.Invoke(); } }
    public string Start { get => _start; set { if (Set(ref _start, value)) Changed?.Invoke(); } }
    public string End { get => _end; set { if (Set(ref _end, value)) Changed?.Invoke(); } }
    public bool IssuesOnly { get => _issuesOnly; set { if (Set(ref _issuesOnly, value)) Filter(); } }
    public string Query { get => _query; set { if (Set(ref _query, value)) Filter(); } }

    public void Load(Project? project)
    {
        Timeline = new(project?.Cues ?? [], project?.Info.DurationMs ?? 0);
        _query = "";
        _issuesOnly = false;
        Refresh();
    }

    private void Refresh(bool refreshRows = true)
    {
        _text = Timeline.Current?.Vietnamese ?? "";
        _start = SubtitleTimeline.Stamp(Timeline.Current?.StartMs ?? 0);
        _end = SubtitleTimeline.Stamp(Timeline.Current?.EndMs ?? 0);
        if (refreshRows) Filter();
        Notify("");
    }

    private void Filter()
    {
        var query = Query.Trim();
        Rows = Timeline.Cues.Select((cue, i) => new CueRow(i, cue, Timeline.Cues.ElementAtOrDefault(i + 1)))
            .Where(row => row.Matches(query, IssuesOnly)).ToArray();
        Notify(nameof(Rows));
        Notify(nameof(Selected));
        Notify(nameof(Count));
    }

    public bool CommitDraft()
    {
        if (!CanEdit) return false;
        var before = Timeline.Cues;
        Timeline.Edit(Text, SubtitleTimeline.Parse(Start), SubtitleTimeline.Parse(End));
        if (before == Timeline.Cues) return false;
        Filter();
        Notify(nameof(Warning));
        Notify(nameof(Timeline));
        Changed?.Invoke();
        return true;
    }

    public void Select(int index)
    {
        if (index == Timeline.Index) return;
        CommitDraft();
        Timeline.Select(index);
        Refresh(false);
    }

    public void DiscardDraft() => Refresh(false);

    public void Apply(Action<SubtitleTimeline> change)
    {
        CommitDraft();
        var before = Timeline.Cues;
        change(Timeline);
        if (before != Timeline.Cues) Changed?.Invoke();
        Refresh();
    }

    public string OverlayAt(long position, bool bilingual)
    {
        int active = Timeline.At(position);
        if (active < 0) return "";
        var cue = Timeline.Cues[active];
        var text = active == Timeline.Index ? Text : cue.Vietnamese;
        return bilingual ? $"{text}\n{cue.Chinese}".Trim() : text;
    }
}
