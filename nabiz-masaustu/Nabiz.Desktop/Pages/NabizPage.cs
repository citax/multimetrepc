using System.Windows.Controls;
using Nabiz.Desktop.Services;

namespace Nabiz.Desktop.Pages;

/// <summary>
/// Base for the five pages. The window tells each page when it becomes the
/// current one; pages react to the shared live poll only while current, and
/// reload their slower data at most every <see cref="SlowRefresh"/>.
/// </summary>
public abstract class NabizPage : Page
{
    public bool IsCurrent { get; private set; }
    protected virtual TimeSpan SlowRefresh => TimeSpan.FromSeconds(60);
    private DateTime _loadedAt = DateTime.MinValue;
    private bool _loading;

    protected NabizPage()
    {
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
}
