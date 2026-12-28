using System.Windows;
using System.Windows.Controls;
using System.Windows.Media;
using System.Windows.Media.Imaging;
using System.Windows.Threading;
using VietsubStudio.App;
using VietsubStudio.Infrastructure;
using VietsubStudio.Media;

namespace VietsubStudio.Tests;

public sealed class DesktopSmokeTests
{
    [Fact]
    public async Task RealWindowImportsEditsAutosavesReopensAndExports()
    {
        using var files = new ScratchDirectory();
        string video = Path.Combine(files.Path, "Buổi sáng.mp4");
        string srt = Path.Combine(files.Path, "zh.srt");
        string output = Path.Combine(files.Path, "vi.srt");
        await File.WriteAllTextAsync(srt, """
            1
            00:00:00,100 --> 00:00:02,200
            早上好。

            2
            00:00:02,500 --> 00:00:05,500
            今天想去哪儿？
            """);
        await NativeTool.FfmpegAsync(["-f", "lavfi", "-i", "testsrc2=s=480x270:r=15:d=6",
            "-f", "lavfi", "-i", "sine=duration=6", "-c:v", "libx264", "-c:a", "aac", "-metadata:s:a:0", "language=zho", video], default);
        var finished = new TaskCompletionSource(TaskCreationOptions.RunContinuationsAsynchronously);
        var thread = new Thread(() =>
        {
            try
            {
                var app = new App.App { ShutdownMode = ShutdownMode.OnExplicitShutdown };
                app.InitializeComponent();
                app.DispatcherUnhandledException += (_, e) =>
                {
                    e.Handled = true;
                    finished.TrySetException(e.Exception);
                    app.Dispatcher.BeginInvokeShutdown(DispatcherPriority.Send);
                };
                var service = new StudioService(files.Path, new MediaEngine(), (_, _, _) => throw new InvalidOperationException());
                var window = new MainWindow(service, restoreKey: false) { ShowInTaskbar = false, ShowActivated = false };
                app.MainWindow = window;
                app.Dispatcher.InvokeAsync(async () =>
                {
                    try
                    {
                        var vm = Assert.IsType<StudioViewModel>(window.DataContext);
                        window.ApiKey.Password = Guid.NewGuid().ToString("N");
                        vm.Consent = true;
                        window.ProviderPicker.SelectedIndex = 1;
                        Assert.Empty(window.ApiKey.Password);
                        Assert.False(vm.Consent);
                        window.ProviderPicker.SelectedIndex = 0;
                        await vm.OpenAsync(video);
                        Assert.True(vm.HasVideo, vm.Status);
                        Assert.Equal(1, vm.SelectedAudio?.Index);
                        await app.Dispatcher.InvokeAsync(window.UpdateLayout, DispatcherPriority.ApplicationIdle);
                        var path = Environment.GetEnvironmentVariable("VSS_SCREENSHOT");
                        if (!string.IsNullOrEmpty(path)) Capture(window, path);
                        window.Theme.RaiseEvent(new RoutedEventArgs(Button.ClickEvent));
                        await app.Dispatcher.InvokeAsync(window.UpdateLayout, DispatcherPriority.ApplicationIdle);
                        if (!string.IsNullOrEmpty(path)) Capture(window, Path.ChangeExtension(path, "light.png"));
                        window.Theme.RaiseEvent(new RoutedEventArgs(Button.ClickEvent));
                        vm.SubtitlePath = srt;
                        await vm.RecognizeAsync(false, "");
                        Assert.True(vm.HasProject, vm.Status);
                        await app.Dispatcher.InvokeAsync(window.UpdateLayout, DispatcherPriority.ApplicationIdle);
                        var view = window.Desk;
                        Assert.True(view.IsLoaded);
                        Assert.Equal(2, view.CueList.Items.Count);
                        view.Translation.Text = "Chào buổi sáng.";
                        await WaitUntil(() => vm.Project?.Cues[0].Vietnamese == "Chào buổi sáng.");
                        view.CueList.SelectedIndex = 1;
                        Assert.Equal(1, vm.Editor.Timeline.Index);
                        view.Translation.Text = "Hôm nay đi đâu?";
                        await vm.SaveAsync();
                        view.Seek.Value = 2800;
                        Assert.Equal("Hôm nay đi đâu?", view.Overlay.Text);
                        await app.Dispatcher.InvokeAsync(window.UpdateLayout, DispatcherPriority.ApplicationIdle);
                        if (!string.IsNullOrEmpty(path)) Capture(window, Path.ChangeExtension(path, "editor.png"));
                        if (Environment.GetEnvironmentVariable("VSS_PLAYBACK") == "1")
                        {
                            await WaitUntil(() => view.Player.HasVideo && view.Player.HasAudio);
                            view.Player.IsMuted = true;
                            view.PlayButton.RaiseEvent(new RoutedEventArgs(Button.ClickEvent));
                            await WaitUntil(() => view.Seek.Value > 3100);
                            view.Pause();
                        }
                        await vm.OpenAsync(video);
                        Assert.Equal("Hôm nay đi đâu?", vm.Project!.Cues[1].Vietnamese);
                        await vm.ExportAsync(output);
                        Assert.True(File.Exists(output), vm.Status);
                        Assert.Contains("Chào buổi sáng.", await File.ReadAllTextAsync(output));
                        window.Close();
                        await WaitUntil(() => !window.IsVisible);
                        finished.TrySetResult();
                    }
                    catch (Exception ex) { finished.TrySetException(ex); }
                    finally
                    {
                        window.Desk.CloseMedia();
                        app.Dispatcher.BeginInvokeShutdown(DispatcherPriority.ApplicationIdle);
                    }
                });
                Dispatcher.Run();
            }
            catch (Exception ex) { finished.TrySetException(ex); }
        }) { IsBackground = true };
        thread.SetApartmentState(ApartmentState.STA);
        thread.Start();
        await finished.Task.WaitAsync(TimeSpan.FromSeconds(45));
        Assert.True(thread.Join(TimeSpan.FromSeconds(5)));
    }

    private static async Task WaitUntil(Func<bool> test)
    {
        for (int i = 0; i < 100 && !test(); i++) await Task.Delay(80);
        Assert.True(test());
    }

    private static void Capture(Window window, string path)
    {
        var content = (FrameworkElement)window.Content;
        var bitmap = new RenderTargetBitmap((int)content.ActualWidth, (int)content.ActualHeight, 96, 96, PixelFormats.Pbgra32);
        bitmap.Render(content);
        var encoder = new PngBitmapEncoder();
        encoder.Frames.Add(BitmapFrame.Create(bitmap));
        using var stream = new FileStream(path, FileMode.CreateNew, FileAccess.Write);
        encoder.Save(stream);
    }
}
