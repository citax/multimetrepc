using System.Windows;
using System.Windows.Controls;
using System.Windows.Documents;
using System.Windows.Media;
using Multimetre.Desktop.Services;
using Wpf.Ui.Controls;
using TextBlock = System.Windows.Controls.TextBlock;

namespace Multimetre.Desktop.Controls;

/// <summary>
/// One live metric: label + status chip, one big number, a short caption, and a
/// sparkline of the last ~10 minutes.
/// </summary>
public sealed class MetricTile : UserControl
{
    private readonly TextBlock _label;
    private readonly SymbolIcon _icon;
    private readonly ContentControl _pill = new() { VerticalAlignment = VerticalAlignment.Center, Focusable = false };
    private readonly TextBlock _value;
    private readonly Run _num = new(), _unit = new();
    private readonly TextBlock _caption;
    private readonly Sparkline _spark = new() { Height = 38, Margin = new Thickness(-2, 10, -2, 0) };
    private readonly Border _card;
    private Level _level = (Level)(-1);

    public string Label { get => _label.Text; set => _label.Text = value; }
    public SymbolRegular Symbol { get => _icon.Symbol; set => _icon.Symbol = value; }

    public MetricTile()
    {
        _icon = Ui.Icon(SymbolRegular.Pulse24, 16);
        _label = Ui.Text("", "Caption", 13, FontWeights.SemiBold, "TextFillColorSecondaryBrush", new Thickness(7, 0, 8, 0), wrap: false);
        _label.VerticalAlignment = VerticalAlignment.Center;

        var head = new Grid();
        head.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });
        head.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
        head.Children.Add(_icon);
        Grid.SetColumn(_label, 1); head.Children.Add(_label);

        _value = new TextBlock { VerticalAlignment = VerticalAlignment.Center, TextTrimming = TextTrimming.CharacterEllipsis };
        _value.SetResourceReference(StyleProperty, "BigNumber");
        _unit.FontSize = 17;
        _unit.FontWeight = FontWeights.Normal;
        _unit.SetResourceReference(TextElement.ForegroundProperty, "TextFillColorSecondaryBrush");
        _value.Inlines.Add(_num);
        _value.Inlines.Add(_unit);

        _caption = Ui.Text("", "Caption", 12.5, margin: new Thickness(0, 2, 0, 0));
        _caption.MinHeight = 34;
        _caption.MaxHeight = 52;
        _caption.TextTrimming = TextTrimming.CharacterEllipsis;
        _caption.LineHeight = 17;

        var stack = new Grid();
        stack.RowDefinitions.Add(new RowDefinition { Height = GridLength.Auto });
        stack.RowDefinitions.Add(new RowDefinition { Height = GridLength.Auto });
        stack.RowDefinitions.Add(new RowDefinition { Height = new GridLength(1, GridUnitType.Star) });
        stack.RowDefinitions.Add(new RowDefinition { Height = GridLength.Auto });
        stack.Children.Add(head);
        // big number with the status chip on its right
        var valueRow = new Grid { Height = 50, Margin = new Thickness(0, 6, 0, 0) };
        valueRow.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
        valueRow.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });
        valueRow.Children.Add(_value);
        _pill.Margin = new Thickness(6, 0, 0, 0);
        Grid.SetColumn(_pill, 1); valueRow.Children.Add(_pill);
        Grid.SetRow(valueRow, 1); stack.Children.Add(valueRow);
        Grid.SetRow(_caption, 2); stack.Children.Add(_caption);
        Grid.SetRow(_spark, 3); stack.Children.Add(_spark);

        _card = Ui.Card(stack);
        _card.Padding = new Thickness(16, 14, 16, 12);
        Content = _card;
        SetLevel(Level.None);
    }

    /// <summary>Number + unit; a word instead of a number ("Prizde") is drawn a bit smaller.</summary>
    public void SetValue(string num, string unit = "")
    {
        bool word = num.Length > 0 && char.IsLetter(num[0]);
        _value.FontSize = word ? 26 : 34;
        _num.Text = num;
        _unit.Text = unit.Length > 0 ? " " + unit : "";
    }

    public void SetCaption(string text) => _caption.Text = text;

    public void SetLevel(Level l)
    {
        if (l == _level) return;
        _level = l;
        _pill.Content = l == Level.None ? null : Ui.Pill(l);
        // a thin status-colored edge for Dikkat / Kritik, otherwise the normal card stroke
        if (l is Level.Dikkat or Level.Kritik)
            _card.SetResourceReference(Border.BorderBrushProperty, Ui.LevelLook(l).fg);
        else
            _card.SetResourceReference(Border.BorderBrushProperty, "CardStrokeColorDefaultBrush");
    }

    public void SetSpark(IReadOnlyList<(double ts, double v)> pts, Color color, double minRange = 4, double? floor = null, double gapS = 60)
        => _spark.Set(pts, color, LiveState.SparkSpanS, minRange, floor, gapS);

    public void ShowSpark(bool on) => _spark.Visibility = on ? Visibility.Visible : Visibility.Collapsed;
}
