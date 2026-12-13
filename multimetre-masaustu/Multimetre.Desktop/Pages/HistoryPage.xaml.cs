using System.Text.Json.Nodes;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Input;
using System.Windows.Media;
using Multimetre.Desktop.Charts;
using Multimetre.Desktop.Controls;
using Multimetre.Desktop.Services;
using ScottPlot.WPF;

namespace Multimetre.Desktop.Pages;

public partial class HistoryPage : MultimetrePage
{
    private sealed class Panel
    {
        public required string Title;
        public required SeriesDef[] Series;
        public required WpfPlot Plot;
        public required StackPanel LegendHost;
        public ScottPlot.Plottables.VerticalLine? Cross;
        public double YMin, YMaxMin;
        public double? YMax;
        public string? Note;
    }

    private readonly List<Panel> _panels = new();
    private string _range = "1h";
    private JsonNode? _data;
    private List<JsonNode> _rows = new();
    private List<Mark> _marks = new();
    private double _t0, _t1;

    public HistoryPage()
    {
        InitializeComponent();
        BuildPanels();
        Theme.Changed += BuildLegends;
    }

    private void BuildPanels()
    {
        var defs = new (string title, double h, double ymin, double ymaxMin, double? ymax, string? note, Func<SeriesDef[]> s)[]
        {
            ("Sıcaklıklar (°C)", 150, 20, 60, null, null, () => new[]
                { new SeriesDef("cpu_temp", "İşlemci", Theme.Cpu, "°C"), new SeriesDef("gpu_temp", "NVIDIA kartı", Theme.Gpu, "°C") }),
            ("Güç çekişi (W)", 150, 0, 40, null, "Toplam çekiş yalnızca pildeyken ölçülebiliyor (pilin boşalma hızı); prizdeyken bu çizgi boş kalır.", () => new[]
                { new SeriesDef("draw_w", "Pilden toplam çekiş", Theme.Sys, "W"), new SeriesDef("cpu_pkg_w", "İşlemci", Theme.Cpu, "W"),
                  new SeriesDef("gpu_w", "NVIDIA kartı", Theme.Gpu, "W") }),
            ("Yükler (%)", 130, 0, 100, 100, null, () => new[]
                { new SeriesDef("cpu_pct", "İşlemci", Theme.Cpu, "%"), new SeriesDef("nv_util", "NVIDIA kartı", Theme.Gpu, "%") }),
            ("Pil (%)", 130, 0, 100, 100, null, () => new[] { new SeriesDef("batt_pct", "Pil", Theme.Sys, "%") }),
        };
        int i = 0;
        foreach (var d in defs)
        {
            bool last = i == defs.Length - 1;
            var head = new Grid { Margin = new Thickness(ChartKit.PadLeft - 6, i == 0 ? 0 : 14, 0, 4) };
            head.Children.Add(Ui.Text(d.title, "CardTitle", 14));
            var lg = new StackPanel { Orientation = Orientation.Horizontal, HorizontalAlignment = HorizontalAlignment.Right, VerticalAlignment = VerticalAlignment.Center };
            head.Children.Add(lg);
            Charts.Children.Add(head);
            var plot = ChartKit.Create(d.h + (last ? 20 : 0));
            plot.MouseMove += OnMouseMove;
            plot.MouseLeave += (_, _) => HideTip();
            Charts.Children.Add(plot);
            if (d.note is not null) Charts.Children.Add(Ui.Caption(d.note, new Thickness(ChartKit.PadLeft - 6, 2, 0, 0)));
            var series = d.s;
            _panels.Add(new Panel { Title = d.title, Series = series(), Plot = plot, LegendHost = lg, YMin = d.ymin, YMaxMin = d.ymaxMin, YMax = d.ymax, Note = d.note });
            _seriesFactories.Add(series);
            i++;
        }
        BuildLegends();
    }

    private readonly List<Func<SeriesDef[]>> _seriesFactories = new();

    private void BuildLegends()
    {
        for (int i = 0; i < _panels.Count; i++)
        {
            var p = _panels[i];
            p.Series = _seriesFactories[i]();
            p.LegendHost.Children.Clear();
            if (p.Series.Length > 1) p.LegendHost.Children.Add(Ui.Legend(p.Series.Select(s => (s.Label, s.Color)).ToArray()));
        }
        MarksLegend.Children.Clear();
        foreach (var (label, kind) in new[] { ("Beklenmeyen kapanma", "shutdown"), ("Sürücü / donanım olayı", "nvidia"), ("Uygulama çökmesi", "appcrash") })
        {
            var c = new Mark(0, kind, "").Color;
            var r = new System.Windows.Shapes.Rectangle { Width = 2, Height = 14, Fill = Theme.Brush(c), VerticalAlignment = VerticalAlignment.Center };
            MarksLegend.Children.Add(r);
            MarksLegend.Children.Add(Ui.Text(label, "Caption", 12, margin: new Thickness(6, 0, 18, 0), wrap: false));
        }
    }

