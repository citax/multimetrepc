using System.Text.Json.Nodes;
using System.Windows;
using System.Windows.Controls;
using Multimetre.Desktop.Controls;
using Multimetre.Desktop.Services;
using Wpf.Ui.Controls;
using TextBlock = System.Windows.Controls.TextBlock;

namespace Multimetre.Desktop.Pages;

public partial class NowPage : MultimetrePage
{
    private string _badgeKey = "?", _culpritKey = "?", _topKey = "?", _sysKey = "?";
    private DateTime _pilAt = DateTime.MinValue;
    private bool _pilBusy;

    public NowPage()
    {
        InitializeComponent();
        SizeChanged += (_, _) => Relayout();
    }

    private void Relayout()
    {
        bool narrow = ActualWidth < 960;
        Tiles.Rows = narrow ? 0 : 1;
        Tiles.Columns = narrow ? 3 : 5;
    }

    protected override void OnThemeChanged()
    {
        _badgeKey = _culpritKey = _topKey = _sysKey = "?";
        if (LiveState.I.HasData) OnNow();
    }

    protected override void OnNow()
    {
        var d = LiveState.I.Now;
        var s = d?["sample"];
        if (DateTime.Now - _pilAt > TimeSpan.FromSeconds(30)) _ = LoadPilAsync();
        if (d is null) return;
        Footer.Text = OverheadText(d["overhead"]);
        if (s is null)
        {
            Headline.Text = "İlk ölçüm bekleniyor…";
            return;
        }
        Stamp.Text = "Son ölçüm " + Fmt.HhMmSs(s.D("ts") ?? 0);
        RenderBadges(d);
        RenderTiles(d, s);
        RenderCulprits(d);
        RenderPower(s);
        RenderTops(d);
        RenderSystem(d, s);
    }

    public static string OverheadText(JsonNode? o)
        => o is null ? "" : $"Multimetre'nin kendi yükü: işlemci ortalama %{Fmt.F2(o.D("cpu_pct_total"))} · {Fmt.F0(o.D("rss_mb"))} MB bellek. Veriler yalnızca bu bilgisayarda tutulur.";

    // ------------------------------------------------------------------ badges
    private void RenderBadges(JsonNode d)
    {
        var list = d.A("badges").ToList();
        var key = string.Join("|", list.Select(b => b.S("level") + b.S("text")));
        if (key == _badgeKey) return;
        _badgeKey = key;
        Badges.Children.Clear();
        if (list.Count == 0)
        {
            Badges.Children.Add(new InfoBar
            {
                Title = "Şu an bir sorun görünmüyor",
                Message = "Sıcaklıklar ve güç çekişi olağan aralıkta.",
                Severity = InfoBarSeverity.Success, IsOpen = true, IsClosable = false, Margin = new Thickness(0, 0, 0, 6),
            });
            return;
        }
        foreach (var b in list)
        {
            var lv = b.S("level");
            var text = b.S("text") ?? "";
            string title = text, msg = "";
            var i = text.IndexOf(": ", StringComparison.Ordinal);
            if (i > 0) { title = text[..i]; msg = text[(i + 2)..]; }
            Badges.Children.Add(new InfoBar
            {
                Title = title,
                Message = msg,
                Severity = lv switch { "critical" => InfoBarSeverity.Error, "serious" or "warning" => InfoBarSeverity.Warning, "good" => InfoBarSeverity.Success, _ => InfoBarSeverity.Informational },
                IsOpen = true, IsClosable = false, Margin = new Thickness(0, 0, 0, 6),
            });
        }
    }

