using System.Windows;
using System.Windows.Media;
using Wpf.Ui.Appearance;

namespace Multimetre.Desktop.Services;

/// <summary>
/// Chart series colors, selected per theme (not auto-flipped). Categorical slots
/// from the validated data-viz palette: blue = CPU, orange = NVIDIA GPU,
/// aqua = whole system / battery, violet = memory.
/// </summary>
public static class Theme
{
    public static bool IsDark => ApplicationThemeManager.GetAppTheme() == ApplicationTheme.Dark;

    public static Color Cpu => IsDark ? Hex("#338ced") : Hex("#257de0");
    public static Color Gpu => IsDark ? Hex("#e76624") : Hex("#f47230");
    public static Color Sys => IsDark ? Hex("#00a888") : Hex("#00a383");
    public static Color Mem => IsDark ? Hex("#9887ef") : Hex("#6a4ce2");
    /// <summary>"Everything else" in the power split: a neutral gray, not a series hue.</summary>
    public static Color Rest => IsDark ? Hex("#6e6e6e") : Hex("#b4b4b4");
    // status marks (event lines): fixed, always paired with a label in the tooltip / legend
    public static Color Critical => Hex("#dc3c3d");
    public static Color Serious => Hex("#f18a59");
    public static Color Neutral => IsDark ? Hex("#8a8a8a") : Hex("#9a9a9a");

    public static Color TextPrimary => Res("TextFillColorPrimary", IsDark ? Colors.White : Hex("#1b1b1b"));
    public static Color TextSecondary => Res("TextFillColorSecondary", IsDark ? Hex("#c5c5c5") : Hex("#5d5d5d"));
    public static Color Grid => IsDark ? Color.FromArgb(28, 255, 255, 255) : Color.FromArgb(22, 0, 0, 0);
    public static Color Axis => IsDark ? Color.FromArgb(60, 255, 255, 255) : Color.FromArgb(55, 0, 0, 0);

    public static event Action? Changed;
    public static void RaiseChanged() => Changed?.Invoke();

    public static Color Hex(string h) => (Color)ColorConverter.ConvertFromString(h);
    public static SolidColorBrush Brush(Color c) { var b = new SolidColorBrush(c); b.Freeze(); return b; }

    private static Color Res(string key, Color fallback)
        => Application.Current?.TryFindResource(key) is Color c ? c : fallback;

    public static ScottPlot.Color SP(Color c) => new(c.R, c.G, c.B, c.A);
}
