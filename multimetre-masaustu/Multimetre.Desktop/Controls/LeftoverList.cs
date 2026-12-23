using System.Text.Json.Nodes;
using System.Windows;
using System.Windows.Controls;
using Multimetre.Desktop.Services;
using Wpf.Ui.Controls;
using Button = Wpf.Ui.Controls.Button;

namespace Multimetre.Desktop.Controls;

/// <summary>
/// Forgotten servers, one row each, with "Kapat" and "Kalsın". Shared by the panel's page and the warning window.
/// The collector decides what is on the list and does the closing; this only shows it and passes the click on.
/// </summary>
public sealed class LeftoverList : StackPanel
{
    private bool _busy;

    /// <summary>Only the ones that keep the processor busy and were not answered with "Kalsın" (warning window).</summary>
    public bool OnlyWarnings { get; init; }
    public int Count { get; private set; }
    public event Action? Changed;

    public async Task RefreshAsync()
    {
        if (_busy) return;
        Show(await Api.GetAsync("api/leftovers"));
    }

    private void Show(JsonNode? data)
    {
        var items = data.A("items").Where(i => !OnlyWarnings || (i.B("busy") == true && i.B("muted") != true)).ToList();
        Count = items.Count;
        Children.Clear();
        foreach (var i in items)
        {
            if (Children.Count > 0) Children.Add(Ui.Divider(new Thickness(0, 12, 0, 12)));
            Children.Add(Row(i));
        }
        Changed?.Invoke();
    }

    private Grid Row(JsonNode i)
    {
        var g = new Grid();
        g.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
        g.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });

        bool busy = i.B("busy") == true;
        var head = new WrapPanel();
        head.Children.Add(Ui.Text(i.S("project") ?? "Bilinmeyen klasör", "Body", 14, FontWeights.SemiBold, margin: new Thickness(0, 0, 10, 0)));
        head.Children.Add(Ui.Pill(busy ? Level.Dikkat : Level.None, busy ? $"{Fmt.F1(i.D("cores"))} çekirdek kullanıyor" : "Sessiz"));

        var ports = string.Join(", ", i.A("ports").Select(p => p.ToJsonString()));
        var text = new StackPanel { Margin = new Thickness(0, 0, 16, 0) };
        text.Children.Add(head);
        text.Children.Add(Ui.Text(i.S("kind") + (ports == "" ? "" : $" · port {ports}"), "Body", 13, margin: new Thickness(0, 3, 0, 0)));
        text.Children.Add(Ui.Caption($"{Fmt.Full(i.D("started") ?? 0)} tarihinden beri açık · {State(i.S("state"))}"
                                     + (i.B("muted") == true ? " · uyarı kapalı" : ""), new Thickness(0, 2, 0, 0)));
        var error = Ui.Text("Kapatılamadı. Görev Yöneticisi'nden deneyin.", "Caption", brushKey: "SystemFillColorCriticalBrush");
        error.Visibility = Visibility.Collapsed;
        text.Children.Add(error);
        g.Children.Add(text);

        var buttons = new StackPanel { Orientation = Orientation.Horizontal, VerticalAlignment = VerticalAlignment.Center };
        var close = new Button { Content = "Kapat", Appearance = ControlAppearance.Primary, MinWidth = 76 };
        var keep = new Button { Content = "Kalsın", MinWidth = 76, Margin = new Thickness(8, 0, 0, 0), ToolTip = "Bu sunucu için bir daha uyarma" };
        if (i.B("muted") == true) keep.Visibility = Visibility.Collapsed;
        buttons.Children.Add(close);
        buttons.Children.Add(keep);
        Grid.SetColumn(buttons, 1);
        g.Children.Add(buttons);

        var id = i.S("id") ?? "";
        close.Click += async (_, _) => await Send("close", id, buttons, error);
        keep.Click += async (_, _) => await Send("keep", id, buttons, error);
        return g;
    }

    private async Task Send(string action, string id, UIElement buttons, UIElement error)
    {
        _busy = true;
        buttons.IsEnabled = false;
        error.Visibility = Visibility.Collapsed;
        bool ok = false;
        try { ok = (await Api.PostAsync("api/leftovers/" + action, new { id }, TimeSpan.FromSeconds(12))).B("ok") == true; }
        catch { /* shown below */ }
        _busy = false;
        buttons.IsEnabled = true;
        if (!ok) { error.Visibility = Visibility.Visible; return; }
        try { await RefreshAsync(); } catch { /* the next poll brings the list */ }
    }

    private static string State(string? s) => s switch
    {
        "closed" => "başlatan Claude oturumu kapanmış",
        "orphan" => "başlatan pencere kapanmış",
        _ => "bağlanan yok",
    };
}
