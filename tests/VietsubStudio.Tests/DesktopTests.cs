using VietsubStudio.App;
using VietsubStudio.Core;

namespace VietsubStudio.Tests;

public class DesktopTests
{
    [Fact]
    public void FirstPlayReappliesThePausedSeekOnceWhenTheMediaClockResets()
    {
        var start = new PlaybackStart();
        start.Arm(3500, 10000);
        Assert.Equal(StartAction.Wait, start.Observe(3500, 10048));
        Assert.Equal(StartAction.Wait, start.Observe(32, 10096));
        Assert.Equal(StartAction.Retry, start.Observe(80, 10144));
        Assert.Equal(StartAction.Wait, start.Observe(124, 10192));
        Assert.Equal(StartAction.Follow, start.Observe(3610, 10240));
        Assert.Equal(StartAction.Follow, start.Observe(0, 10300));
    }

    [Fact]
    public void ANewSeekSupersedesPendingPlaybackAndAnUnseekableClockCannotFreezeTheUi()
    {
        var start = new PlaybackStart();
        start.Arm(9300, 5000);
        start.Arm(1200, 5050);
        Assert.Equal(StartAction.Follow, start.Observe(1250, 5100));
        start.Arm(9400, 6000);
        Assert.Equal(StartAction.Retry, start.Observe(10, 6300));
        Assert.Equal(StartAction.Follow, start.Observe(700, 7200));
        start.Arm(0, 9000);
        Assert.Equal(StartAction.Follow, start.Observe(0, 9001));
    }

    private static Cue[] Sample() =>
    [
        new("a", 200, 1800, "是我", "Là tôi."),
        new("b", 2000, 3800, "再见", "Tạm biệt."),
        new("c", 5000, 6800, "是我", "Là tôi.", true)
    ];

    [Theory]
    [InlineData("100:20:30,012", 361230012)]
    [InlineData("2.7", 2700)]
    [InlineData("4,325", 4325)]
    public void ParseAndStampRoundTrip(string value, long expected)
    {
        Assert.Equal(expected, SubtitleTimeline.Parse(value));
        Assert.Equal(expected, SubtitleTimeline.Parse(SubtitleTimeline.Stamp(expected)));
    }

    [Fact]
    public void InvalidTimeCannotCorruptOrLoseDraft()
    {
        var editor = new EditorViewModel();
        editor.Load(new("clip", new(7000, 320, 180, "h264", [], []), Sample(), 1));
        editor.Text = "Tôi đây.";
        editor.Start = "00:60:00,000";
        Assert.Throws<FormatException>(() => editor.Select(1));
        Assert.Equal(0, editor.Timeline.Index);
        Assert.Equal("Tôi đây.", editor.Text);
        editor.Start = "0,2";
        editor.End = "2.1";
        Assert.Throws<InvalidOperationException>(() => editor.Select(1));
        editor.End = "2";
        editor.Select(1);
        Assert.Equal("Tôi đây.", editor.Timeline.Cues[0].Vietnamese);
        Assert.Equal(2000, editor.Timeline.Cues[0].EndMs);
    }

    [Fact]
    public void TimelineBoundarySplitMergeDeleteAndHistory()
    {
        var original = Sample();
        var timeline = new SubtitleTimeline(original, 7000);
        Assert.Equal(-1, timeline.At(199));
        Assert.Equal(0, timeline.At(200));
        Assert.Equal(-1, timeline.At(1800));
        Assert.Equal(1, timeline.At(2000));
        Assert.Equal(-1, timeline.At(6800));
        Assert.Throws<InvalidOperationException>(() => timeline.Split(1800, "A", "B"));
        timeline.Split(1000, "Là", "tôi.");
        Assert.Equal(1, timeline.Index);
        Assert.Equal(1000, timeline.Current!.StartMs);
        Assert.Equal(1800, timeline.Current.EndMs);
        Assert.Equal(4, timeline.Cues.Select(c => c.Id).Distinct().Count());
        timeline.Select(0);
        timeline.MergeNext();
        Assert.Equal(original[0], timeline.Current! with { Origin = "" });
        timeline.Delete();
        Assert.Equal(2, timeline.Cues.Length);
        timeline.Undo();
        Assert.Equal(3, timeline.Cues.Length);
        timeline.Redo();
        Assert.Equal(2, timeline.Cues.Length);
        timeline.Insert(200, 1800, "Là tôi.");
        Assert.False(timeline.CanRedo);
        Assert.Throws<InvalidOperationException>(() => timeline.Insert(250, 1500, "trùng"));
        Assert.Equal(3, original.Length);
    }

