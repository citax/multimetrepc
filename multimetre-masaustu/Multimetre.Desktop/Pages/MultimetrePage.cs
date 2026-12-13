using System.Windows;
using System.Windows.Controls;
using System.Windows.Data;
using System.Windows.Media;
using Multimetre.Desktop.Services;

namespace Multimetre.Desktop.Pages;

/// <summary>
/// Base for the five pages. The window tells each page when it becomes the
/// current one; pages react to the shared live poll only while current, and
/// reload their slower data at most every <see cref="SlowRefresh"/>.
/// </summary>
public abstract class MultimetrePage : Page
{
    public bool IsCurrent { get; private set; }
    protected virtual TimeSpan SlowRefresh => TimeSpan.FromSeconds(60);
    private DateTime _loadedAt = DateTime.MinValue;
    private bool _loading;

    protected MultimetrePage()
    {
        // WPF-UI's NavigationView measures pages with unbounded height, so the page's own
        // ScrollViewer grew to its content and never scrolled. Pin the page height to the
        // hosting frame so the ScrollViewer gets a real viewport.
        Loaded += (_, _) => BindHeightToHost();
        LiveState.I.NowUpdated += () => { if (IsCurrent) OnNow(); };
        Theme.Changed += () => { if (_loadedAt != DateTime.MinValue) OnThemeChanged(); };
    }

    public void SetCurrent(bool on)
    {
        IsCurrent = on;
        if (on)
        {
            if (LiveState.I.HasData) OnNow();
            _ = RefreshAsync(force: false);
        }
    }

    /// <summary>Loads the page's own endpoints (history, shutdowns, ...).</summary>
    public async Task RefreshAsync(bool force)
    {
        if (_loading) return;
        if (!force && DateTime.Now - _loadedAt < SlowRefresh) return;
        _loading = true;
        try
        {
            await LoadAsync();
            _loadedAt = DateTime.Now;
        }
        catch
        {
            // offline: the window's InfoBar explains it; keep what is on screen
        }
        finally
        {
            _loading = false;
        }
    }

    protected virtual Task LoadAsync() => Task.CompletedTask;

    /// <summary>Called after every live poll while this page is on screen.</summary>
    protected virtual void OnNow()
    {
        if (DateTime.Now - _loadedAt >= SlowRefresh) _ = RefreshAsync(false);
    }

    protected virtual void OnThemeChanged() { }

    private void BindHeightToHost()
    {
        DependencyObject? p = VisualTreeHelper.GetParent(this);
        while (p != null && p is not Frame) p = VisualTreeHelper.GetParent(p);
        if (p is Frame host)
            SetBinding(HeightProperty, new Binding(nameof(ActualHeight)) { Source = host });
    }
}
