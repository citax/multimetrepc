using System.Windows;
using System.Windows.Media;

namespace Multimetre.Desktop.Controls;

/// <summary>Thin horizontal bar: a quiet track with a rounded fill (fraction 0..1).</summary>
public sealed class Bar : FrameworkElement
{
    public double Fraction { get; set; }
    public Color Fill { get; set; } = Colors.SteelBlue;

    public Bar()
    {
        Height = 6;
        VerticalAlignment = VerticalAlignment.Center;
    }

    protected override void OnRender(DrawingContext dc)
    {
        double w = ActualWidth, h = ActualHeight, r = h / 2;
        var track = TryFindResource("ControlStrongStrokeColorDefault") is Color c
            ? Color.FromArgb(40, c.R, c.G, c.B) : Color.FromArgb(30, 128, 128, 128);
        dc.DrawRoundedRectangle(new SolidColorBrush(track), null, new Rect(0, 0, w, h), r, r);
        var fw = Math.Max(h, Math.Clamp(Fraction, 0, 1) * w);
        if (Fraction > 0) dc.DrawRoundedRectangle(new SolidColorBrush(Fill), null, new Rect(0, 0, fw, h), r, r);
    }
}
