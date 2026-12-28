using System.ComponentModel;
using System.IO;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Input;
using System.Windows.Threading;
using Microsoft.Win32;
using VietsubStudio.Core;

namespace VietsubStudio.App;

public partial class MainWindow : Window
{
    private readonly IStudioService _service;
    private readonly StudioViewModel _vm;
    private readonly DispatcherTimer _autosave = new() { Interval = TimeSpan.FromSeconds(1.2) };
    private readonly DispatcherTimer _clock = new() { Interval = TimeSpan.FromSeconds(1) };
    private bool _light, _closed, _closing;
    private readonly CancellationTokenSource _lifetime = new();

    public MainWindow(IStudioService service, bool restoreKey = true)
    {
        InitializeComponent();
        _service = service;
        _vm = new(service);
        DataContext = _vm;
        ApiKey.PasswordChanged += (_, _) => _vm.ClearConsent();
        _vm.ProviderChanged += () =>
        {
            ApiKey.Clear();
            try { if (_vm.IsGemini && restoreKey) ApiKey.Password = service.LoadKey(); }
            catch (Exception ex) { _vm.ReportError(ex); }
        };
        Width = Math.Min(Width, SystemParameters.WorkArea.Width);
        Height = Math.Min(Height, SystemParameters.WorkArea.Height);
        _vm.VideoChanged += Desk.ResetMedia;
        _vm.Editor.Changed += QueueSave;
        _vm.NotesChanged += QueueSave;
        _autosave.Tick += async (_, _) =>
        {
            _autosave.Stop();
            if (_vm.Idle) await Save();
        };
        _clock.Tick += (_, _) => _vm.Tick();
        _clock.Start();
        Loaded += async (_, _) => await _vm.InspectHardwareAsync(_lifetime.Token);
        Closed += (_, _) => { _lifetime.Cancel(); _lifetime.Dispose(); };
        try { if (restoreKey) ApiKey.Password = service.LoadKey(); }
        catch (Exception ex) { _vm.ReportError(ex); }
    }

    private void QueueSave()
    {
        _autosave.Stop();
        _autosave.Start();
    }

    private async Task<bool> Save(bool manual = false)
    {
        try { await _vm.SaveAsync(manual); return true; }
        catch (Exception ex) { _vm.ReportError(ex); return false; }
    }

    private async void ClosingWindow(object? sender, CancelEventArgs e)
    {
        if (_closed) return;
        e.Cancel = true;
        if (_closing) return;
        if (_vm.Busy)
        {
            _vm.Cancel();
            _vm.Report("Đang dừng tác vụ. Đóng cửa sổ lần nữa khi đã dừng.");
            return;
        }
        _closing = true;
        IsEnabled = false;
        _autosave.Stop();
        Desk.Pause();
        var saved = await Save();
        if (!saved && MessageBox.Show(this, "Chưa lưu được thay đổi. Thoát và bỏ các thay đổi chưa lưu?",
                "Đóng Vietsub Studio", MessageBoxButton.YesNo, MessageBoxImage.Warning, MessageBoxResult.No) != MessageBoxResult.Yes)
        {
            _closing = false;
            IsEnabled = true;
            return;
        }
        _clock.Stop();
        _autosave.Stop();
        Desk.CloseMedia();
        _closed = true;
        _ = Dispatcher.BeginInvoke(Close);
    }

    private string? Choose(string filter)
    {
        var picker = new OpenFileDialog { Filter = filter, CheckFileExists = true };
        return picker.ShowDialog(this) == true ? picker.FileName : null;
    }

    private async void OpenVideo(object sender, RoutedEventArgs e)
    {
        Desk.Pause();
        if (Choose("Phim|*.mp4;*.mkv;*.mov;*.avi;*.webm;*.ts") is { } path)
            await _vm.OpenAsync(path);
    }

    private void PickSubtitle(object sender, RoutedEventArgs e)
    {
        if (Choose("Phụ đề tiếng Trung|*.srt;*.ass") is { } path) _vm.SubtitlePath = path;
    }

    private void ClearSubtitle(object sender, RoutedEventArgs e) => _vm.SubtitlePath = "";

    private async void ImportVietnamese(object sender, RoutedEventArgs e)
    {
        Desk.Pause();
        if (Choose("Phụ đề tiếng Việt|*.srt;*.ass") is { } path)
            await _vm.ImportVietnameseAsync(path, changes => EditDialog.Preview(this, changes));
    }

    private async void History(object sender, RoutedEventArgs e)
    {
        Desk.Pause();
        await _vm.HistoryAsync(items => EditDialog.ChooseRevision(this, items),
            changes => EditDialog.Preview(this, changes));
    }

    private void PickWhisper(object sender, RoutedEventArgs e)
    {
        if (Choose("Whisper.cpp|whisper-cli.exe") is { } path) _vm.WhisperExe = path;
    }

    private void PickModel(object sender, RoutedEventArgs e)
    {
        if (Choose("Whisper đa ngôn ngữ|*.bin") is { } path) _vm.ModelPath = path;
    }

