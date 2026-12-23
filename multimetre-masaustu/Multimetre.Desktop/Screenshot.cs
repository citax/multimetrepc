using System.IO;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Media;
using System.Windows.Media.Imaging;
using System.Windows.Threading;
using Multimetre.Desktop.Pages;
using Multimetre.Desktop.Services;
using Wpf.Ui.Appearance;
using Wpf.Ui.Controls;

namespace Multimetre.Desktop;

/// <summary>
/// Hidden "--ekran-goruntusu &lt;klasör&gt;" mode: shows the window off-screen at
/// 1280x800, renders every page with live data in light and dark theme to PNG
/// (window view + full-length page), then exits.
/// </summary>
public static class Screenshot
{
    private static readonly (Type type, string name)[] Pages =
    {
        (typeof(NowPage), "1-simdi"), (typeof(HistoryPage), "2-gecmis"), (typeof(ShutdownsPage), "3-kapanmalar"),
        (typeof(BatteryPage), "4-pil"), (typeof(AlertsPage), "5-uyarilar"), (typeof(LeftoversPage), "6-arkada-kalanlar"),
    };

    public static async Task RunAsync(MainWindow w, string dir)
    {
        int code = 0;
        try
        {
            Directory.CreateDirectory(dir);
            w.ScreenshotMode = true;
            w.WindowBackdropType = WindowBackdropType.None;
            w.ShowInTaskbar = false;
            w.ShowActivated = false;
            w.WindowStartupLocation = WindowStartupLocation.Manual;
            w.Left = -30000;
            w.Top = -30000;
            w.Width = 1280;
            w.Height = 800;
            w.Root.SetResourceReference(Panel.BackgroundProperty, "ApplicationBackgroundBrush");
            w.Show();
            await Settle(800);
            await LiveState.I.PollAsync();
            await LiveState.I.PollAsync();
            foreach (var theme in new[] { ApplicationTheme.Light, ApplicationTheme.Dark })
            {
                ApplicationThemeManager.Apply(theme, WindowBackdropType.None, true);
                await Settle(300);
                var lw = new LeftoverWindow { WindowBackdropType = WindowBackdropType.None, ShowInTaskbar = false, Left = -30000, Top = -30000 };
                lw.View.SetResourceReference(Panel.BackgroundProperty, "ApplicationBackgroundBrush");
                if (await lw.LoadAsync())
                {
                    lw.ShowOffScreen();
                    await Settle(600);
                    Save(lw.View, lw.View.ActualWidth, lw.View.ActualHeight,
                         Path.Combine(dir, $"7-uyari-penceresi-{(theme == ApplicationTheme.Dark ? "koyu" : "acik")}.png"), null);
                }
                lw.Close();
                foreach (var (type, name) in Pages)
                {
                    w.NavigateTo(type);
                    await Settle(300);
                    if (w.CurrentPage is MultimetrePage p)
                    {
                        await p.RefreshAsync(force: true);
                        await LiveState.I.PollAsync();
                    }
                    await Settle(900);
                    var suffix = theme == ApplicationTheme.Dark ? "koyu" : "acik";
                    Save(w.Root, w.Root.ActualWidth, w.Root.ActualHeight, Path.Combine(dir, $"{name}-{suffix}.png"), null);
                    if (w.CurrentPage is HistoryPage hp)
                    {
                        hp.DemoHover(0.93);
                        await Settle(400);
                        Save(w.Root, w.Root.ActualWidth, w.Root.ActualHeight, Path.Combine(dir, $"{name}-{suffix}-ipucu.png"), null);
                    }
                    if (w.CurrentPage?.Content is ScrollViewer sv && sv.Content is FrameworkElement body)
                    {
                        var bg = (w.Root.Background as SolidColorBrush)?.Color ?? Colors.White;
                        Save(body, body.ActualWidth + body.Margin.Left + body.Margin.Right, body.ActualHeight + body.Margin.Top + body.Margin.Bottom,
                             Path.Combine(dir, $"{name}-{suffix}-tam.png"), bg, body.Margin);
                    }
                }
            }
        }
        catch (Exception ex)
        {
            File.WriteAllText(Path.Combine(dir, "hata.txt"), ex.ToString());
            code = 1;
        }
        Application.Current.Shutdown(code);
    }

    private static async Task Settle(int ms)
    {
        await Application.Current.Dispatcher.InvokeAsync(() => { }, DispatcherPriority.ContextIdle);
        await Task.Delay(ms);
        await Application.Current.Dispatcher.InvokeAsync(() => { }, DispatcherPriority.ContextIdle);
    }

    private static void Save(FrameworkElement el, double w, double h, string path, Color? bg, Thickness margin = default)
    {
        const double scale = 1.0;
        var dv = new DrawingVisual();
        using (var dc = dv.RenderOpen())
        {
            if (bg is not null) dc.DrawRectangle(new SolidColorBrush(bg.Value), null, new Rect(0, 0, w, h));
            var vb = new VisualBrush(el) { Stretch = Stretch.None, AlignmentX = AlignmentX.Left, AlignmentY = AlignmentY.Top };
            dc.DrawRectangle(vb, null, new Rect(margin.Left, margin.Top, el.ActualWidth, el.ActualHeight));
        }
        var rtb = new RenderTargetBitmap((int)Math.Ceiling(w * scale), (int)Math.Ceiling(h * scale), 96 * scale, 96 * scale, PixelFormats.Pbgra32);
        rtb.Render(dv);
        var enc = new PngBitmapEncoder();
        enc.Frames.Add(BitmapFrame.Create(rtb));
        using var fs = File.Create(path);
        enc.Save(fs);
    }
}