    protected override void OnThemeChanged() => Draw();

    private async void Range_Click(object sender, RoutedEventArgs e)
    {
        if (sender is RadioButton { Tag: string r } && r != _range)
        {
            _range = r;
            await RefreshAsync(force: true);
        }
    }

    protected override async Task LoadAsync()
    {
        _data = await Api.GetAsync("api/history?range=" + _range);
        Draw();
    }

    private void Draw()
    {
        var d = _data;
        if (d is null) return;
        _rows = d.A("rows").ToList();
        _marks = d.A("marks").Select(m => new Mark(m.D("ts") ?? 0, m.S("kind") ?? "", m.S("text") ?? "")).ToList();
        _t0 = d.D("t0") ?? 0;
        _t1 = d.D("t1") ?? 0;
        bool minutes = d.S("source") == "dakika";
        double step = _rows.Count > 1 ? ((_rows[^1].D("ts") ?? 0) - (_rows[0].D("ts") ?? 0)) / (_rows.Count - 1) : 60;
        double gap = Math.Max(minutes ? 180 : 3 * (d["interval"].D("batt") ?? 15) + 5, step * 3);

        for (int i = 0; i < _panels.Count; i++)
        {
            var p = _panels[i];
            var plt = p.Plot.Plot;
            ChartKit.Reset(plt, _t0, _t1, showX: i == _panels.Count - 1);
            ChartKit.AddMarks(plt, _marks.Where(m => m.Ts >= _t0 && m.Ts <= _t1));
            int pieces = 0;
            foreach (var s in p.Series) pieces += ChartKit.AddSeries(plt, _rows, s, gap);
            double ymax = p.YMax ?? Math.Max(p.YMaxMin, ChartKit.NiceMax(ChartKit.MaxOf(_rows, p.Series.Select(s => s.Key).ToArray()) * 1.05));
            plt.Axes.SetLimitsY(p.YMin, ymax);
            if (pieces == 0) ChartKit.EmptyText(plt, _rows.Count == 0 ? "Bu aralıkta kayıt yok" : "Bu aralıkta bu değer ölçülmedi", _t0, _t1, (p.YMin + ymax) / 2);
            p.Cross = ChartKit.AddCrosshair(plt);
            p.Plot.Refresh();
        }
        Info.Text = $"{_rows.Count} nokta · {(minutes ? "dakikalık özetlerden" : "ham ölçümlerden")} · {_marks.Count} olay · {Fmt.Full(_t0)} – {Fmt.HhMm(_t1)}";
        BuildTable();
    }

    private void BuildTable()
    {
        var last = _rows.TakeLast(60).Reverse();
        TableHost.Content = Ui.Table(
            new[] { "Auto", "*", "*", "*", "*", "*", "*", "*", "*" },
            new[] { "Zaman", "İşlemci °C", "Kart °C", "Çekiş W", "İşlemci W", "Kart W", "İşlemci %", "Kart %", "Pil %" },
            last.Select(r => new UIElement[]
            {
                Ui.Cell(Fmt.Local(r.D("ts") ?? 0).ToString("d MMM HH:mm:ss", Fmt.Tr), secondary: true),
                Ui.Cell(Fmt.F0(r.D("cpu_temp"))), Ui.Cell(Fmt.F0(r.D("gpu_temp"))), Ui.Cell(Fmt.F1(r.D("draw_w"))), Ui.Cell(Fmt.F1(r.D("cpu_pkg_w"))),
                Ui.Cell(Fmt.F1(r.D("gpu_w"))), Ui.Cell(Fmt.F0(r.D("cpu_pct"))), Ui.Cell(Fmt.F0(r.D("nv_util"))), Ui.Cell(Fmt.F0(r.D("batt_pct"))),
            }),
            new[] { false, true, true, true, true, true, true, true, true }, rowPad: 4, empty: "Bu aralıkta kayıt yok.");
    }

    // ------------------------------------------------------------------ hover
    private void OnMouseMove(object sender, MouseEventArgs e)
    {
        if (sender is not WpfPlot wp) return;
        HoverAt(wp, e.GetPosition(wp), e.GetPosition(ChartHost));
    }

    /// <summary>Screenshot mode: show the crosshair + tooltip at a fraction of the plot width.</summary>
    public void DemoHover(double fx)
    {
        var wp = _panels[1].Plot;
        var pos = new Point(ChartKit.PadLeft + fx * (wp.ActualWidth - ChartKit.PadLeft - ChartKit.PadRight), wp.ActualHeight / 2);
        HoverAt(wp, pos, wp.TranslatePoint(pos, ChartHost));
    }

