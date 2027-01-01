using System.Text.Json.Nodes;
using Multimetre.Desktop.Services;
using ScottPlot;
using ScottPlot.WPF;
using WColor = System.Windows.Media.Color;

namespace Multimetre.Desktop.Charts;

public sealed record SeriesDef(string Key, string Label, WColor Color, string Unit);

public sealed record Mark(double Ts, string Kind, string Text)
{
    public WColor Color => Kind switch
    {
        "shutdown" or "unexpected" => Theme.Critical,
        "appcrash" or "apphang" or "thermal_info" => Theme.Neutral,
        _ => Theme.Serious,
    };
}

/// <summary>ScottPlot styling for a Fluent look: transparent surfaces, recessive grid, Turkish time labels.</summary>
public static class ChartKit
{
    public const double PadLeft = 46, PadRight = 14;

    public static WpfPlot Create(double height)
    {
        var w = new WpfPlot { Height = height, Focusable = false };
        w.UserInputProcessor.Disable();
        w.Menu = null;
        // The chart must never swallow the mouse wheel: hand it to the page so the page scrolls over charts too.
        w.PreviewMouseWheel += (s, e) =>
        {
            e.Handled = true;
            if (System.Windows.Media.VisualTreeHelper.GetParent(w) is System.Windows.UIElement parent)
                parent.RaiseEvent(new System.Windows.Input.MouseWheelEventArgs(e.MouseDevice, e.Timestamp, e.Delta)
                {
                    RoutedEvent = System.Windows.UIElement.MouseWheelEvent,
                    Source = w,
                });
        };
        // ScottPlot draws into a device-pixel bitmap; tell it the monitor scale so text and lines keep their size
        void Scale()
        {
            var k = System.Windows.Media.VisualTreeHelper.GetDpi(w).DpiScaleX;
            if (Math.Abs(w.Plot.ScaleFactor - k) > 0.01)
            {
                w.Plot.ScaleFactor = k;
                w.Refresh();
            }
        }
        w.Loaded += (_, _) => Scale();
        w.SizeChanged += (_, _) => Scale(); // also catches a move to a monitor with another scale
        return w;
    }

    public static double OA(double ts) => Fmt.Local(ts).ToOADate();
    public static double Ts(double oa) => new DateTimeOffset(DateTime.FromOADate(oa)).ToUnixTimeMilliseconds() / 1000.0;

    /// <summary>Clear and style. showX: draw time labels under this plot.</summary>
    public static void Reset(Plot p, double t0, double t1, bool showX, double padBottom = 26)
    {
        p.Clear();
        // replaces the bottom axis, so it comes before the axis styling below
        var dtAxis = p.Axes.DateTimeTicksBottom();
        var dt = new ScottPlot.TickGenerators.DateTimeAutomatic();
        dtAxis.TickGenerator = dt;
        var text = Theme.SP(Theme.TextSecondary);
        var grid = Theme.SP(Theme.Grid);
        p.FigureBackground.Color = Colors.Transparent;
        p.DataBackground.Color = Colors.Transparent;
        p.Font.Set("Segoe UI");
        p.Grid.MajorLineColor = grid;
        p.Grid.MajorLineWidth = 1;
        p.Grid.MinorLineWidth = 0;
        var gx = Theme.Grid;
        p.Grid.XAxisStyle.MajorLineStyle.Color = Theme.SP(System.Windows.Media.Color.FromArgb((byte)(gx.A * 0.6), gx.R, gx.G, gx.B));

        foreach (var ax in new IAxis[] { p.Axes.Left, p.Axes.Bottom, p.Axes.Right, p.Axes.Top })
        {
            ax.FrameLineStyle.Width = 0;
            ax.MajorTickStyle.Length = 0;
            ax.MinorTickStyle.Length = 0;
            ax.TickLabelStyle.ForeColor = text;
            ax.TickLabelStyle.FontSize = 12f;
            ax.TickLabelStyle.FontName = "Segoe UI";
        }
        p.Axes.Bottom.FrameLineStyle.Width = 1;
        p.Axes.Bottom.FrameLineStyle.Color = Theme.SP(Theme.Axis);

        double spanH = (t1 - t0) / 3600.0;
        dt.LabelFormatter = d =>
            spanH > 48 ? d.ToString("d MMM", Fmt.Tr)
            : (d.Hour == 0 && d.Minute == 0 && spanH > 6) ? d.ToString("d MMM", Fmt.Tr)
            : d.ToString("HH:mm", Fmt.Tr);
        if (!showX)
        {
            p.Axes.Bottom.TickLabelStyle.IsVisible = false;
            padBottom = 6;
        }
        var yt = new ScottPlot.TickGenerators.NumericAutomatic
        {
            LabelFormatter = v => v.ToString("0.#", Fmt.Tr),
            TargetTickCount = 4,
        };
        p.Axes.Left.TickGenerator = yt;
        p.Layout.Fixed(new PixelPadding((float)PadLeft, (float)PadRight, (float)padBottom, 8));
        p.Axes.SetLimitsX(OA(t0), OA(t1));
    }

