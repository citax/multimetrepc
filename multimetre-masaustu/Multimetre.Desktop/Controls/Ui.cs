using System.Windows;
using System.Windows.Controls;
using System.Windows.Media;
using System.Windows.Shapes;
using Multimetre.Desktop.Services;
using Wpf.Ui.Controls;
using TextBlock = System.Windows.Controls.TextBlock;

namespace Multimetre.Desktop.Controls;

/// <summary>Small factory for elements built in code (lists, tables, key/value grids).</summary>
public static class Ui
{
    public static TextBlock Text(string? text, string style = "Body", double? size = null, FontWeight? weight = null,
                                 string? brushKey = null, Thickness? margin = null, bool wrap = true)
    {
        var t = new TextBlock { Text = text ?? "" };
        t.SetResourceReference(FrameworkElement.StyleProperty, style);
        if (size is not null) t.FontSize = size.Value;
        if (weight is not null) t.FontWeight = weight.Value;
        if (brushKey is not null) t.SetResourceReference(TextBlock.ForegroundProperty, brushKey);
        if (margin is not null) t.Margin = margin.Value;
        t.TextWrapping = wrap ? TextWrapping.Wrap : TextWrapping.NoWrap;
        if (!wrap) t.TextTrimming = TextTrimming.CharacterEllipsis;
        return t;
    }

    public static TextBlock Caption(string? text, Thickness? margin = null) => Text(text, "Caption", margin: margin);

    public static Border Card(UIElement child, Thickness? margin = null)
    {
        var b = new Border { Child = child };
        b.SetResourceReference(FrameworkElement.StyleProperty, "CardBorder");
        if (margin is not null) b.Margin = margin.Value;
        return b;
    }

    public static SymbolIcon Icon(SymbolRegular s, double size = 16, string brushKey = "TextFillColorSecondaryBrush", bool filled = false)
    {
        var i = new SymbolIcon { Symbol = s, FontSize = size, Filled = filled, VerticalAlignment = VerticalAlignment.Center };
        i.SetResourceReference(Control.ForegroundProperty, brushKey);
        return i;
    }

    public static (string fg, string bg, string text, SymbolRegular icon) LevelLook(Level l) => l switch
    {
        Level.Kritik => ("SystemFillColorCriticalBrush", "SystemFillColorCriticalBackgroundBrush", "Kritik", SymbolRegular.ErrorCircle16),
        Level.Dikkat => ("SystemFillColorCautionBrush", "SystemFillColorCautionBackgroundBrush", "Dikkat", SymbolRegular.Warning16),
        Level.Normal => ("SystemFillColorSuccessBrush", "SystemFillColorSuccessBackgroundBrush", "Normal", SymbolRegular.CheckmarkCircle16),
        _ => ("TextFillColorSecondaryBrush", "ControlAltFillColorSecondaryBrush", "", SymbolRegular.Info16),
    };

    /// <summary>Status chip: icon + word, so the level is never carried by color alone.</summary>
    public static FrameworkElement Pill(Level l, string? textOverride = null)
    {
        var (fg, bg, text, icon) = LevelLook(l);
        var sp = new StackPanel { Orientation = Orientation.Horizontal };
        sp.Children.Add(Icon(icon, 13, fg, filled: true));
        var t = Text(textOverride ?? text, "Caption", 11.5, FontWeights.SemiBold, "TextFillColorPrimaryBrush", new Thickness(4, 0, 0, 1), wrap: false);
        t.VerticalAlignment = VerticalAlignment.Center;
        sp.Children.Add(t);
        var b = new Border { CornerRadius = new CornerRadius(10), Padding = new Thickness(7, 2, 8, 2), Child = sp, VerticalAlignment = VerticalAlignment.Center };
        if (l is Level.Normal && textOverride is null) b.Padding = new Thickness(0, 2, 0, 2);
        else b.SetResourceReference(Border.BackgroundProperty, bg);
        return b;
    }