    // ------------------------------------------------------------------ tiles
    private void RenderTiles(JsonNode d, JsonNode s)
    {
        var L = LiveState.I.Limits;
        var live = LiveState.I;
        bool onBatt = s.D("on_ac") == 0;
        var pct = s.D("batt_pct");

        // power
        if (onBatt)
        {
            var w = d.D("draw_avg_w") ?? s.D("draw_w");
            TPower.SetValue(Fmt.F0(w), "W");
            var rt = d.D("runtime_h");
            TPower.SetCaption($"Pilden · kalan ~{Fmt.Dur(rt)}\nanlık {Fmt.F0(s.D("draw_w"))} W · pil {Fmt.Pct(pct)}");
            var lv = Thresholds.Grade(w, L.BattDrawDikkat, L.BattDrawKritik);
            if (pct is not null && pct <= L.BattLow) lv = Level.Kritik;
            TPower.SetLevel(lv);
            TPower.SetSpark(live.Series("draw_w"), Theme.Sys, minRange: 8, floor: 0);
            TPower.ShowSpark(true);
        }
        else
        {
            var ch = s.D("charge_w");
            TPower.SetValue("Prizde");
            TPower.SetCaption(ch > 0
                ? $"Şarj: {Fmt.F1(ch)} W · pil {Fmt.Pct(pct)}\nÇekiş yalnız pilde ölçülür"
                : $"Pil {Fmt.Pct(pct)}{(pct >= 99 ? " (dolu)" : "")}\nÇekiş yalnız pilde ölçülür");
            TPower.SetLevel(Level.Normal);
            TPower.ShowSpark(false);
        }

        // cpu temperature
        var ct = s.D("cpu_temp");
        TCpuTemp.SetValue(Fmt.F0(ct), "°C");
        bool thr = (s.D("throttled") ?? 0) > 0;
        TCpuTemp.SetCaption((thr ? $"Isıdan yavaşlıyor (sınır {Fmt.Pct(s.D("passive_limit"))})" : "Isıdan yavaşlama yok")
                            + $"\nUyarı eşiği {Fmt.F0(L.CpuTempKritik)} °C");
        var clv = Thresholds.Grade(ct, L.CpuTempDikkat, L.CpuTempKritik);
        if (thr) clv = Thresholds.Max(clv, Level.Dikkat);
        TCpuTemp.SetLevel(clv);
        TCpuTemp.SetSpark(live.Series("cpu_temp"), Theme.Cpu, minRange: 6);

        // nvidia
        if (s.B("nvml") == true)
        {
            var gt = s.D("gpu_temp");
            TGpu.SetValue(Fmt.F0(gt), "°C");
            TGpu.SetCaption($"{Fmt.F1(s.D("gpu_w"))} W · yük {Fmt.Pct(s.D("gpu_util"))} · P{Fmt.F0(s.D("gpu_pstate"))}\n"
                            + (s.D("dgpu_display") == 1 ? "Ekranı bu kart sürüyor" : "Ekranı dahili kart sürüyor"));
            TGpu.SetLevel(Thresholds.Grade(gt, L.GpuTempDikkat, L.GpuTempKritik));
            TGpu.SetSpark(live.Series("gpu_temp"), Theme.Gpu, minRange: 6);
            TGpu.ShowSpark(true);
        }
        else if (s.D("nv_dstate") == 3)
        {
            TGpu.SetValue("Uyuyor");
            TGpu.SetCaption("Derin uykuda (D3),\ngüç harcamıyor");
            TGpu.SetLevel(Level.Normal);
            TGpu.ShowSpark(false);
        }
        else
        {
            TGpu.SetValue(Fmt.Dash);
            TGpu.SetCaption($"Pilde sorgulanmadı (uyanmasın)\nWindows'a göre yük {Fmt.Pct1(s.D("nv_util"))}");
            TGpu.SetLevel(Level.None);
            TGpu.ShowSpark(false);
        }

        // cpu load
        var cp = s.D("cpu_pct");
        TCpu.SetValue(Fmt.Pct(cp));
        var mhz = s.D("cpu_mhz");
        TCpu.SetCaption($"{(mhz is null ? "frekans –" : Fmt.F2(mhz / 1000) + " GHz ortalama")}\nen yüklü çekirdek {Fmt.Pct(s.D("core_max"))}");
        TCpu.SetLevel(Thresholds.Grade(cp, L.CpuLoadDikkat, L.CpuLoadKritik));
        TCpu.SetSpark(live.Series("cpu_pct"), Theme.Cpu, minRange: 10, floor: 0);

        // memory
        var mp = s.D("mem_pct");
        var tot = d["static"].D("ram_total_mb");
        TRam.SetValue(Fmt.Pct(mp));
        TRam.SetCaption($"{Fmt.F1(s.D("mem_used_mb") / 1024)} / {Fmt.F1(tot / 1024)} GB dolu\nayrılan {Fmt.F1(s.D("commit_gb"))} GB ({Fmt.Pct(s.D("commit_pct"))})");
        TRam.SetLevel(Thresholds.Grade(mp, L.RamDikkat, L.RamKritik));
        TRam.SetSpark(live.Series("mem_pct"), Theme.Mem, minRange: 6);
    }