    [Fact]
    public void LockedRowsSurviveReplacementAndStructuralEdits()
    {
        var timeline = new SubtitleTimeline(Sample(), 7000);
        var preview = timeline.PreviewReplacement("Là", "Chính là");
        Assert.Equal("Là tôi.", timeline.Current!.Vietnamese);
        timeline.ApplyReplacement(preview);
        Assert.Equal("Chính là tôi.", timeline.Current.Vietnamese);
        Assert.Equal("Là tôi.", timeline.Cues[2].Vietnamese);
        timeline.Select(1);
        Assert.Throws<InvalidOperationException>(timeline.MergeNext);
        timeline.Select(2);
        Assert.Throws<InvalidOperationException>(timeline.Delete);
        Assert.Throws<InvalidOperationException>(() => timeline.Edit("Tôi đây.", 5000, 6800));
        timeline.ToggleLock();
        timeline.Edit("Tôi đây.", 5000, 6800);
        Assert.Equal("Tôi đây.", timeline.Current!.Vietnamese);
    }

    [Fact]
    public void FilterOverlayAndUndoHandleUnsavedDraft()
    {
        var editor = new EditorViewModel();
        var sample = Sample();
        sample[0] = sample[0] with { Vietnamese = "", Issue = "Chưa dịch" };
        editor.Load(new("clip", new(7000, 320, 180, "h264", [], []), sample, 1));
        editor.IssuesOnly = true;
        Assert.Single(editor.Rows);
        editor.Text = "Tôi đây.";
        Assert.Equal("Tôi đây.\n是我", editor.OverlayAt(500, true));
        Assert.Equal("", editor.OverlayAt(1800, false));
        Assert.True(editor.CommitDraft());
        Assert.Empty(editor.Rows);
        editor.Apply(t => t.Undo());
        Assert.Single(editor.Rows);
        editor.IssuesOnly = false;
        editor.Query = "是我";
        Assert.Equal(2, editor.Rows.Length);
    }

    [Fact]
    public void ChangingProviderClearsConsentPriceAndModelSelection()
    {
        var vm = new StudioViewModel(null!) { Model = "fixture", Consent = true, ConfirmedFree = true, UsdLimit = "1" };
        vm.Provider = ProviderKind.OpenRouter;
        Assert.Empty(vm.UsdLimit);
        Assert.Empty(vm.Model);
        Assert.False(vm.ConfirmedFree);
        Assert.False(vm.Consent);
        vm.Model = "fixture/test";
        vm.Consent = true;
        vm.ConfirmedFree = true;
        Assert.Throws<InvalidOperationException>(() => vm.TranslationSettings("sample"));
        vm.UsdLimit = vm.InputRate = vm.OutputRate = "1";
        Assert.Equal(ProviderKind.OpenRouter, vm.TranslationSettings("sample").Provider);
    }

    [Fact]
    public void GeminiRequiresConsentAndExplicitCostSelection()
    {
        var vm = new StudioViewModel(null!) { Model = "example" };
        Assert.Throws<InvalidOperationException>(() => vm.TranslationSettings("sample"));
        vm.Consent = true;
        Assert.Throws<InvalidOperationException>(() => vm.TranslationSettings("sample"));
        vm.InputRate = "0,3";
        vm.OutputRate = "0.4";
        vm.UsdLimit = "2";
        Assert.Equal(new ApiBudget(.3m, .4m, 2), vm.TranslationSettings("sample").Budget);
        vm.ConfirmedFree = true;
        Assert.Equal(0, vm.TranslationSettings("sample").Budget.MaxUsd);
        vm.Requests = "0";
        Assert.Throws<InvalidOperationException>(() => vm.TranslationSettings("sample"));
    }
}
