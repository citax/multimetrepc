using System.Runtime.InteropServices;
using System.Windows;
using Multimetre.Desktop.Services;
using Wpf.Ui.Appearance;
using Wpf.Ui.Controls;

namespace Multimetre.Desktop;

/// <summary>
/// Multimetre desktop UI. Command line:
///   Multimetre.exe                                normal start (single instance)
///   Multimetre.exe --ekran-goruntusu &lt;klasör&gt;     render every page (light + dark) to PNG and exit (hidden)
///   Multimetre.exe --api http://127.0.0.1:47801/  use another collector address (tests, hidden)
///   Multimetre.exe --arka-plan                    start the background collector and exit, no window
///                                                 (the sign-in entry: Settings > Apps > Startup lists it as "Multimetre")
///   Multimetre.exe --artik                        only the "forgotten server" warning (opened by the collector)
/// </summary>
public partial class App : Application
{
    private const string MutexName = @"Local\Multimetre.Desktop.SingleInstance";
    private const string ActivateName = @"Local\Multimetre.Desktop.Activate";
    private const string LeftoverMutexName = @"Local\Multimetre.Desktop.Leftover";
    private Mutex? _mutex;
    private EventWaitHandle? _activate;

    [DllImport("user32.dll")]
    private static extern bool AllowSetForegroundWindow(int processId);

    protected override void OnStartup(StartupEventArgs e)
    {
        base.OnStartup(e);
        if (e.Args.Contains("--arka-plan"))
        {
            // sign-in entry: only the collector is started, an open panel is left alone
            Shutdown(Api.StartCollector() ? 0 : 1);
            return;
        }
        string? shotDir = Arg(e.Args, "--ekran-goruntusu");
        var api = Arg(e.Args, "--api");
        if (api is not null) Api.BaseUrl = api.EndsWith('/') ? api : api + "/";

        if (e.Args.Contains("--artik"))
        {
            _ = ShowLeftoversAsync();
            return;
        }

        if (shotDir is null)
        {
            _mutex = new Mutex(true, MutexName, out bool first);
            if (!first)
            {
                // already running: bring that window forward and quit
                try
                {
                    AllowSetForegroundWindow(-1);
                    using var ev = EventWaitHandle.OpenExisting(ActivateName);
                    ev.Set();
                }
                catch { }
                Shutdown();
                return;
            }
            _activate = new EventWaitHandle(false, EventResetMode.AutoReset, ActivateName);
        }

        ApplicationThemeManager.Changed += (_, _) => Theme.RaiseChanged();
        var w = new MainWindow();
        MainWindow = w;

        if (shotDir is not null)
        {
            ApplicationThemeManager.Apply(ApplicationTheme.Light, WindowBackdropType.None, true);
            _ = Screenshot.RunAsync(w, shotDir);
            return;
        }

        ApplicationThemeManager.ApplySystemTheme(true);
        w.Loaded += (_, _) => SystemThemeWatcher.Watch(w, WindowBackdropType.Mica, true);
        ThreadPool.RegisterWaitForSingleObject(_activate!, (_, _) => Dispatcher.BeginInvoke(() => w.BringToFront()), null, -1, false);
        w.Show();
    }

    private async Task ShowLeftoversAsync()
    {
        ShutdownMode = ShutdownMode.OnExplicitShutdown;
        _mutex = new Mutex(true, LeftoverMutexName, out bool first);
        if (!first)
        {
            // already on screen: it refreshes itself
            _mutex.Dispose();
            _mutex = null;
            Shutdown();
            return;
        }
        ApplicationThemeManager.ApplySystemTheme(true);
        var w = new LeftoverWindow();
        MainWindow = w;
        if (!await w.LoadAsync()) { Shutdown(); return; }
        w.Closed += (_, _) => Shutdown();
        w.Start();
    }

    protected override void OnExit(ExitEventArgs e)
    {
        LiveState.I.SetActive(false);
        _activate?.Dispose();
        if (_mutex is not null)
        {
            try { _mutex.ReleaseMutex(); } catch { }
            _mutex.Dispose();
        }
        base.OnExit(e);
    }

    private static string? Arg(string[] args, string name)
    {
        var i = Array.IndexOf(args, name);
        return i >= 0 && i + 1 < args.Length ? args[i + 1] : null;
    }
}
