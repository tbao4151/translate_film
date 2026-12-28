using System.Windows;
using System.Windows.Controls;
using System.Windows.Media.Imaging;
using System.IO;
using System.Windows.Threading;
using VietsubStudio.Core;
using static VietsubStudio.App.SubtitleTimeline;

namespace VietsubStudio.App;

public partial class EditorView : UserControl
{
    private StudioViewModel Studio => (StudioViewModel)DataContext;
    private EditorViewModel Editor => Studio.Editor;
    private readonly DispatcherTimer _timer = new() { Interval = TimeSpan.FromMilliseconds(48) };
    private bool _playing, _ready, _syncing, _selecting;
    private long _position;
    private readonly PlaybackStart _start = new();
    private CancellationTokenSource? _frameRequest;
    private (long Start, long End)? _segment;
    public event EventHandler? TranslateSelected;

    public EditorView()
    {
        InitializeComponent();
        _timer.Tick += (_, _) => UpdatePlayback();
    }

    public void ResetMedia()
    {
        CloseMedia();
        _position = 0;
        if (IsLoaded) LoadMedia();
    }

    public void CloseMedia()
    {
        _frameRequest?.Cancel();
        Still.Source = null;
        _timer.Stop();
        _ready = false;
        Pause();
        Player.Close();
        Player.Source = null;
        Overlay.Text = "";
    }

    private void EditorLoaded(object sender, RoutedEventArgs e)
    {
        if (Player.Source is null) LoadMedia();
        else { ResizePreview(); _timer.Start(); RequestStill(); }
    }

    private void EditorUnloaded(object sender, RoutedEventArgs e)
    {
        _frameRequest?.Cancel();
        Pause();
        _timer.Stop();
    }

    private void LoadMedia()
    {
        if (!Studio.HasVideo || Studio.Info is null) return;
        VideoStatus.Text = "Đang mở video…";
        Seek.Maximum = Studio.Info.DurationMs;
        _timer.Start();
        Player.Source = new Uri(Studio.Video, UriKind.Absolute);
        Player.Pause();
        ResizePreview();
        SeekTo(_position);
    }

    private void MediaReady(object sender, RoutedEventArgs e)
    {
        if (Player.Source == null || !Player.HasVideo) return;
        _frameRequest?.Cancel();
        Still.Source = null;
        _ready = true;
        VideoStatus.Text = "";
        ResizePreview();
        SeekTo(_position);
        ApplySpeed();
    }

    private void MediaError(object sender, ExceptionRoutedEventArgs e)
    {
        Pause();
        _ready = false;
        VideoStatus.Text = "Đang lấy khung hình bằng FFmpeg…";
        RequestStill();
    }

    private async void RequestStill()
    {
        if (_ready || !IsLoaded || Player.Source == null || Studio.Info == null) return;
        _frameRequest?.Cancel();
        using var request = new CancellationTokenSource();
        _frameRequest = request;
        try
        {
            Still.Source = null;
            await Task.Delay(220, request.Token);
            long time = Math.Min(_position, Math.Max(0, Studio.Info.DurationMs - 100));
            var frame = await Studio.FrameAsync(time, request.Token);
            request.Token.ThrowIfCancellationRequested();
            using var stream = new MemoryStream(frame);
            var image = new BitmapImage();
            image.BeginInit();
            image.CacheOption = BitmapCacheOption.OnLoad;
            image.StreamSource = stream;
            image.EndInit();
            image.Freeze();
            Still.Source = image;
            VideoStatus.Text = "Khung hình FFmpeg · Kéo thanh thời gian để xem";
        }
        catch (OperationCanceledException) when (request.IsCancellationRequested) { }
        catch (Exception)
        {
            if (!request.IsCancellationRequested) VideoStatus.Text = "Không đọc được hình tại mốc này. Hãy thử mốc khác.";
        }
        finally { if (_frameRequest == request) _frameRequest = null; }
    }

    private void ResizePreview()
    {
        if (DataContext is not StudioViewModel { Info: { } info } || Picture is null || Frame.ActualHeight <= 0) return;
        double ratio = _ready && Player.NaturalVideoHeight > 0
            ? (double)Player.NaturalVideoWidth / Player.NaturalVideoHeight : (double)info.Width / info.Height;
        Picture.Width = Math.Min(Frame.ActualWidth, Frame.ActualHeight * ratio);
        Picture.Height = Picture.Width / ratio;
        Mask.Height = Picture.Height * Studio.MaskPercent / 100;
        Overlay.FontSize = Math.Max(1, Picture.Height * Studio.FontSize / 720);
        Overlay.Margin = new Thickness(Picture.Width * .03, 0, Picture.Width * .03, Picture.Height * .035);
    }

