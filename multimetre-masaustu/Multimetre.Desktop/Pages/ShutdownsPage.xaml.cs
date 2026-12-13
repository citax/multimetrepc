using System.Text.Json.Nodes;
using System.Windows;
using System.Windows.Controls;
using Multimetre.Desktop.Charts;
using Multimetre.Desktop.Controls;
using Multimetre.Desktop.Services;
using Wpf.Ui.Controls;

namespace Multimetre.Desktop.Pages;

public partial class ShutdownsPage : MultimetrePage
{
    private JsonNode? _data;
    private readonly HashSet<double> _expanded = new();
    private bool _firstBuild = true;

    public ShutdownsPage() => InitializeComponent();

    protected override TimeSpan SlowRefresh => TimeSpan.FromMinutes(2);

    protected override async Task LoadAsync()
    {
        _data = await Api.GetAsync("api/shutdowns");
        Build();
    }

    protected override void OnThemeChanged() => Build();

    private void Build()
    {
        var d = _data;
        if (d is null) return;
        var since = d.D("monitor_since");
        Intro.Text = (since is not null ? $"Multimetre {Fmt.FullYear(since.Value)} tarihinden beri kayıt alıyor. " : "")
                     + "Windows'un \"beklenmeyen kapanma\" kayıtları (Kernel-Power 41) aşağıda. O sırada kayıt varsa, kapanmadan önceki son 5 dakika ve olası neden gösterilir.";

        // remember which cards were open across refreshes
        foreach (var ce in List.Children.OfType<CardExpander>())
            if (ce.Tag is double k) { if (ce.IsExpanded) _expanded.Add(k); else _expanded.Remove(k); }
        List.Children.Clear();

        var sds = d.A("shutdowns").ToList();
        if (sds.Count == 0)
        {
            List.Children.Add(new InfoBar { Title = "Kayıtlı beklenmeyen kapanma yok.", Severity = InfoBarSeverity.Success, IsOpen = true, IsClosable = false });
        }
        bool openedOne = false;
        foreach (var sd in sds)
        {
            double t = sd.D("crash_ts") ?? sd.D("boot_ts") ?? 0;
            bool ok = sd.S("status") == "ok";
            var verdict = sd.S("verdict") ?? "";
            var lv = !ok ? Level.None : verdict.Contains("ısınma") ? Level.Kritik : Level.Dikkat;
            var win = sd.A("window").ToList();
            bool hasWin = ok && win.Count > 0;

            var head = new Grid();
            head.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
            head.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });
            var hs = new StackPanel();
            hs.Children.Add(Ui.Text(Fmt.FullYear(t), "Body", 14, FontWeights.SemiBold, wrap: false));
            hs.Children.Add(Ui.Caption($"Yeniden açılış {Fmt.Full(sd.D("boot_ts") ?? t)} · {Fmt.Ago(t)}"));
            head.Children.Add(hs);
            var pill = Ui.Pill(lv, verdict);
            pill.Margin = new Thickness(12, 0, 8, 0);
            Grid.SetColumn(pill, 1);
            head.Children.Add(pill);

