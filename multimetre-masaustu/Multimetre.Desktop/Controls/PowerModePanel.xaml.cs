using System.Text.Json.Nodes;
using System.Windows;
using System.Windows.Controls;
using Multimetre.Desktop.Services;

namespace Multimetre.Desktop.Controls;

/// <summary>
/// Battery mode switch in the navigation pane, so it is at hand on every page.
/// Stays hidden when the optional pil\pilmodu.py is not there.
/// </summary>
public partial class PowerModePanel : UserControl
{
    private static readonly TimeSpan RefreshEvery = TimeSpan.FromSeconds(30);
    private DateTime _readAt = DateTime.MinValue;
    private bool _busy;

    public PowerModePanel()
    {
        InitializeComponent();
        // live polls stop while the window is hidden, and so does this
        LiveState.I.NowUpdated += () => { if (DateTime.Now - _readAt > RefreshEvery) _ = RefreshAsync(); };
        LiveState.I.OfflineChanged += () => IsEnabled = !LiveState.I.Offline;
    }

    public async Task RefreshAsync(bool applied = false)
    {
        if (_busy) return;
        _readAt = DateTime.Now;
        JsonNode? p;
        try { p = await Api.GetAsync("api/pil"); }
        catch { return; } // the window's offline bar explains it
        if (_busy) return; // a mode was clicked meanwhile: that answer is newer
        Visibility = p.B("var") == true ? Visibility.Visible : Visibility.Collapsed;
        if (p.B("ok") != true)
        {
            Show("Pil modu okunamadı.", error: true, detail: p.S("hata"));
            return;
        }
        var u = p["durum"];
        var mode = u.S("mod");
        foreach (var b in Buttons) b.IsChecked = (string)b.Tag == mode;

        var facts = new List<string>();
        if (u.B("enerji_tasarrufu") is bool saver) facts.Add("Enerji tasarrufu " + (saver ? "açık" : "kapalı"));
        if (u.D("hz") is double hz and > 0) facts.Add($"ekran\u00A0{Fmt.F0(hz)}\u00A0Hz");
        var text = string.Join(", ", facts) + (facts.Count > 0 ? "." : "");
        var notes = string.Join("\n", u.A("uyarilar").Select(n => n.GetValue<string>()));
        if (notes != "") text += "\n" + notes;
        Show((applied ? "Uygulandı. " : "") + text);
    }

    private RadioButton[] Buttons => new[] { Saver, Full, Auto };

    private async void Mode_Click(object sender, RoutedEventArgs e)
    {
        if (sender is not RadioButton { Tag: string mode } || _busy) return;
        _busy = true;
        foreach (var b in Buttons) b.IsEnabled = false;
        Show("Uygulanıyor…");
        string? error = null, detail = null;
        try
        {
            var r = await Api.PostAsync("api/pil/mod", new { mod = mode }, TimeSpan.FromSeconds(75));
            if (r.B("ok") != true)
            {
                error = "Olmadı, mod değişmedi.";
                detail = r.S("hata") ?? r.S("cikti");
            }
        }
        catch (Exception ex)
        {
            error = ex is TaskCanceledException ? "Olmadı: yanıt gelmedi." : "Olmadı: arka plan izleyicisine ulaşılamadı.";
            detail = ex.Message;
        }
        foreach (var b in Buttons) b.IsEnabled = true;
        _busy = false;
        await RefreshAsync(applied: error is null); // also puts the selection back after a failure
        if (error is not null) Show(error, error: true, detail: detail);
    }

    /// <summary>detail: the technical text, only as a tooltip.</summary>
    private void Show(string text, bool error = false, string? detail = null)
    {
        Status.Text = text;
        Status.ToolTip = string.IsNullOrWhiteSpace(detail) ? null : detail;
        Status.SetResourceReference(TextBlock.ForegroundProperty, error ? "SystemFillColorCriticalBrush" : "TextFillColorSecondaryBrush");
    }
}