    private void FitFrame(object sender, SizeChangedEventArgs e) => ResizePreview();
    private void StyleChanged(object sender, RoutedPropertyChangedEventArgs<double> e) =>
        Dispatcher.BeginInvoke(ResizePreview, DispatcherPriority.DataBind);
    private void RefreshOverlay(object sender, RoutedEventArgs e) => UpdatePlayback();

    private void UpdatePlayback()
    {
        if (_playing && _ready)
        {
            long actual = (long)Player.Position.TotalMilliseconds;
            // MediaElement can reset a paused seek to zero on its first Play.
            // Wait for the clock to start and reapply the target at most once.
            var start = _start.Observe(actual, Environment.TickCount64);
            if (start == StartAction.Retry) Player.Position = TimeSpan.FromMilliseconds(_position);
            if (start != StartAction.Follow) return;
            _position = actual;
            if (_segment is { } segment && _position >= segment.End)
            {
                if (Loop.IsChecked == true) SeekTo(segment.Start);
                else Pause();
            }
        }
        if (_syncing) return;
        _syncing = true;
        Seek.Value = _position;
        _syncing = false;
        Time.Text = $"{Stamp(_position)} / {Stamp((long)Seek.Maximum)}";
        Overlay.Text = Editor.OverlayAt(_position, Studio.Bilingual);
    }

    private void SeekChanged(object sender, RoutedPropertyChangedEventArgs<double> e)
    {
        if (_syncing || !IsLoaded) return;
        _segment = null;
        SeekTo((long)e.NewValue);
    }

    private void SeekTo(long time)
    {
        _position = Math.Clamp(time, 0, (long)Seek.Maximum);
        if (_playing) _start.Arm(_position, Environment.TickCount64);
        if (_ready) Player.Position = TimeSpan.FromMilliseconds(_position);
        else RequestStill();
        if (!_playing) UpdatePlayback();
    }

    private void ApplySpeed()
    {
        if (_ready && Speed.SelectedIndex >= 0) Player.SpeedRatio = .5 + Speed.SelectedIndex * .25;
    }

    private void SpeedChanged(object sender, SelectionChangedEventArgs e) => ApplySpeed();

    public void Pause()
    {
        _playing = false;
        _segment = null;
        if (_ready) Player.Pause();
        PlayButton.Content = "Phát";
    }

    private void Play()
    {
        if (!_ready) return;
        ApplySpeed();
        Player.Play();
        _start.Arm(_position, Environment.TickCount64);
        if (_position > 0) Player.Position = TimeSpan.FromMilliseconds(_position);
        _playing = true;
        PlayButton.Content = "Tạm dừng";
    }

    private void MediaEnded(object sender, RoutedEventArgs e)
    {
        if (_segment is { } segment && Loop.IsChecked == true)
        {
            SeekTo(segment.Start);
            Play();
        }
        else { Pause(); SeekTo(0); }
    }

    private void TogglePlayback(object sender, RoutedEventArgs e)
    {
        if (_playing) Pause();
        else Play();
    }

    private void PlayCue(object sender, RoutedEventArgs e)
    {
        if (Editor.Timeline.Current is not { } cue || !_ready) return;
        long extra = (sender as Button)?.Tag is "context" ? 2000 : 0;
        _segment = (Math.Max(0, cue.StartMs - extra), Math.Min((long)Seek.Maximum, cue.EndMs + extra));
        SeekTo(_segment.Value.Start);
        Play();
    }

    private void Nudge(object sender, RoutedEventArgs e)
    {
        Pause();
        SeekTo(_position + int.Parse((string)((Button)sender).Tag));
    }

    private void SetStart(object sender, RoutedEventArgs e) { Pause(); Editor.Start = Stamp(_position); }
    private void SetEnd(object sender, RoutedEventArgs e) { Pause(); Editor.End = Stamp(_position); }

    private void CueSelected(object sender, SelectionChangedEventArgs e)
    {
        if (!_selecting && CueList.SelectedItem is CueRow row && row.Index != Editor.Timeline.Index)
            SelectCue(row.Index, true);
    }

    private void SelectCue(int index, bool seek)
    {
        _selecting = true;
        try
        {
            Editor.Select(index);
            if (seek && Editor.Timeline.Current is { } cue) { Pause(); SeekTo(cue.StartMs); }
            if (Editor.Selected is { } row) CueList.ScrollIntoView(row);
        }
        catch (Exception ex)
        {
            Studio.ReportError(ex);
            CueList.SetCurrentValue(ListBox.SelectedItemProperty, Editor.Selected);
        }
        finally { _selecting = false; }
    }

    private void SelectActive(object sender, RoutedEventArgs e)
    {
        int active = Editor.Timeline.At(_position);
        if (active < 0) { Studio.Report("Không có câu tại vị trí phát."); return; }
        SelectCue(active, false);
    }

    public void GoToCue(int index)
    {
        Editor.Query = "";
        Editor.IssuesOnly = false;
        SelectCue(index, true);
    }

