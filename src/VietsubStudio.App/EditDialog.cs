using System.Windows;
using System.Windows.Controls;

namespace VietsubStudio.App;

internal static class EditDialog
{
    public static string[]? Ask(Window owner, string title, string hint, params (string Label, string Text)[] fields)
    {
        var panel = new StackPanel();
        panel.Children.Add(new TextBlock { Text = hint, TextWrapping = TextWrapping.Wrap });
        var inputs = fields.Select(field =>
        {
            panel.Children.Add(new TextBlock { Text = field.Label, Margin = new Thickness(0, 12, 0, 5) });
            var input = new TextBox { Text = field.Text, TextWrapping = TextWrapping.Wrap, MaxHeight = 90, VerticalScrollBarVisibility = ScrollBarVisibility.Auto };
            panel.Children.Add(input);
            return input;
        }).ToArray();
        return Show(owner, title, panel, "Tiếp tục") ? inputs.Select(input => input.Text).ToArray() : null;
    }

    public static bool Preview(Window owner, string[] changes) =>
        Show(owner, $"Kiểm tra {changes.Length} thay đổi", new TextBox
        {
            IsReadOnly = true,
            TextWrapping = TextWrapping.Wrap,
            VerticalScrollBarVisibility = ScrollBarVisibility.Auto,
            Text = string.Join("\n\n", changes),
            Height = 340,
            VerticalContentAlignment = VerticalAlignment.Top
        }, "Áp dụng");

    private static bool Show(Window owner, string title, FrameworkElement body, string action)
    {
        var window = new Window
        {
            Owner = owner, WindowStartupLocation = WindowStartupLocation.CenterOwner,
            Width = 470, SizeToContent = SizeToContent.Height, ResizeMode = ResizeMode.NoResize,
            ShowInTaskbar = false, Title = title
        };
        var panel = new StackPanel { Margin = new Thickness(20) };
        window.Content = panel;
        panel.Children.Add(body);
        var controls = new StackPanel { Orientation = Orientation.Horizontal, HorizontalAlignment = HorizontalAlignment.Right, Margin = new Thickness(0, 16, 0, 0) };
        controls.Children.Add(new Button { Content = "Hủy", IsCancel = true, Margin = new Thickness(0, 0, 8, 0) });
        var ok = new Button { Content = action, IsDefault = true };
        ok.Click += (_, _) => window.DialogResult = true;
        controls.Children.Add(ok);
        panel.Children.Add(controls);
        return window.ShowDialog() == true;
    }
}