    /// <summary>Adds one series as several line pieces so missing data shows as a gap.</summary>
    public static int AddSeries(Plot p, IReadOnlyList<JsonNode> rows, SeriesDef s, double gapS, double width = 2)
    {
        var xs = new List<double>();
        var ys = new List<double>();
        double? lastT = null;
        int n = 0;
        void Flush()
        {
            if (xs.Count == 1) { xs.Add(xs[0] + 1e-6); ys.Add(ys[0]); }
            if (xs.Count >= 2)
            {
                var sc = p.Add.Scatter(xs.ToArray(), ys.ToArray(), Theme.SP(s.Color));
                sc.LineWidth = (float)width;
                sc.MarkerSize = 0;
                n++;
            }
            xs.Clear(); ys.Clear();
        }
        foreach (var r in rows)
        {
            var t = r.D("ts");
            var v = r.D(s.Key);
            if (t is null) continue;
            if (v is null || (lastT is not null && t - lastT > gapS)) Flush();
            if (v is not null) { xs.Add(OA(t.Value)); ys.Add(v.Value); }
            lastT = t;
        }
        Flush();
        return n;
    }

    public static void AddMarks(Plot p, IEnumerable<Mark> marks)
    {
        foreach (var m in marks)
        {
            var c = m.Color;
            var vl = p.Add.VerticalLine(OA(m.Ts));
            vl.LineWidth = 1.5f;
            vl.Color = Theme.SP(WColor.FromArgb(200, c.R, c.G, c.B));
            vl.LinePattern = LinePattern.Dashed;
            vl.ExcludeFromLegend = true;
        }
    }

    public static ScottPlot.Plottables.VerticalLine AddCrosshair(Plot p)
    {
        var vl = p.Add.VerticalLine(0);
        vl.LineWidth = 1;
        vl.Color = Theme.SP(WColor.FromArgb(140, Theme.TextSecondary.R, Theme.TextSecondary.G, Theme.TextSecondary.B));
        vl.IsVisible = false;
        vl.ExcludeFromLegend = true;
        return vl;
    }

    /// <summary>Width of the widest text, in the same units as the control's ActualWidth.</summary>
    public static double TextWidth(IEnumerable<string> texts, float fontSize)
    {
        var style = new LabelStyle { FontName = "Segoe UI", FontSize = fontSize };
        using var paint = Paint.NewDisposablePaint();
        return texts.Select(t => (double)style.Measure(t, paint).Width).DefaultIfEmpty(0).Max();
    }

    public static double NiceMax(double v)
    {
        if (v <= 0) return 1;
        var p = Math.Pow(10, Math.Floor(Math.Log10(v)));
        foreach (var m in new[] { 1, 1.2, 1.5, 2, 2.5, 3, 4, 5, 6, 8, 10 }) if (v <= m * p) return m * p;
        return 10 * p;
    }

    public static double MaxOf(IReadOnlyList<JsonNode> rows, params string[] keys)
    {
        double mx = double.MinValue;
        foreach (var r in rows) foreach (var k in keys) { var v = r.D(k); if (v is not null && v > mx) mx = v.Value; }
        return mx == double.MinValue ? 0 : mx;
    }

    public static string EmptyText(Plot p, string text, double t0, double t1, double ymid)
    {
        var tx = p.Add.Text(text, OA((t0 + t1) / 2), ymid);
        tx.LabelFontColor = Theme.SP(Theme.TextSecondary);
        tx.LabelFontSize = 14;
        tx.LabelAlignment = Alignment.MiddleCenter;
        tx.LabelFontName = "Segoe UI";
        return text;
    }
}