    public void MoveNext()
    {
        if (Editor.Rows.FirstOrDefault(row => row.Index > Editor.Timeline.Index) is { } row) SelectCue(row.Index, true);
        else Studio.Report("Đã đến câu cuối theo bộ lọc.");
    }

    private async void Next(object sender, RoutedEventArgs e)
    {
        try { await Studio.SaveAsync(true); MoveNext(); }
        catch (Exception ex) { Studio.ReportError(ex); }
    }

    private void Edit(Action<SubtitleTimeline> action)
    {
        Pause();
        try
        {
            Editor.Apply(action);
            if (Editor.Selected is { } row) CueList.ScrollIntoView(row);
        }
        catch (Exception ex) { Studio.ReportError(ex); }
    }

    // Flush unlocks before the next edit so the store can enforce the previous lock independently.
    private async Task SaveHistoryChange(Action<SubtitleTimeline> change)
    {
        IsEnabled = false;
        try
        {
            Edit(change);
            await Studio.SaveAsync();
        }
        catch (Exception ex) { Studio.ReportError(ex); }
        finally { IsEnabled = true; }
    }

    private async void Undo(object sender, RoutedEventArgs e) => await SaveHistoryChange(t => t.Undo());
    private async void Redo(object sender, RoutedEventArgs e) => await SaveHistoryChange(t => t.Redo());
    private void Discard(object sender, RoutedEventArgs e) => Editor.DiscardDraft();
    private async void Lock(object sender, RoutedEventArgs e) => await SaveHistoryChange(t => t.ToggleLock());
    private void Merge(object sender, RoutedEventArgs e) => Edit(t => t.MergeNext());
    private void Retranslate(object sender, RoutedEventArgs e) => TranslateSelected?.Invoke(this, EventArgs.Empty);

    private void Delete(object sender, RoutedEventArgs e) => Edit(t =>
    {
        if (t.Current is not { } cue) return;
        if (MessageBox.Show(Window.GetWindow(this), $"Xóa câu {t.Index + 1} lúc {Stamp(cue.StartMs)}?\n{cue.Vietnamese}",
                "Xóa phụ đề", MessageBoxButton.YesNo, MessageBoxImage.Question, MessageBoxResult.No) == MessageBoxResult.Yes)
            t.Delete();
    });

    private void Insert(object sender, RoutedEventArgs e) => Edit(t =>
    {
        long end = Math.Min(_position + 2000, t.Cues.FirstOrDefault(c => c.StartMs >= _position)?.StartMs ?? (long)Seek.Maximum);
        var fields = EditDialog.Ask(Window.GetWindow(this), "Thêm câu", "Nhập khoảng trống trên timeline và lời Việt.",
            ("Bắt đầu", Stamp(_position)), ("Kết thúc", Stamp(end)), ("Tiếng Việt", ""));
        if (fields is not null) t.Insert(Parse(fields[0]), Parse(fields[1]), fields[2]);
    });

    private void Split(object sender, RoutedEventArgs e) => Edit(t =>
    {
        if (t.Current is not { } cue) return;
        var text = cue.Vietnamese;
        int cursor = Translation.CaretIndex;
        if (cursor <= 0 || cursor >= text.Length)
        {
            cursor = text.IndexOf(' ', text.Length / 2);
            if (cursor < 0) cursor = text.Length;
        }
        var fields = EditDialog.Ask(Window.GetWindow(this), "Tách câu",
            "Mốc tách phải nằm giữa hai mốc của câu. Lời Trung gốc sẽ được giữ cùng phần đầu.",
            ("Mốc tách", Stamp(_position)), ("Trước mốc", text[..cursor].Trim()), ("Sau mốc", text[cursor..].Trim()));
        if (fields is not null) t.Split(Parse(fields[0]), fields[1], fields[2]);
    });

    private void Replace(object sender, RoutedEventArgs e) => Edit(t =>
    {
        var owner = Window.GetWindow(this);
        var fields = EditDialog.Ask(owner, "Thay văn bản", "Tìm chính xác trong tất cả bản Việt chưa khóa, kể cả câu ẩn bởi bộ lọc.",
            ("Tìm", Editor.Query), ("Thay bằng", ""));
        if (fields is null) return;
        var preview = t.PreviewReplacement(fields[0], fields[1]);
        var changes = preview.Select((c, i) => (c, i)).Where(pair => t.Cues[pair.i] != pair.c)
            .Select(pair => $"{pair.i + 1}. {t.Cues[pair.i].Vietnamese}\n→ {pair.c.Vietnamese}").ToArray();
        if (changes.Length == 0) { Studio.Report("Không có câu cần thay."); return; }
        if (EditDialog.Preview(owner, changes)) t.ApplyReplacement(preview);
    });
}
