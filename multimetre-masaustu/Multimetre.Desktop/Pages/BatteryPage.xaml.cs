using System.Text.Json.Nodes;
using System.Windows;
using System.Windows.Controls;
using Multimetre.Desktop.Charts;
using Multimetre.Desktop.Controls;
using Multimetre.Desktop.Services;
using ScottPlot;

namespace Multimetre.Desktop.Pages;

public partial class BatteryPage : MultimetrePage
{
    private JsonNode? _data;
    private string _apps = "apps7";
    private readonly ScottPlot.WPF.WpfPlot _plot = ChartKit.Create(230);

    public BatteryPage()
    {
        InitializeComponent();
        RuntimeHost.Content = _plot;
        // the labels are chosen to fit the width, so a new width needs a new drawing
        _plot.SizeChanged += (_, e) => { if (e.WidthChanged && _data is not null) DrawRuntime(_data.A("daily").ToList()); };
        SizeChanged += (_, _) => { bool n = ActualWidth < 960; Tiles.Rows = n ? 0 : 1; Tiles.Columns = n ? 3 : 5; };
    }

    protected override async Task LoadAsync()
    {
        _data = await Api.GetAsync("api/battery");
        Build();
    }

    protected override void OnThemeChanged() => Build();

    private void Span_Click(object sender, RoutedEventArgs e)
    {
        if (sender is RadioButton { Tag: string t }) { _apps = t; BuildApps(); }
    }

    private static string Wh(double? mwh) => mwh is null or 0 ? Fmt.Dash : Fmt.F1(mwh / 1000);

    private void Build()
    {
        var d = _data;
        if (d is null) return;
        var st = d["static"];
        var now = d["now"];
        var design = st.D("design_mwh");
        var full = d.D("full_mwh");
        bool same = design is not null && full is not null && Math.Abs(design.Value - full.Value) < 1;

        TDesign.SetValue(Wh(design), "Wh");
        TDesign.SetCaption(st.S("chemistry") is string ch ? $"Kimya: {(ch == "LiON" ? "lityum-iyon" : ch)}" : "");
        TDesign.ShowSpark(false);

        TFull.SetValue(Wh(full), "Wh");
        TFull.SetCaption(same ? "Tasarım değeriyle aynı bildiriliyor; yıpranma görünmeyebilir." : "Pilin şu an tutabildiği en fazla enerji.");
        TFull.ShowSpark(false);

        var h = d.D("health_pct");
        THealth.SetValue(h is null ? Fmt.Dash : Fmt.Pct(h));
        THealth.SetCaption("tam şarj ÷ tasarım kapasitesi");
        THealth.SetLevel(h is null ? Level.None : h < 60 ? Level.Kritik : h < 80 ? Level.Dikkat : Level.Normal);
        THealth.ShowSpark(false);

        var cyc = st.D("cycle_count");
        TCycles.SetValue(cyc is > 0 ? Fmt.F0(cyc) : "okunamıyor");
        TCycles.SetCaption(cyc is > 0 ? "tam şarj-deşarj döngüsü" : "Pil denetleyicisi döngü sayısını bildirmiyor.");
        TCycles.ShowSpark(false);

        bool onBatt = now.D("on_ac") == 0;
        TNow.SetValue(Fmt.Pct(now.D("batt_pct")));
        TNow.SetCaption((onBatt ? $"pilde · {Fmt.F0(now.D("draw_w"))} W" : (now.D("charge_w") ?? 0) > 0 ? $"şarj · {Fmt.F0(now.D("charge_w"))} W" : "prizde")
                        + (now.D("voltage_mv") is double mv ? $" · {Fmt.F1(mv / 1000)} V" : ""));
        var L = LiveState.I.Limits;
        TNow.SetLevel(onBatt && now.D("batt_pct") <= L.BattLow ? Level.Kritik : Level.None);
        TNow.ShowSpark(false);

        var daily = d.A("daily").ToList();
        Daily.Content = Ui.Table(new[] { "*", "Auto", "Auto", "Auto", "Auto" }, new[] { "Gün", "Pilde", "Ort. çekiş", "Saatte", "Tam pille" },
            daily.Select(r => new UIElement[]
            {
                Ui.Cell(DayText(r.S("day"))), Ui.Cell(Fmt.Dur(r.D("hours_on_batt"))), Ui.Cell(Fmt.F1(r.D("avg_w")) + " W"),
                Ui.Cell(Fmt.Pct1(r.D("pct_per_h")), secondary: true), Ui.Cell(Fmt.Dur(r.D("runtime_h")), weight: FontWeights.SemiBold),
            }), new[] { false, true, true, true, true }, empty: "Henüz pilde geçen dakika kaydı yok.");

        DrawRuntime(daily);
        BuildApps();
    }

    private static string DayText(string? day)
        => DateTime.TryParse(day, out var dt) ? dt.ToString("d MMMM ddd", Fmt.Tr) : day ?? "";