    // ------------------------------------------------------------------ power breakdown
    /// <summary>Mean of a live series over the last <paramref name="spanS"/> seconds (NVML is read only every few samples on battery).</summary>
    private static double? Recent(string key, double spanS)
    {
        var pts = LiveState.I.Series(key);
        if (pts.Count == 0) return null;
        var t1 = pts[^1].ts;
        var sel = pts.Where(p => p.ts >= t1 - spanS).Select(p => p.v).ToList();
        return sel.Count == 0 ? null : sel.Average();
    }

    private void RenderPower(JsonNode s)
    {
        bool onBatt = s.D("on_ac") == 0;
        double? cpu = Recent("cpu_pkg_w", 60) ?? s.D("cpu_pkg_w");
        double? gpu = Recent("gpu_w", 90) ?? s.D("gpu_w");
        bool gpuAsleep = s.B("nvml") != true && s.D("nv_dstate") == 3;
        if (gpuAsleep) gpu = 0;
        double? total = onBatt ? Recent("draw_w", 60) ?? s.D("draw_w") : null;

        var rows = new List<(string label, double? w, System.Windows.Media.Color color, string? sub)>
        {
            ("İşlemci", cpu, Theme.Cpu, null),
            ("NVIDIA ekran kartı", gpu, Theme.Gpu, gpuAsleep ? "uykuda" : gpu is null ? "pilde sorgulanmadı" : null),
        };
        if (total is not null)
        {
            var rest = Math.Max(0, total.Value - (cpu ?? 0) - (gpu ?? 0));
            rows.Add(("Geri kalan", rest, Theme.Rest, null));
            PowerTotal.Text = $"Toplam {Fmt.F0(total)} W";
            PowerNote.Text = "Geri kalan: ekran, bellek, SSD, Wi-Fi, klavye ışıkları, fanlar ve voltaj dönüşüm kaybı (ayrı ölçülemiyor).";
        }
        else
        {
            PowerTotal.Text = "";
            PowerNote.Text = "Prizdeyken toplam çekiş ölçülemiyor; yalnızca işlemci ve ekran kartı gösteriliyor.";
        }
        double sum = total ?? rows.Sum(r => r.w ?? 0);
        PowerBar.Set(rows.Where(r => r.w > 0).Select(r => (r.w!.Value, r.color)).ToList(), Math.Max(sum, 0.1));
        PowerRows.Children.Clear();
        foreach (var (label, w, color, sub) in rows)
        {
            var g = new Grid { Margin = new Thickness(0, 4, 0, 4) };
            g.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });
            g.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
            g.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });
            g.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(44) });
            var sw = new System.Windows.Shapes.Rectangle { Width = 10, Height = 10, RadiusX = 2.5, RadiusY = 2.5, Fill = Theme.Brush(color), VerticalAlignment = VerticalAlignment.Center, Margin = new Thickness(0, 0, 10, 0) };
            g.Children.Add(sw);
            var lt = new TextBlock();
            lt.SetResourceReference(StyleProperty, "Body");
            lt.FontSize = 13;
            lt.Inlines.Add(new System.Windows.Documents.Run(label));
            if (sub is not null)
            {
                var r = new System.Windows.Documents.Run("  " + sub) { FontSize = 12 };
                r.SetResourceReference(System.Windows.Documents.TextElement.ForegroundProperty, "TextFillColorSecondaryBrush");
                lt.Inlines.Add(r);
            }
            lt.TextWrapping = TextWrapping.NoWrap;
            lt.TextTrimming = TextTrimming.CharacterEllipsis;
            Grid.SetColumn(lt, 1); g.Children.Add(lt);
            var wt = Ui.Text(w is null ? Fmt.Dash : Fmt.F1(w) + " W", "Body", 13, FontWeights.SemiBold, wrap: false);
            Grid.SetColumn(wt, 2); g.Children.Add(wt);
            var pt = Ui.Text(w is null || sum <= 0 ? "" : Fmt.Pct(100 * w / sum), "Caption", 12, wrap: false);
            pt.TextAlignment = TextAlignment.Right;
            pt.VerticalAlignment = VerticalAlignment.Center;
            Grid.SetColumn(pt, 3); g.Children.Add(pt);
            PowerRows.Children.Add(g);
        }
    }

    // ------------------------------------------------------------------ culprits
    private void RenderCulprits(JsonNode d)
    {
        // rebuild only when something visible changed (saves layout work on every poll)
        var key = (d["culprits"]?.ToJsonString() ?? "") + (d["explain"]?.ToJsonString() ?? "") + Theme.IsDark;
        if (key == _culpritKey) return;
        _culpritKey = key;
        var culprits = d.A("culprits").ToList();
        var texts = new HashSet<string>(culprits.Select(c => c.S("text") ?? ""));
        var explain = d.A("explain").Select(x => x.GetValue<string>()).ToList();
        int firstCulprit = explain.FindIndex(texts.Contains);
        var head = firstCulprit < 0 ? explain.Take(1).ToList() : explain.Take(firstCulprit).ToList();
        var hints = explain.Skip(head.Count).Where(x => !texts.Contains(x)).ToList();

        Headline.Text = head.Count > 0 ? string.Join(" ", head) : "Belirgin bir neden görünmüyor.";
        Culprits.Children.Clear();
        double max = Math.Max(0.01, culprits.Select(c => c.D("score") ?? 0).DefaultIfEmpty(0).Max());
        foreach (var c in culprits)
        {
            var name = c.S("n") ?? "?";
            var text = c.S("text") ?? "";
            var detail = text.StartsWith(name + ": ", StringComparison.Ordinal) ? text[(name.Length + 2)..] : text;
            bool gpu = c.S("by") is string by ? by == "gpu" : (c.D("gpu") ?? 0) > (c.D("cpu") ?? 0);
            var row = new Grid { Margin = new Thickness(0, 6, 0, 6) };
            row.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });
            row.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
            row.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(130) });
            var ic = new Border { Width = 32, Height = 32, CornerRadius = new CornerRadius(6), Margin = new Thickness(0, 0, 12, 0), VerticalAlignment = VerticalAlignment.Center };
            ic.SetResourceReference(Border.BackgroundProperty, "ControlAltFillColorSecondaryBrush");
            ic.Child = new SymbolIcon { Symbol = gpu ? SymbolRegular.DeveloperBoard20 : SymbolRegular.Apps20, FontSize = 16, HorizontalAlignment = HorizontalAlignment.Center, VerticalAlignment = VerticalAlignment.Center };
            ((SymbolIcon)ic.Child).SetResourceReference(Control.ForegroundProperty, "TextFillColorSecondaryBrush");
            row.Children.Add(ic);
            var sp = new StackPanel { VerticalAlignment = VerticalAlignment.Center };
            sp.Children.Add(Ui.Text(name, "Body", 13.5, FontWeights.SemiBold, wrap: false));
            sp.Children.Add(Ui.Caption(detail));
            Grid.SetColumn(sp, 1);
            row.Children.Add(sp);
            var bar = Ui.BarCell((c.D("score") ?? 0) / max, gpu ? Theme.Gpu : Theme.Cpu, 110);
            bar.HorizontalAlignment = HorizontalAlignment.Right;
            bar.ToolTip = gpu ? "Payı çoğunlukla ekran kartından" : "Payı çoğunlukla işlemciden";
            Grid.SetColumn(bar, 2);
            row.Children.Add(bar);
            Culprits.Children.Add(row);
        }
        if (culprits.Count > 0)
        {
            var lg = Ui.Legend(("işlemci ağırlıklı", Theme.Cpu), ("ekran kartı ağırlıklı", Theme.Gpu));
            lg.Margin = new Thickness(44, 2, 0, 4);
            Culprits.Children.Add(lg);
        }
        Hints.Children.Clear();
        foreach (var h in hints)
        {
            var g = new Grid { Margin = new Thickness(0, 8, 0, 0) };
            g.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });
            g.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
            var ic = Ui.Icon(SymbolRegular.Info16, 16, "AccentTextFillColorPrimaryBrush");
            ic.VerticalAlignment = VerticalAlignment.Top;
            ic.Margin = new Thickness(8, 1, 12, 0);
            g.Children.Add(ic);
            var t = Ui.Text(h, "Body", 13);
            Grid.SetColumn(t, 1);
            g.Children.Add(t);
            Hints.Children.Add(g);
        }
    }

    // ------------------------------------------------------------------ top apps
    private void RenderTops(JsonNode d)
    {
        var key = (d["top_cpu"]?.ToJsonString() ?? "") + (d["top_gpu"]?.ToJsonString() ?? "") + (d["top_mem"]?.ToJsonString() ?? "") + Theme.IsDark;
        if (key == _topKey) return;
        _topKey = key;
        var cpu = d.A("top_cpu").Where(a => (a.D("cpu") ?? 0) > 0).ToList();
        double mx = Math.Max(1, cpu.Select(a => a.D("cpu") ?? 0).DefaultIfEmpty(0).Max());
        TopCpu.Content = Ui.Table(new[] { "*", "Auto", "56", "Auto" }, new[] { "Uygulama", "İşlemci", "", "Bellek" },
            cpu.Select(a => new UIElement[]
            {
                Ui.Cell(a.S("n")), Ui.Cell(Fmt.Pct1(a.D("cpu"))), Ui.BarCell((a.D("cpu") ?? 0) / mx, Theme.Cpu, 50),
                Ui.Cell(Fmt.F0(a.D("mem")) + " MB", secondary: true),
            }), new[] { false, true, false, true }, rowPad: 6, empty: "Ölçülüyor…");

        var eng = new Dictionary<string, string> { ["3D"] = "çizim/3B", ["VideoDecode"] = "video çözme", ["VideoEncode"] = "video kodlama", ["Copy"] = "kopyalama", ["Compute"] = "hesaplama" };
        var gpu = d.A("top_gpu").ToList();
        TopGpu.Content = Ui.Table(new[] { "*", "Auto", "Auto", "Auto" }, new[] { "Uygulama", "Kart", "Yük", "İş" },
            gpu.Select(a => new UIElement[]
            {
                Ui.Cell(a.S("n")), Ui.Cell(a.S("ga") == "AMD" ? "AMD 610M" : a.S("ga"), secondary: true), Ui.Cell(Fmt.Pct1(a.D("gpu"))),
                Ui.Cell(eng.TryGetValue(a.S("ge") ?? "", out var e) ? e : a.S("ge"), secondary: true),
            }), new[] { false, false, true, false }, rowPad: 6, empty: "Şu an ekran kartını kullanan uygulama yok.");

        var mem = d.A("top_mem").ToList();
        double mm = Math.Max(1, mem.Select(a => a.D("mem") ?? 0).DefaultIfEmpty(0).Max());
        TopMem.Content = Ui.Table(new[] { "*", "56", "Auto" }, new[] { "Uygulama", "", "Bellek" },
            mem.Select(a => new UIElement[]
            {
                Ui.Cell(a.S("n")), Ui.BarCell((a.D("mem") ?? 0) / mm, Theme.Mem, 50), Ui.Cell(Fmt.F1((a.D("mem") ?? 0) / 1024) + " GB"),
            }), new[] { false, false, true }, rowPad: 6);
    }

    // ------------------------------------------------------------------ system facts
    private void RenderSystem(JsonNode d, JsonNode s)
    {
        var st = d["static"];
        var adapters = string.Join(" + ", st.A("adapters").Select(a => a.S("name")));
        var ovl = new Dictionary<string, string> { ["verimli"] = "En iyi güç verimliliği", ["dengeli"] = "Dengeli", ["performans"] = "En iyi performans" };
        static string Dst(double? x) => x switch { 0 => "açık (D0)", 3 => "uykuda (D3)", null => "?", _ => "D" + x };
        var up = s.D("uptime_s");
        var left = new List<(string, string?)>
        {
            ("İşlemci", st.S("cpu_name")),
            ("Ekran kartları", adapters),
            ("Ekran", (s.D("hz") is double hz ? Fmt.F0(hz) + " Hz" : Fmt.Dash) + (s.D("dgpu_display") == 1 ? " · NVIDIA sürüyor" : "")),
            ("Güç planı", s.S("plan") ?? Fmt.Dash),
            ("Windows güç modu", s.S("overlay") is string o ? (ovl.TryGetValue(o, out var on) ? on : o) : Fmt.Dash),
            ("Enerji tasarrufu", s.D("energy_saver") switch { 1 => "Açık", 0 => "Kapalı", _ => Fmt.Dash }),
            ("Açık kalma süresi", up is null ? Fmt.Dash : Fmt.Dur(up / 3600)),
        };
        var right = new List<(string, string?)>
        {
            ("NVIDIA kartı", Dst(s.D("nv_dstate")) + ((s.D("nv_util") ?? 0) > 0 ? $" · yük {Fmt.Pct1(s.D("nv_util"))}" : "")),
            ("AMD 610M", Dst(s.D("amd_dstate")) + ((s.D("amd_util") ?? 0) > 0 ? $" · yük {Fmt.Pct1(s.D("amd_util"))}" : "")),
            ("Pil voltajı", s.D("voltage_mv") is double mv ? Fmt.F2(mv / 1000) + " V" : Fmt.Dash),
            ("Disk", $"okuma {Fmt.Rate(s.D("disk_r_bps"))} · yazma {Fmt.Rate(s.D("disk_w_bps"))}"),
            ("Ağ", $"↓ {Fmt.Rate(s.D("net_rx_bps"))} · ↑ {Fmt.Rate(s.D("net_tx_bps"))}"),
        };
        if (s.D("meter_w") is double mw) right.Add(("ACPI güç ölçer", Fmt.F1(mw) + " W"));
        var key = string.Join("|", left.Concat(right).Select(x => x.Item2));
        if (key == _sysKey) return;
        _sysKey = key;
        SysLeft.Content = Ui.KeyValues(left, 140);
        SysRight.Content = Ui.KeyValues(right, 120);
    }

    // ------------------------------------------------------------------ pil modu
    private async Task LoadPilAsync()
    {
        if (_pilBusy) return;
        _pilAt = DateTime.Now;
        JsonNode? p;
        try { p = await Api.GetAsync("api/pil"); }
        catch { return; }
        if (p.B("var") != true)
        {
            PilCard.Visibility = Visibility.Collapsed;
            return;
        }
        PilCard.Visibility = Visibility.Visible;
        if (p.B("ok") != true)
        {
            PilState.Content = Ui.KeyValues(new (string, string?)[] { ("Durum", "okunamadı: " + p.S("hata")) }, 100);
            return;
        }
        var u = p["durum"];
        var mod = u?.S("mod");
        ModTasarruf.IsChecked = mod == "tasarruf";
        ModGuc.IsChecked = mod == "guc";
        ModOto.IsChecked = mod == "otomatik";
        var kaynak = u.S("kaynak");
        var dg = u.B("dgpu_direkt");
        PilState.Content = Ui.KeyValues(new (string, string?)[]
        {
            ("Şu anki mod", mod switch { "tasarruf" => "Tasarruf", "guc" => "Güç lazım", "otomatik" => "Otomatik", _ => mod }),
            ("Kaynak", kaynak == "pil" ? "Pil" : kaynak is "fis" or "priz" ? "Prizde" : kaynak),
            ("Enerji tasarrufu", u.B("enerji_tasarrufu") switch { true => "Açık (işlemci yavaş, serin)", false => "Kapalı (işlemci tam hızda)", _ => null }),
            ("Güç planı", u.S("plan")),
            ("Ekran", u.D("hz") is double hz ? Fmt.F0(hz) + " Hz" : null),
            ("Ekran kartı", dg == true ? "NVIDIA (Optimus kapalı)" : dg == false ? "Hibrit (Optimus açık)" : null),
        }, 110, 6);
        PilNotes.Children.Clear();
        foreach (var n in u.A("uyarilar"))
        {
            var g = new Grid { Margin = new Thickness(0, 6, 0, 0) };
            g.ColumnDefinitions.Add(new ColumnDefinition { Width = GridLength.Auto });
            g.ColumnDefinitions.Add(new ColumnDefinition { Width = new GridLength(1, GridUnitType.Star) });
            var ic = Ui.Icon(SymbolRegular.Info16, 14);
            ic.VerticalAlignment = VerticalAlignment.Top;
            ic.Margin = new Thickness(0, 1, 8, 0);
            g.Children.Add(ic);
            var t = Ui.Caption(n.GetValue<string>());
            Grid.SetColumn(t, 1);
            g.Children.Add(t);
            PilNotes.Children.Add(g);
        }
    }

    private async void Mod_Click(object sender, RoutedEventArgs e)
    {
        if (sender is not RadioButton rb || rb.Tag is not string mod || _pilBusy) return;
        _pilBusy = true;
        foreach (var b in new[] { ModTasarruf, ModGuc, ModOto }) b.IsEnabled = false;
        PilBusy.Visibility = Visibility.Visible;
        // created only while busy: an indeterminate ring animates even when collapsed
        BusyRingHost.Content = new ProgressRing { IsIndeterminate = true, Width = 16, Height = 16 };
        PilResult.IsOpen = false;
        try
        {
            var r = await Api.PostAsync("api/pil/mod", new { mod }, TimeSpan.FromSeconds(75));
            bool ok = r.B("ok") == true;
            var outText = (r.S("cikti") ?? r.S("hata") ?? "").Trim();
            if (outText.Length > 220) outText = outText[..220] + "…";
            PilResult.Severity = ok ? InfoBarSeverity.Success : InfoBarSeverity.Error;
            PilResult.Title = ok ? "Uygulandı" : "Olmadı";
            PilResult.Message = outText;
        }
        catch (Exception ex)
        {
            PilResult.Severity = InfoBarSeverity.Error;
            PilResult.Title = "Olmadı";
            PilResult.Message = ex is TaskCanceledException ? "Yanıt gelmedi (zaman aşımı)." : ex.Message;
        }
        PilResult.IsOpen = true;
        PilBusy.Visibility = Visibility.Collapsed;
        BusyRingHost.Content = null;
        foreach (var b in new[] { ModTasarruf, ModGuc, ModOto }) b.IsEnabled = true;
        _pilBusy = false;
        await LoadPilAsync();
    }

    /// <summary>For screenshots: make sure the pil card is loaded.</summary>
    protected override Task LoadAsync() => LoadPilAsync();
}