    /// <summary>Two-column key/value grid (key in secondary text).</summary>
    public static Grid KeyValues(IEnumerable<(string k, string? v)> rows, double keyWidth = 150, double rowGap = 7)
    {
        var g = new Grid();
        g.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(keyWidth) });
        g.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
        int r = 0;
        foreach (var (k, v) in rows)
        {
            if (v is null) continue;
            g.RowDefinitions.Add(new RowDefinition { Height = GridLength.Auto });
            var kt = Text(k, "Body", 13, brushKey: "TextFillColorSecondaryBrush", margin: new Thickness(0, 0, 12, rowGap));
            var vt = Text(v, "Body", 13, margin: new Thickness(0, 0, 0, rowGap));
            Grid.SetRow(kt, r); Grid.SetRow(vt, r); Grid.SetColumn(vt, 1);
            g.Children.Add(kt); g.Children.Add(vt);
            r++;
        }
        return g;
    }

    public static Rectangle Divider(Thickness? margin = null)
    {
        var r = new Rectangle { Height = 1, Margin = margin ?? new Thickness(0, 8, 0, 8) };
        r.SetResourceReference(Shape.FillProperty, "DividerStrokeColorDefaultBrush");
        return r;
    }

    /// <summary>Simple table: header row + rows; columns given as widths ("*", "2*", "Auto", "80").</summary>
    public static Grid Table(string[] widths, string[] headers, IEnumerable<UIElement[]> rows, bool[]? rightAlign = null,
                             double rowPad = 7, string? empty = null)
    {
        var g = new Grid();
        foreach (var w in widths) g.ColumnDefinitions.Add(new ColumnDefinition { Width = ParseWidth(w) });
        int r = 0;
        g.RowDefinitions.Add(new RowDefinition { Height = GridLength.Auto });
        for (int c = 0; c < headers.Length; c++)
        {
            var h = Text(headers[c], "Caption", 12, FontWeights.SemiBold, margin: new Thickness(c == 0 ? 0 : 10, 0, 0, 6), wrap: false);
            if (rightAlign?[c] == true) h.TextAlignment = TextAlignment.Right;
            Grid.SetColumn(h, c);
            g.Children.Add(h);
        }
        r++;
        int n = 0;
        foreach (var row in rows)
        {
            g.RowDefinitions.Add(new RowDefinition { Height = GridLength.Auto });
            var line = Divider(new Thickness(0));
            line.VerticalAlignment = VerticalAlignment.Top;
            Grid.SetRow(line, r); Grid.SetColumnSpan(line, widths.Length);
            g.Children.Add(line);
            for (int c = 0; c < row.Length; c++)
            {
                var e = row[c];
                if (e is FrameworkElement fe)
                {
                    fe.Margin = new Thickness(c == 0 ? 0 : 10, rowPad, 0, rowPad);
                    if (rightAlign?[c] == true)
                    {
                        fe.HorizontalAlignment = HorizontalAlignment.Right;
                        if (fe is TextBlock tb) tb.TextAlignment = TextAlignment.Right;
                    }
                    if (fe.VerticalAlignment == VerticalAlignment.Stretch) fe.VerticalAlignment = VerticalAlignment.Center;
                }
                Grid.SetRow(e, r); Grid.SetColumn(e, c);
                g.Children.Add(e);
            }
            r++; n++;
        }
        if (n == 0 && empty is not null)
        {
            g.RowDefinitions.Add(new RowDefinition { Height = GridLength.Auto });
            var t = Caption(empty, new Thickness(0, 8, 0, 4));
            Grid.SetRow(t, r); Grid.SetColumnSpan(t, widths.Length);
            g.Children.Add(t);
        }
        return g;
    }

    public static TextBlock Cell(string? text, bool secondary = false, bool wrap = false, FontWeight? weight = null)
        => Text(text, "Body", 13, weight, secondary ? "TextFillColorSecondaryBrush" : null, wrap: wrap);

    public static Bar BarCell(double frac, Color c, double width = 90)
        => new() { Fraction = frac, Fill = c, Width = width, Height = 6 };

    private static GridLength ParseWidth(string w)
    {
        if (w == "Auto") return GridLength.Auto;
        if (w.EndsWith('*')) return new GridLength(w.Length == 1 ? 1 : double.Parse(w[..^1], System.Globalization.CultureInfo.InvariantCulture), GridUnitType.Star);
        return new GridLength(double.Parse(w, System.Globalization.CultureInfo.InvariantCulture));
    }

    public static Ellipse Swatch(Color c, double size = 8)
        => new() { Width = size, Height = size, Fill = Theme.Brush(c), VerticalAlignment = VerticalAlignment.Center };

    /// <summary>Legend: colored line swatch + text in text color.</summary>
    public static StackPanel Legend(params (string label, Color color)[] items)
    {
        var sp = new StackPanel { Orientation = Orientation.Horizontal };
        foreach (var (label, color) in items)
        {
            var r = new Rectangle { Width = 14, Height = 3, RadiusX = 1.5, RadiusY = 1.5, Fill = Theme.Brush(color), VerticalAlignment = VerticalAlignment.Center };
            sp.Children.Add(r);
            sp.Children.Add(Text(label, "Caption", 12, margin: new Thickness(6, 0, 16, 0), wrap: false));
        }
        return sp;
    }
}
