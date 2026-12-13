using System.Windows;
using System.Windows.Media;

namespace Multimetre.Desktop.Controls;

/// <summary>Horizontal stacked bar: rounded segments with a 2px gap between them.</summary>
public sealed class StackedBar : FrameworkElement
{
    private IReadOnlyList<(double value, Color color)> _segs = Array.Empty<(double, Color)>();
    private double _total = 1;

    public void Set(IReadOnlyList<(double value, Color color)> segs, double total)
    {
        _segs = segs;
        _total = total;
        InvalidateVisual();
    }

    protected override void OnRender(DrawingContext dc)
    {
        double w = ActualWidth, h = ActualHeight;
        const double gap = 2, r = 3;
        var track = TryFindResource("ControlStrongStrokeColorDefault") is Color c ? Color.FromArgb(30, c.R, c.G, c.B) : Color.FromArgb(30, 128, 128, 128);
        dc.DrawRoundedRectangle(new SolidColorBrush(track), null, new Rect(0, 0, w, h), r, r);
        double x = 0;
        int n = _segs.Count;
        double usable = w - gap * Math.Max(0, n - 1);
        foreach (var (v, col) in _segs)
        {
            double sw = Math.Max(4, usable * v / _total);
            if (x + sw > w) sw = Math.Max(0, w - x);
            dc.DrawRoundedRectangle(new SolidColorBrush(col), null, new Rect(x, 0, sw, h), r, r);
            x += sw + gap;
        }
    }
}
