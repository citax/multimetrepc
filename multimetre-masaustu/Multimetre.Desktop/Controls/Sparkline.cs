using System.Windows;
using System.Windows.Media;

namespace Multimetre.Desktop.Controls;

/// <summary>Tiny trend line with a soft area fill; gaps in the data break the line.</summary>
public sealed class Sparkline : FrameworkElement
{
    private IReadOnlyList<(double ts, double v)> _pts = Array.Empty<(double, double)>();
    private Color _color = Colors.SteelBlue;
    private double _span = 600, _minRange = 4, _gapS = 60;
    private double? _floor;

    public void Set(IReadOnlyList<(double ts, double v)> pts, Color color, double spanS = 600, double minRange = 4,
                    double? floor = null, double gapS = 60)
    {
        _pts = pts;
        _color = color;
        _span = spanS;
        _minRange = minRange;
        _floor = floor;
        _gapS = gapS;
        InvalidateVisual();
    }

    protected override void OnRender(DrawingContext dc)
    {
        double w = ActualWidth, h = ActualHeight;
        dc.DrawRectangle(Brushes.Transparent, null, new Rect(0, 0, w, h));
        if (_pts.Count < 2 || w < 4 || h < 4) return;
        double t1 = _pts[^1].ts, t0 = t1 - _span;
        double lo = double.MaxValue, hi = double.MinValue;
        foreach (var p in _pts)
        {
            if (p.ts < t0) continue;
            lo = Math.Min(lo, p.v);
            hi = Math.Max(hi, p.v);
        }
        if (lo == double.MaxValue) return;
        if (_floor is not null) lo = Math.Min(lo, _floor.Value);
        if (hi - lo < _minRange) { var mid = (hi + lo) / 2; lo = mid - _minRange / 2; hi = mid + _minRange / 2; if (_floor is not null && lo < _floor) { hi += _floor.Value - lo; lo = _floor.Value; } }
        const double pad = 3;
        double X(double t) => (t - t0) / (t1 - t0) * (w - 2 * pad) + pad;
        double Y(double v) => h - pad - (v - lo) / (hi - lo) * (h - 2 * pad);

        var line = new StreamGeometry();
        var area = new StreamGeometry();
        using (var lc = line.Open())
        using (var ac = area.Open())
        {
            bool pen = false;
            double lastT = 0, segStartX = 0, lastX = 0;
            void CloseArea()
            {
                ac.LineTo(new Point(lastX, h), false, false);
                ac.LineTo(new Point(segStartX, h), false, false);
            }
            foreach (var p in _pts)
            {
                if (p.ts < t0) continue;
                var pt = new Point(X(p.ts), Y(p.v));
                if (pen && p.ts - lastT > _gapS) { CloseArea(); pen = false; }
                if (!pen)
                {
                    lc.BeginFigure(pt, false, false);
                    ac.BeginFigure(new Point(pt.X, h), true, true);
                    ac.LineTo(pt, false, false);
                    segStartX = pt.X;
                    pen = true;
                }
                else
                {
                    lc.LineTo(pt, true, true);
                    ac.LineTo(pt, false, false);
                }
                lastT = p.ts;
                lastX = pt.X;
            }
            if (pen) CloseArea();
        }
        line.Freeze();
        area.Freeze();
        var fill = new LinearGradientBrush(Color.FromArgb(70, _color.R, _color.G, _color.B), Color.FromArgb(0, _color.R, _color.G, _color.B), 90);
        fill.Freeze();
        dc.DrawGeometry(fill, null, area);
        var stroke = new Pen(new SolidColorBrush(_color), 2) { LineJoin = PenLineJoin.Round, StartLineCap = PenLineCap.Round, EndLineCap = PenLineCap.Round };
        stroke.Freeze();
        dc.DrawGeometry(null, stroke, line);
        var last = _pts[^1];
        dc.DrawEllipse(new SolidColorBrush(_color), null, new Point(X(last.ts), Y(last.v)), 3, 3);
    }
}