    private void HoverAt(WpfPlot wp, Point pos, Point hostPos)
    {
        if (_rows.Count == 0) { HideTip(); return; }
        double plotW = wp.ActualWidth - ChartKit.PadLeft - ChartKit.PadRight;
        double fx = (pos.X - ChartKit.PadLeft) / plotW;
        if (fx < 0 || fx > 1) { HideTip(); return; }
        double tt = _t0 + fx * (_t1 - _t0);
        int lo = 0, hi = _rows.Count - 1;
        while (hi - lo > 1) { int mid = (lo + hi) / 2; if ((_rows[mid].D("ts") ?? 0) < tt) lo = mid; else hi = mid; }
        var r = Math.Abs((_rows[lo].D("ts") ?? 0) - tt) < Math.Abs((_rows[hi].D("ts") ?? 0) - tt) ? _rows[lo] : _rows[hi];
        double rts = r.D("ts") ?? 0;
        // too far from any sample (a gap): show the cursor time only
        double pxPerS = plotW / Math.Max(1, _t1 - _t0);
        bool near = Math.Abs(rts - tt) * pxPerS < 24;

        foreach (var p in _panels)
        {
            if (p.Cross is null) continue;
            p.Cross.X = ChartKit.OA(near ? rts : tt);
            p.Cross.IsVisible = true;
            p.Plot.Refresh();
        }

        TipBody.Children.Clear();
        TipBody.Children.Add(Ui.Text(Fmt.Local(near ? rts : tt).ToString(_t1 - _t0 > 86400 ? "d MMM ddd HH:mm" : "d MMM HH:mm:ss", Fmt.Tr),
                                     "Body", 13, FontWeights.SemiBold, margin: new Thickness(0, 0, 0, 6), wrap: false));
        if (near)
        {
            foreach (var p in _panels)
                foreach (var s in p.Series)
                    TipBody.Children.Add(TipRow(s.Color, s.Label + (p.Series.Length > 1 && s.Key != "draw_w" ? Suffix(p.Title) : ""), r.D(s.Key) is double v ? (s.Unit == "%" ? Fmt.Pct1(v) : Fmt.F1(v) + " " + s.Unit) : Fmt.Dash));
            if (r.D("on_ac") is double ac)
                TipBody.Children.Add(Ui.Caption(ac >= 0.5 ? "Prizde" : "Pilde", new Thickness(0, 4, 0, 0)));
            if (r.D("cpu_temp_max") is double cm)
                TipBody.Children.Add(Ui.Caption($"Dakika içi en yüksek: işlemci {Fmt.F0(cm)}°, kart {Fmt.F0(r.D("gpu_temp_max"))}°", new Thickness(0, 2, 0, 0)));
        }
        else
        {
            TipBody.Children.Add(Ui.Caption("Bu anda kayıt yok (bilgisayar kapalı, uykuda ya da kayıt duraklatılmış)."));
        }
        foreach (var m in _marks.Where(m => Math.Abs(m.Ts - tt) * pxPerS < 8))
        {
            var g = TipRow(m.Color, Fmt.HhMm(m.Ts) + "  " + m.Text, "");
            g.Margin = new Thickness(0, 6, 0, 0);
            TipBody.Children.Add(g);
        }

        Tip.Visibility = Visibility.Visible;
        Tip.Measure(new Size(double.PositiveInfinity, double.PositiveInfinity));
        double x = hostPos.X + 18;
        if (x + Tip.DesiredSize.Width > ChartHost.ActualWidth) x = hostPos.X - Tip.DesiredSize.Width - 18;
        double y = Math.Clamp(hostPos.Y - 30, 0, Math.Max(0, ChartHost.ActualHeight - Tip.DesiredSize.Height));
        Canvas.SetLeft(Tip, x);
        Canvas.SetTop(Tip, y);
    }

    private static string Suffix(string title) => title.StartsWith("Sıcak") ? " sıcaklığı" : title.StartsWith("Yük") ? " yükü" : title.StartsWith("Güç") ? " gücü" : "";

    private static Grid TipRow(Color c, string label, string value)
    {
        var g = new Grid { Margin = new Thickness(0, 2, 0, 2) };
        g.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });
        g.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
        g.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });
        var sw = new System.Windows.Shapes.Rectangle { Width = 10, Height = 3, RadiusX = 1.5, RadiusY = 1.5, Fill = Theme.Brush(c), VerticalAlignment = VerticalAlignment.Center, Margin = new Thickness(0, 0, 8, 0) };
        g.Children.Add(sw);
        var l = Ui.Text(label, "Body", 12.5, brushKey: "TextFillColorSecondaryBrush", wrap: false);
        Grid.SetColumn(l, 1); g.Children.Add(l);
        var v = Ui.Text(value, "Body", 12.5, FontWeights.SemiBold, margin: new Thickness(16, 0, 0, 0), wrap: false);
        Grid.SetColumn(v, 2); g.Children.Add(v);
        return g;
    }

    private void HideTip()
    {
        Tip.Visibility = Visibility.Collapsed;
        foreach (var p in _panels)
        {
            if (p.Cross is { IsVisible: true })
            {
                p.Cross.IsVisible = false;
                p.Plot.Refresh();
            }
        }
    }
}
