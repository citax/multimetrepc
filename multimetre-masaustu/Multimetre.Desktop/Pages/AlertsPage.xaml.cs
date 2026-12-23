using System.Text.Json.Nodes;
using System.Windows;
using System.Windows.Controls;
using Multimetre.Desktop.Controls;
using Multimetre.Desktop.Services;
using Wpf.Ui.Controls;

namespace Multimetre.Desktop.Pages;

public partial class AlertsPage : MultimetrePage
{
    private const int MaxRows = 150;
    private JsonNode? _status, _events;
    private string _filter = "";

    private static readonly Dictionary<string, string> Group = new()
    {
        ["shutdown"] = "kapanma", ["unexpected"] = "kapanma", ["display"] = "surucu", ["nvidia"] = "surucu", ["amd"] = "surucu",
        ["whea"] = "surucu", ["thermal"] = "surucu", ["thermal_info"] = "surucu", ["appcrash"] = "uygulama", ["apphang"] = "uygulama",
    };

    public AlertsPage() => InitializeComponent();

    protected override async Task LoadAsync()
    {
        var st = Api.GetAsync("api/status");
        var ev = Api.GetAsync("api/events?days=30");
        _status = await st;
        _events = await ev;
        Build();
    }

    protected override void OnThemeChanged() => Build();

    private void Filter_Click(object sender, RoutedEventArgs e)
    {
        if (sender is RadioButton { Tag: string t }) { _filter = t; BuildEvents(); }
    }

    private static Level EventLevel(string? kind) => kind switch
    {
        "shutdown" or "unexpected" => Level.Kritik,
        "appcrash" or "apphang" or "thermal_info" => Level.None,
        _ => Level.Dikkat,
    };

    private void Build()
    {
        var st = _status;
        if (st is null) return;
        Recent.Children.Clear();
        var alerts = st.A("alerts").Reverse().ToList();
        if (alerts.Count == 0)
            Recent.Children.Add(Ui.Caption("Multimetre bu oturumda henüz uyarı göndermedi. Uyarılar Windows bildirimi olarak da gelir."));
        foreach (var a in alerts)
        {
            var g = new Grid { Margin = new Thickness(0, 4, 0, 8) };
            g.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });
            g.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
            var ic = Ui.Icon(SymbolRegular.Warning16, 16, "SystemFillColorCautionBrush", filled: true);
            ic.VerticalAlignment = VerticalAlignment.Top;
            ic.Margin = new Thickness(0, 2, 10, 0);
            g.Children.Add(ic);
            var sp = new StackPanel();
            sp.Children.Add(Ui.Text(a.S("title"), "Body", 13.5, FontWeights.SemiBold));
            sp.Children.Add(Ui.Text(a.S("msg"), "Body", 13));
            sp.Children.Add(Ui.Caption(Fmt.Full(a.D("ts") ?? 0)));
            Grid.SetColumn(sp, 1);
            g.Children.Add(sp);
            Recent.Children.Add(g);
        }

        var c = st["config"];
        Limits.Content = Ui.KeyValues(new (string, string?)[]
        {
            ("İşlemci sıcaklığı", $"≥ {Fmt.F0(c.D("cpu_temp_c"))} °C, {Fmt.F0(c.D("cpu_temp_hold_s"))} sn boyunca"),
            ("Ekran kartı sıcaklığı", $"≥ {Fmt.F0(c.D("gpu_temp_c"))} °C, {Fmt.F0(c.D("gpu_temp_hold_s"))} sn boyunca"),
            ("Isıdan yavaşlama", $"{Fmt.F0(c.D("throttle_hold_s"))} sn sürerse"),
            ("Pilde yüksek çekiş", $"> {Fmt.F0(c.D("batt_draw_w"))} W, {Fmt.F0((c.D("batt_draw_hold_s") ?? 0) / 60)} dk boyunca"),
            ("Pil azaldı", $"≤ {Fmt.Pct(c.D("batt_low_pct"))}"),
            ("Unutulmuş sunucu", $"≥ {Fmt.F1(c.D("leftover_cores"))} çekirdek, {Fmt.F0(c.D("leftover_hot_min"))} dk boyunca"),
            ("Beklenmeyen kapanma", "açılışta, kısa adli özetle"),
            ("Tekrar", $"aynı uyarı en erken {Fmt.F0(c.D("alert_cooldown_min"))} dk sonra; saatte en çok {Fmt.F0(c.D("alert_max_per_hour"))}"),
            ("Bildirimler", c.B("toasts") == true ? "açık" : "kapalı"),
        }, 170);
        var db = st.S("db") ?? "";
        ConfigPath.Text = $"Eşikler {System.IO.Path.Combine(System.IO.Path.GetDirectoryName(db) ?? "", "config.json")} dosyasından değiştirilebilir; sonra Multimetre'yi yeniden başlatın.";
        BuildEvents();
    }

    private void BuildEvents()
    {
        if (_events is null) return;
        var all = _events.A("events").ToList();
        var evs = all.Where(e => _filter == "" || (Group.TryGetValue(e.S("kind") ?? "", out var g) && g == _filter)).ToList();
        Count.Text = evs.Count > MaxRows ? $"{evs.Count} olay · en yeni {MaxRows} tanesi gösteriliyor" : $"{evs.Count} olay";
        Events.Content = Ui.Table(new[] { "Auto", "*", "Auto" }, new[] { "Zaman", "Olay", "Kaynak" },
            evs.Take(MaxRows).Select(e =>
            {
                var lv = EventLevel(e.S("kind"));
                var (fg, _, _, icon) = Ui.LevelLook(lv);
                var sp = new StackPanel { Orientation = Orientation.Horizontal };
                var ic = Ui.Icon(icon, 14, fg, filled: true);
                ic.Margin = new Thickness(0, 0, 8, 0);
                sp.Children.Add(ic);
                sp.Children.Add(Ui.Cell(e.S("summary"), wrap: true));
                return new UIElement[]
                {
                    Ui.Cell(Fmt.Full(e.D("ts") ?? 0), secondary: true), sp,
                    Ui.Cell($"{e.S("provider")} {e.S("event_id")}", secondary: true),
                };
            }), new[] { false, false, false }, rowPad: 6, empty: "Bu türde olay yok.");
    }
}
