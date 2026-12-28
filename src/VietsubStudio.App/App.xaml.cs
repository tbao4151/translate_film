using System.Runtime.CompilerServices;
using System.Windows;
using System.Windows.Media;
using VietsubStudio.Infrastructure;

[assembly: InternalsVisibleTo("VietsubStudio.Tests")]

namespace VietsubStudio.App;

public partial class App : Application
{
    protected override void OnStartup(StartupEventArgs e)
    {
        base.OnStartup(e);
        MainWindow ??= new MainWindow(new StudioService());
        MainWindow.Show();
    }

    internal static void ApplyTheme(bool light)
    {
#pragma warning disable WPF0001
        Current.ThemeMode = light ? ThemeMode.Light : ThemeMode.Dark;
#pragma warning restore WPF0001
        void SetBrush(string key, string dark, string daylight) =>
            Current.Resources[key] = new SolidColorBrush((Color)ColorConverter.ConvertFromString(light ? daylight : dark));
        SetBrush("Page", "#10141D", "#EEF2F6");
        SetBrush("Panel", "#191F2A", "#FFFFFF");
        SetBrush("Line", "#303947", "#D6DEE8");
        SetBrush("Text", "#F1F5FB", "#162637");
        SetBrush("Soft", "#293342", "#E7EDF5");
        SetBrush("Muted", "#B0BED0", "#455567");
        SetBrush("Accent", "#76DAD3", "#086C67");
        SetBrush("Warn", "#FFBD74", "#915007");
    }
}
