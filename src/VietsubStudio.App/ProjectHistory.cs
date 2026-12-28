using VietsubStudio.Core;

namespace VietsubStudio.App;

internal sealed partial class StudioViewModel
{
    public Task HistoryAsync(Func<RevisionInfo[], long?> select, Func<string[], bool> approve) =>
        RunAsync("Đang đọc lịch sử bản lưu…", async ct =>
        {
            if (Project is not { } project) return;
            var history = await service.HistoryAsync(project, ct);
            ct.ThrowIfCancellationRequested();
            if (history.Length == 0)
            {
                Report("Nguồn này mới có một bản lưu.");
                return;
            }
            if (select(history) is not { } id)
            {
                Report("Đã đóng lịch sử bản lưu.");
                return;
            }
            var preview = await service.PreviewRevisionAsync(project, id, ct);
            var changes = Compare(project, preview).ToArray();
            ct.ThrowIfCancellationRequested();
            if (changes.Length == 0 || !approve(changes))
            {
                Report(changes.Length == 0 ? "Nội dung đã khớp bản được chọn." : "Đã giữ bản đang biên tập.");
                return;
            }
            var restored = await service.RestoreRevisionAsync(project, id, ct);
            SetProject(restored);
            ClearConsent();
            Page = 2;
            Report($"Đã khôi phục bản {id} thành bản {restored.Revision}.");
        });

    private static IEnumerable<string> Compare(Project current, Project prior)
    {
        static string Describe(Cue c) =>
            $"{SubtitleTimeline.Stamp(c.StartMs)} – {SubtitleTimeline.Stamp(c.EndMs)}{(c.Locked ? "   ·   Đã khóa" : "")}\n" +
            $"{c.Chinese}\n{c.Vietnamese}" + (c.Issue.Length == 0 ? "" : $"\n{c.Issue}");
        static string Evidence(Fact f) => $"{f.Subject} {f.Target} · {f.Value} ({f.EvidenceId})";
        if (current.Notes != prior.Notes) yield return $"Ghi chú\n{current.Notes}\n→ {prior.Notes}";
        foreach (var fact in current.Confirmed.Except(prior.Confirmed)) yield return $"Bỏ xác nhận · {Evidence(fact)}";
        foreach (var fact in prior.Confirmed.Except(current.Confirmed)) yield return $"Xác nhận lại · {Evidence(fact)}";
        var before = current.Cues.ToDictionary(c => c.Id);
        foreach (var cue in prior.Cues)
        {
            if (!before.Remove(cue.Id, out var original)) yield return $"Thêm lại · {Describe(cue)}";
            else if (original != cue) yield return $"{Describe(original)}\n→ {Describe(cue)}";
        }
        foreach (var removed in before.Values) yield return $"Bỏ câu · {Describe(removed)}";
    }
}
