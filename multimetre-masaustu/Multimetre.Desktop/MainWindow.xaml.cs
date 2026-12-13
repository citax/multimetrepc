using System.Windows;
using Multimetre.Desktop.Pages;
using Multimetre.Desktop.Services;
using Wpf.Ui.Abstractions;
using Wpf.Ui.Controls;

namespace Multimetre.Desktop;

public partial class MainWindow : FluentWindow
{
    private readonly PageProvider _pages = new();
    private MultimetrePage? _current;

    public MainWindow()
    {
        InitializeComponent();
        Nav.SetPageProviderService(_pages);
        Nav.Navigated += (_, e) => OnNavigated(e.Page as MultimetrePage);
        Loaded += (_, _) =>
        {
            Nav.Navigate(typeof(NowPage));
            UpdateActive();
        };
        StateChanged += (_, _) => UpdateActive();
        IsVisibleChanged += (_, _) => UpdateActive();
        LiveState.I.NowUpdated += UpdateFooter;
        LiveState.I.OfflineChanged += () =>
        {
            bool off = LiveState.I.Offline;
            OfflineBar.Visibility = off ? Visibility.Visible : Visibility.Collapsed;
            PauseButton.IsEnabled = !off;
            if (off)
            {
                SourceText.Text = "Bağlantı yok";
                SourceIcon.Symbol = SymbolRegular.PlugDisconnected24;
                LastText.Text = LiveState.I.LastOk == default ? "Arka plan izleyicisi yanıt vermiyor" : "Son veri " + LiveState.I.LastOk.ToString("HH:mm:ss");
            }
        };
    }

    public MultimetrePage? CurrentPage => _current;

    public T Page<T>() where T : MultimetrePage => (T)_pages.GetPage(typeof(T))!;

    public void NavigateTo(Type t) => Nav.Navigate(t);

    private void OnNavigated(MultimetrePage? p)
    {
        if (p == _current) return;
        _current?.SetCurrent(false);
        _current = p;
        _current?.SetCurrent(true);
    }

    /// <summary>Poll only while the window is visible and not minimized.</summary>
    private void UpdateActive()
    {
        bool on = IsVisible && WindowState != WindowState.Minimized && !ScreenshotMode;
        bool was = LiveState.I.Running;
        LiveState.I.SetActive(on);
        if (on && _current is not null) _current.SetCurrent(true);
        if (was && !on && !ScreenshotMode) TrimMemory();
    }

    [System.Runtime.InteropServices.DllImport("psapi.dll")]
    private static extern bool EmptyWorkingSet(IntPtr hProcess);

    /// <summary>Minimized: give the memory back to Windows until the window is opened again.</summary>
    private static void TrimMemory()
    {
        GC.Collect(2, GCCollectionMode.Forced, true, true);
        GC.WaitForPendingFinalizers();
        try { EmptyWorkingSet(System.Diagnostics.Process.GetCurrentProcess().Handle); } catch { }
    }

    public bool ScreenshotMode { get; set; }

    private void UpdateFooter()
    {
        var n = LiveState.I.Now;
        var s = n?["sample"];
        if (s is null) { SourceText.Text = "İlk ölçüm bekleniyor"; return; }
        bool onBatt = s.D("on_ac") == 0;
        var pct = s.D("batt_pct");
        bool charging = (s.D("charge_w") ?? 0) > 0;
        SourceText.Text = onBatt ? $"Pilde · {Fmt.Pct(pct)}" : charging ? $"Şarj oluyor · {Fmt.Pct(pct)}" : $"Prizde · {Fmt.Pct(pct)}";
        SourceIcon.Symbol = onBatt ? BatterySymbol(pct) : charging ? SymbolRegular.BatteryCharge24 : SymbolRegular.PlugConnected24;
        var paused = n.D("paused_until") ?? 0;
        if (paused > 0)
        {
            LastText.Text = $"Kayıt {Fmt.HhMm(paused)}'e kadar duraklatıldı";
            PauseButton.Content = "Kayda devam et";
            PauseButton.Tag = true;
        }
        else
        {
            LastText.Text = "Son ölçüm " + Fmt.HhMmSs(s.D("ts") ?? 0);
            PauseButton.Content = "Kaydı 1 saat duraklat";
            PauseButton.Tag = false;
        }
    }

    private static SymbolRegular BatterySymbol(double? pct) => pct switch
    {
        null => SymbolRegular.Battery524,
        < 10 => SymbolRegular.Battery024,
        < 30 => SymbolRegular.Battery224,
        < 50 => SymbolRegular.Battery424,
        < 70 => SymbolRegular.Battery624,
        < 90 => SymbolRegular.Battery824,
        _ => SymbolRegular.Battery1024,
    };

    private async void PauseButton_Click(object sender, RoutedEventArgs e)
    {
        bool paused = PauseButton.Tag is true;
        PauseButton.IsEnabled = false;
        try
        {
            await Api.PostAsync("api/pause", new { seconds = paused ? 0 : 3600 });
            await LiveState.I.PollAsync();
        }
        catch { /* offline bar covers it */ }
        finally { PauseButton.IsEnabled = true; }
    }

    private async void StartButton_Click(object sender, RoutedEventArgs e)
    {
        StartButton.IsEnabled = false;
        StartStatus.Text = "Başlatılıyor…";
        StartStatus.Visibility = Visibility.Visible;
        bool ran = await Task.Run(Api.StartCollector);
        bool up = false;
        for (int i = 0; i < 25 && !up; i++)
        {
            await Task.Delay(1000);
            up = await Api.PingAsync();
        }
        if (up)
        {
            StartStatus.Text = "";
            await LiveState.I.PollAsync();
            _current?.SetCurrent(true);
        }
        else
        {
            StartStatus.Text = ran ? "Başlamadı. Günlük: %LOCALAPPDATA%\\Multimetre\\multimetre.log" : "\"Multimetre\" zamanlanmış görevi bulunamadı (kur.ps1 ile kurun).";
        }
        StartButton.IsEnabled = true;
    }

    public void BringToFront()
    {
        if (WindowState == WindowState.Minimized) WindowState = WindowState.Normal;
        Show();
        Activate();
        Topmost = true;
        Topmost = false;
        Focus();
    }

    /// <summary>One instance per page, created on first use and kept (state + charts survive navigation).</summary>
    private sealed class PageProvider : INavigationViewPageProvider
    {
        private readonly Dictionary<Type, object> _cache = new();

        public object? GetPage(Type pageType)
        {
            if (!_cache.TryGetValue(pageType, out var p)) _cache[pageType] = p = Activator.CreateInstance(pageType)!;
            return p;
        }
    }
}
