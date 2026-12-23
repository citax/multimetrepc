using System.Windows;
using System.Windows.Threading;
using Multimetre.Desktop.Controls;
using Wpf.Ui.Controls;

namespace Multimetre.Desktop;

/// <summary>
/// "Multimetre.exe --artik": the warning the collector opens when a forgotten server keeps the processor busy.
/// Sits at the bottom right without taking the keyboard, and closes by itself once nothing is left to answer.
/// </summary>
public partial class LeftoverWindow : FluentWindow
{
    private readonly LeftoverList _list = new() { OnlyWarnings = true };
    private readonly DispatcherTimer _timer = new() { Interval = TimeSpan.FromSeconds(5) };
    private int _failures;
    private bool _pinned;

    public LeftoverWindow()
    {
        InitializeComponent();
        Scroll.Content = _list;
        _list.Changed += () => Heading.Text = _list.Count > 1
            ? $"Unutulmuş {_list.Count} sunucu işlemciyi yoruyor" : "Unutulmuş bir sunucu işlemciyi yoruyor";
        SizeChanged += (_, _) => Place();
        _timer.Tick += async (_, _) => await PollAsync();
        Closed += (_, _) => _timer.Stop();
    }

    public System.Windows.Controls.Grid View => Root;

    /// <summary>Loads the list first, so an empty window never appears. False when there is nothing to show.</summary>
    public async Task<bool> LoadAsync()
    {
        try { await _list.RefreshAsync(); } catch { return false; }
        return _list.Count > 0;
    }

    public void Start()
    {
        _list.Changed += () => { if (_list.Count == 0) Close(); };
        Show();
        Place();
        _timer.Start();
    }

    /// <summary>For the screenshot mode.</summary>
    public void ShowOffScreen()
    {
        _pinned = true;
        Show();
    }

    private async Task PollAsync()
    {
        try
        {
            await _list.RefreshAsync();
            _failures = 0;
        }
        catch
        {
            if (++_failures >= 6) Close(); // the collector is gone: the buttons could not do anything
        }
    }

    private void Place()
    {
        if (_pinned) return;
        var a = SystemParameters.WorkArea;
        Left = a.Right - ActualWidth - 16;
        Top = a.Bottom - ActualHeight - 16;
    }
}
