using System.Text.Json.Nodes;

namespace Multimetre.Desktop.Services;

public enum Level { None, Normal, Dikkat, Kritik }

/// <summary>
/// Tile status levels. "Kritik" uses the same limits the collector alerts on
/// (config.json); "Dikkat" is a step below so the tile warns before the toast does.
/// </summary>
public sealed class Thresholds
{
    public double CpuTempKritik = 90;     // cpu_temp_c
    public double CpuTempDikkat = 85;     // forensic_cpu_warm_c
    public double GpuTempKritik = 85;     // gpu_temp_c
    public double GpuTempDikkat = 78;     // gpu_temp_c - 7
    public double BattDrawDikkat = 35;    // batt_draw_w
    public double BattDrawKritik = 52.5;  // batt_draw_w * 1.5
    public double BattLow = 15;           // batt_low_pct
    public double CpuLoadDikkat = 80, CpuLoadKritik = 95;
    public double RamDikkat = 85, RamKritik = 95;

    public static Thresholds From(JsonNode? cfg)
    {
        var t = new Thresholds();
        if (cfg is null) return t;
        t.CpuTempKritik = cfg.D("cpu_temp_c") ?? t.CpuTempKritik;
        t.CpuTempDikkat = Math.Min(cfg.D("forensic_cpu_warm_c") ?? t.CpuTempKritik - 5, t.CpuTempKritik - 1);
        t.GpuTempKritik = cfg.D("gpu_temp_c") ?? t.GpuTempKritik;
        t.GpuTempDikkat = t.GpuTempKritik - 7;
        t.BattDrawDikkat = cfg.D("batt_draw_w") ?? t.BattDrawDikkat;
        t.BattDrawKritik = t.BattDrawDikkat * 1.5;
        t.BattLow = cfg.D("batt_low_pct") ?? t.BattLow;
        return t;
    }

    public static Level Grade(double? v, double dikkat, double kritik)
        => v is null ? Level.None : v >= kritik ? Level.Kritik : v >= dikkat ? Level.Dikkat : Level.Normal;

    public static Level Max(Level a, Level b) => (Level)Math.Max((int)a, (int)b);
}