            var content = new StackPanel();
            foreach (var l in sd.A("lines"))
            {
                var g = new Grid { Margin = new Thickness(0, 2, 0, 4) };
                g.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(18) });
                g.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
                g.Children.Add(Ui.Text("•", "Body", 13, brushKey: "TextFillColorSecondaryBrush"));
                var tx = Ui.Text(l.GetValue<string>(), "Body", 13);
                Grid.SetColumn(tx, 1);
                g.Children.Add(tx);
                content.Children.Add(g);
            }
            if (hasWin) content.Children.Add(MiniCharts(sd, win));

            var exp = new CardExpander
            {
                Header = head,
                Content = content,
                Tag = t,
                Margin = new Thickness(0, 0, 0, 8),
                Icon = new SymbolIcon { Symbol = hasWin ? SymbolRegular.DataLine24 : SymbolRegular.Power24 },
            };
            // open: cards the user had open; on first view, the newest one that has data
            exp.IsExpanded = _expanded.Contains(t) || (_firstBuild && hasWin && !openedOne);
            if (exp.IsExpanded) openedOne = true;
            List.Children.Add(exp);
        }
        _firstBuild = false;

        // WER grouped by code
        var groups = d.A("wer").GroupBy(r => r.S("code") ?? "?")
            .Select(g => (desc: g.First().S("desc") ?? g.Key, n: g.Count(), last: g.Max(r => r.D("ts") ?? 0)))
            .OrderByDescending(g => g.last).ToList();
        Wer.Content = Ui.Table(new[] { "*", "Auto", "Auto" }, new[] { "Rapor", "Adet", "En yeni" },
            groups.Select(g => new UIElement[] { Ui.Cell(g.desc, wrap: true), Ui.Cell(Fmt.F0(g.n)), Ui.Cell(g.last > 0 ? Fmt.Full(g.last) : Fmt.Dash, secondary: true) }),
            new[] { false, true, false }, empty: "Rapor yok.");
        Drivers.Content = Ui.Table(new[] { "Auto", "*" }, new[] { "Zaman", "Olay" },
            d.A("driver_events").Take(40).Select(e => new UIElement[] { Ui.Cell(Fmt.Full(e.D("ts") ?? 0), secondary: true), Ui.Cell(e.S("summary"), wrap: true) }),
            null, empty: "Olay yok.");
    }

    private static FrameworkElement MiniCharts(JsonNode sd, List<JsonNode> w)
    {
        double crash = sd.D("crash_ts") ?? w[^1].D("ts") ?? 0;
        double t1 = crash + 10, t0 = Math.Min(w[0].D("ts") ?? t1 - 300, t1 - 300);
        var marks = new[] { new Mark(crash, "shutdown", "kapanma") };
        var g = new Grid { Margin = new Thickness(0, 12, 0, 0) };
        g.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
        g.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
        var defs = new[]
        {
            ("Sıcaklık (°C)", new[] { new SeriesDef("cpu_temp", "İşlemci", Theme.Cpu, "°C"), new SeriesDef("gpu_temp", "NVIDIA kartı", Theme.Gpu, "°C") }, 20.0, 60.0),
            ("Güç (W)", new[] { new SeriesDef("draw_w", "Pilden çekiş", Theme.Sys, "W"), new SeriesDef("cpu_pkg_w", "İşlemci", Theme.Cpu, "W"), new SeriesDef("gpu_w", "NVIDIA kartı", Theme.Gpu, "W") }, 0.0, 40.0),
        };
        for (int i = 0; i < defs.Length; i++)
        {
            var (title, series, ymin, ymaxMin) = defs[i];
            var used = series.Where(s => w.Any(r => r.D(s.Key) is not null)).ToArray();
            var sp = new StackPanel { Margin = new Thickness(i == 0 ? 0 : 12, 0, 0, 0) };
            var head = new Grid { Margin = new Thickness(ChartKit.PadLeft - 6, 0, 0, 2) };
            head.Children.Add(Ui.Text(title, "Caption", 12.5, FontWeights.SemiBold, "TextFillColorPrimaryBrush"));
            var lg = Ui.Legend(used.Select(s => (s.Label, s.Color)).ToArray());
            lg.HorizontalAlignment = HorizontalAlignment.Right;
            head.Children.Add(lg);
            sp.Children.Add(head);
            var plot = ChartKit.Create(150);
            var p = plot.Plot;
            ChartKit.Reset(p, t0, t1, showX: true);
            ChartKit.AddMarks(p, marks);
            foreach (var s in used) ChartKit.AddSeries(p, w, s, 60);
            p.Axes.SetLimitsY(ymin, Math.Max(ymaxMin, ChartKit.NiceMax(ChartKit.MaxOf(w, used.Select(s => s.Key).ToArray()) * 1.05)));
            plot.Refresh();
            sp.Children.Add(plot);
            Grid.SetColumn(sp, i);
            g.Children.Add(sp);
        }
        var outer = new StackPanel();
        outer.Children.Add(g);
        var last = w[^1];
        var apps = last.A("apps").Take(3).Select(a => a.S("n")).Where(n => n is not null).ToList();
        if (apps.Count > 0) outer.Children.Add(Ui.Caption("Son ölçümde en çok çalışanlar: " + string.Join(", ", apps), new Thickness(ChartKit.PadLeft - 6, 6, 0, 0)));
        outer.Children.Add(Ui.Caption("Kırmızı kesikli çizgi: kapanma anı.", new Thickness(ChartKit.PadLeft - 6, 2, 0, 0)));
        return outer;
    }
}
