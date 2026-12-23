using System.Windows;
using Multimetre.Desktop.Controls;
using Multimetre.Desktop.Services;

namespace Multimetre.Desktop.Pages;

public partial class LeftoversPage : MultimetrePage
{
    private readonly LeftoverList _list = new();

    protected override TimeSpan SlowRefresh => TimeSpan.FromSeconds(5);

    public LeftoversPage()
    {
        InitializeComponent();
        List.Content = _list;
        _list.Changed += () => Empty.Visibility = _list.Count == 0 ? Visibility.Visible : Visibility.Collapsed;
    }

    protected override async Task LoadAsync()
    {
        await _list.RefreshAsync();
        var min = Fmt.F0(LiveState.I.Config.D("leftover_hot_min") ?? 10);
        Note.Text = $"Biri {min} dakika boyunca işlemciyi yorarsa Multimetre küçük bir pencereyle uyarır. Sunucuyu kapatmak projenin dosyalarına dokunmaz.";
    }
}