    private void GoGemini(object sender, RoutedEventArgs e) => _vm.Page = 1;
    private void GoSource(object sender, RoutedEventArgs e) => _vm.Page = 0;
    private void Cancel(object sender, RoutedEventArgs e) => _vm.Cancel();
    private async void Recognize(object sender, RoutedEventArgs e) => await _vm.RecognizeAsync(false, "");
    private async void ListModels(object sender, RoutedEventArgs e) => await _vm.GetModelsAsync(ApiKey.Password);

    private void SaveKey(object sender, RoutedEventArgs e)
    {
        if (!_vm.IsGemini) return;
        try
        {
            if (string.IsNullOrWhiteSpace(ApiKey.Password)) throw new InvalidOperationException("Hãy nhập khóa trước.");
            _service.SaveKey(ApiKey.Password);
            _vm.Report("Đã lưu khóa trong tài khoản Windows.");
        }
        catch (Exception ex) { _vm.ReportError(ex); }
    }

    private void ClearKey(object sender, RoutedEventArgs e)
    {
        if (!_vm.IsGemini) return;
        if (MessageBox.Show(this, "Xóa khóa Gemini đã lưu trên máy?", "Xóa khóa", MessageBoxButton.YesNo,
                MessageBoxImage.Question, MessageBoxResult.No) != MessageBoxResult.Yes) return;
        try
        {
            _service.SaveKey("");
            ApiKey.Clear();
            _vm.Report("Đã xóa khóa Gemini trên máy.");
        }
        catch (Exception ex) { _vm.ReportError(ex); }
    }

    private bool CheckTranslation()
    {
        Desk.Pause();
        try
        {
            _vm.TranslationSettings(ApiKey.Password);
            return true;
        }
        catch (Exception ex)
        {
            _vm.Page = 1;
            _vm.ReportError(ex);
            return false;
        }
    }

    private async void RecognizeAndTranslate(object sender, RoutedEventArgs e)
    {
        if (CheckTranslation()) await _vm.RecognizeAsync(true, ApiKey.Password);
    }

    private async void Translate(object sender, RoutedEventArgs e)
    {
        if (CheckTranslation()) await _vm.TranslateAsync(ApiKey.Password);
    }

    private async void Retranslate(object? sender, EventArgs e)
    {
        var cue = _vm.Editor.Timeline.Current;
        if (cue is null || cue.Locked || !CheckTranslation()) return;
        if (MessageBox.Show(this, $"Dịch lại câu {_vm.Editor.Timeline.Index + 1} và thay bản Việt hiện tại?",
                "Dịch lại một câu", MessageBoxButton.YesNo, MessageBoxImage.Question) == MessageBoxResult.Yes)
            await _vm.TranslateAsync(ApiKey.Password, [cue.Id]);
    }

    private async void ConfirmFact(object sender, RoutedEventArgs e)
    {
        if (_vm.Film.Fact is { } item) await _vm.ConfirmFactAsync(item);
    }

    private void OpenEvidence(object sender, RoutedEventArgs e)
    {
        int? index = ((Button)sender).Tag is "fact" ? _vm.Film.Fact?.Index : _vm.Film.Scene?.First;
        if (index == null) return;
        _vm.Page = 2;
        _ = Dispatcher.InvokeAsync(() => Desk.GoToCue(index.Value), DispatcherPriority.Loaded);
    }

    private async void PreviewScene(object sender, RoutedEventArgs e)
    {
        if (_vm.Film.Scene is { } scene && CheckTranslation())
            await _vm.PreviewSceneAsync(ApiKey.Password, scene, changes => EditDialog.Preview(this, changes));
    }

    private async void Export(object sender, RoutedEventArgs e)
    {
        Desk.Pause();
        if (!_vm.HasProject) return;
        var picker = new SaveFileDialog
        {
            Filter = "Phụ đề SRT|*.srt|Phụ đề ASS|*.ass|MP4 gắn chữ|*.mp4|MKV bật/tắt chữ|*.mkv",
            FileName = Path.GetFileNameWithoutExtension(_vm.Video) + ".vi",
            AddExtension = true, OverwritePrompt = false, Title = "Xuất thành tệp mới"
        };
        if (picker.ShowDialog(this) != true) return;
        string path = picker.FileName;
        if (Path.GetExtension(path).Equals(".vi", StringComparison.OrdinalIgnoreCase))
            path += new[] { ".srt", ".ass", ".mp4", ".mkv" }[picker.FilterIndex - 1];
        if (File.Exists(path))
        {
            _vm.Report("Tên tệp đã tồn tại. Chọn tên khác để giữ nguyên dữ liệu.");
            return;
        }
        await _vm.ExportAsync(path);
    }

    private void ToggleTheme(object sender, RoutedEventArgs e)
    {
        _light = !_light;
        App.ApplyTheme(_light);
        Theme.Content = _light ? "Chế độ tối" : "Chế độ sáng";
    }

    private async void OnShortcut(object sender, KeyEventArgs e)
    {
        if (_vm.Busy || Keyboard.Modifiers != ModifierKeys.Control) return;
        if (e.Key == Key.S)
        {
            e.Handled = true;
            await Save(true);
        }
        else if (e.Key == Key.Enter && _vm.Page == 2)
        {
            e.Handled = true;
            if (await Save(true)) Desk.MoveNext();
        }
    }
}