    private void DrawRuntime(List<JsonNode> daily)
    {
        if (_plot.ActualWidth <= 0) return; // not laid out yet: SizeChanged draws it
        var p = _plot.Plot;
        var nowT = DateTimeOffset.Now.ToUnixTimeSeconds();
        var endOfToday = new DateTimeOffset(DateTime.Today.AddDays(1)).ToUnixTimeSeconds();
        double t1 = endOfToday + 6 * 3600, t0 = endOfToday - 7 * 86400 - 6 * 3600;
        var pts = daily.Select(r => (day: DateTime.TryParse(r.S("day"), out var dt) ? dt.AddHours(12) : (DateTime?)null, v: r.D("runtime_h")))
                       .Where(x => x.day is not null && x.v is not null).ToList();
        if (pts.Count > 0) t0 = Math.Min(t0, new DateTimeOffset(pts.Min(x => x.day!.Value)).ToUnixTimeSeconds() - 18 * 3600);
        ChartKit.Reset(p, t0, t1, showX: true);
        double dayPx = (_plot.ActualWidth - ChartKit.PadLeft - ChartKit.PadRight) / ((t1 - t0) / 86400);

        // dates sit under the middle of their bar; counted back from today, skipping days when they would touch
        static string DateText(DateTime dt) => dt.ToString("d MMM", Fmt.Tr);
        var noons = new List<DateTime>();
        for (var dt = DateTime.Today.AddHours(12); ChartKit.OA(t0) <= dt.ToOADate(); dt = dt.AddDays(-1)) noons.Add(dt);
        int step = Math.Max(1, (int)Math.Ceiling((ChartKit.TextWidth(noons.Select(DateText), 12f) + 10) / dayPx));
        var firstTick = noons[(noons.Count - 1) / step * step];
        p.Axes.Bottom.TickGenerator = new ScottPlot.TickGenerators.DateTimeFixedInterval(
            new ScottPlot.TickGenerators.TimeUnits.Day(), step, getIntervalStartFunc: _ => firstTick) { LabelFormatter = DateText };

        // value labels: "2 sa 8 dk" if it fits in a day's width, else "2:08", else "2:08" turned upright
        bool Fits(Func<double, string> f, float size) => ChartKit.TextWidth(pts.Select(x => f(x.v!.Value)), size) + 3 <= dayPx;
        bool full = Fits(v => Fmt.Dur(v), 12f), upright = !full && !Fits(Fmt.DurShort, 11f);
        p.HideGrid(); // every bar carries its value; the lines would run through the numbers
        RuntimeCaption.Text = "O günkü ortalama çekişle, dolu bir pilin kaç saat yeteceği" + (full ? "." : " (saat:dakika).");
        double ymax = Math.Max(3, ChartKit.NiceMax((pts.Count > 0 ? pts.Max(x => x.v!.Value) : 0) * 1.2));
        var bars = pts.Select(x => new ScottPlot.Bar
        {
            Position = x.day!.Value.ToOADate(),
            Value = x.v!.Value,
            Size = 0.55,
            FillColor = Theme.SP(Theme.Sys),
            LineWidth = 0,
        }).ToArray();
        if (bars.Length > 0) p.Add.Bars(bars);
        foreach (var (day, v) in pts)
        {
            var tx = p.Add.Text(full ? Fmt.Dur(v) : Fmt.DurShort(v!.Value), day!.Value.ToOADate(), v!.Value);
            tx.LabelFontColor = Theme.SP(Theme.TextPrimary);
            tx.LabelFontSize = full ? 12f : 11f;
            tx.LabelFontName = "Segoe UI";
            tx.LabelAlignment = upright ? Alignment.MiddleLeft : Alignment.LowerCenter;
            tx.LabelRotation = upright ? -90 : 0;
            tx.OffsetY = -4;
        }
        if (pts.Count == 0) ChartKit.EmptyText(p, "Henüz pil verisi yok", t0, t1, ymax / 2);
        p.Axes.SetLimitsY(0, ymax);
        p.Axes.Left.TickGenerator = new ScottPlot.TickGenerators.NumericAutomatic { LabelFormatter = v => v.ToString("0.#", Fmt.Tr) + " sa", TargetTickCount = 4 };
        _plot.Refresh();
    }

    private void BuildApps()
    {
        var d = _data;
        if (d is null) return;
        var apps = d.A(_apps).ToList();
        double mx = Math.Max(1, apps.Select(a => a.D("share") ?? 0).DefaultIfEmpty(0).Max());
        Apps.Content = Ui.Table(new[] { "*", "Auto", "160", "Auto", "Auto", "Auto" },
            new[] { "Uygulama", "Pay", "", "İşlemci süresi", "NVIDIA kartı", "AMD kartı" },
            apps.Select(a => new UIElement[]
            {
                Ui.Cell(a.S("n")), Ui.Cell(Fmt.Pct1(a.D("share")), weight: FontWeights.SemiBold), Ui.BarCell((a.D("share") ?? 0) / mx, Theme.Sys, 150),
                Ui.Cell(Fmt.F1(a.D("cpu_min")) + " dk", secondary: true), Ui.Cell(Fmt.F1(a.D("gpu_nv_min")) + " dk", secondary: true),
                Ui.Cell(Fmt.F1(a.D("gpu_amd_min")) + " dk", secondary: true),
            }), new[] { false, true, false, true, true, true }, rowPad: 6, empty: "Henüz pilde geçen dakika kaydı yok.");
        var mins = d.D("batt_minutes_7d");
        AppsTitle.Text = "Pilde en çok harcayan uygulamalar" + (_apps == "apps7" && mins is not null ? $" · son 7 günde {Fmt.Dur(mins / 60)} pilde" : "");
    }
}
