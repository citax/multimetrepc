using System.Globalization;

namespace Multimetre.Desktop.Services;

/// <summary>Turkish number / time formatting used everywhere in the UI.</summary>
public static class Fmt
{
    public static readonly CultureInfo Tr = CultureInfo.GetCultureInfo("tr-TR");
    public const string Dash = "–";

    public static string F0(double? v) => v is null ? Dash : v.Value.ToString("N0", Tr);
    public static string F1(double? v) => v is null ? Dash : v.Value.ToString("0.#", Tr);
    public static string F2(double? v) => v is null ? Dash : v.Value.ToString("0.##", Tr);

    /// <summary>Turkish percent: the sign comes first ("%45").</summary>
    public static string Pct(double? v) => v is null ? Dash : "%" + F0(v);
    public static string Pct1(double? v) => v is null ? Dash : "%" + F1(v);

    public static DateTime Local(double ts) => DateTimeOffset.FromUnixTimeMilliseconds((long)(ts * 1000)).LocalDateTime;

    public static string HhMm(double ts) => Local(ts).ToString("HH:mm", Tr);
    public static string HhMmSs(double ts) => Local(ts).ToString("HH:mm:ss", Tr);
    /// <summary>"13 Ara Paz 14:05"</summary>
    public static string Full(double ts) => Local(ts).ToString("d MMM ddd HH:mm", Tr);
    public static string FullYear(double ts) => Local(ts).ToString("d MMMM yyyy ddd, HH:mm", Tr);
    public static string DayMonth(double ts) => Local(ts).ToString("d MMM", Tr);

    /// <summary>Friendly relative time: "az önce", "5 dk önce", "3 sa önce", "dün", or the date.</summary>
    public static string Ago(double ts)
    {
        var d = DateTime.Now - Local(ts);
        if (d.TotalSeconds < 60) return "az önce";
        if (d.TotalMinutes < 60) return $"{(int)d.TotalMinutes} dk önce";
        if (d.TotalHours < 24) return $"{(int)d.TotalHours} sa önce";
        if (d.TotalDays < 2) return "dün";
        if (d.TotalDays < 60) return $"{(int)d.TotalDays} gün önce";
        return $"{(int)(d.TotalDays / 30)} ay önce";
    }

    /// <summary>Hours to "1 sa 25 dk" / "40 dk".</summary>
    public static string Dur(double? hours)
    {
        if (hours is null || double.IsNaN(hours.Value) || double.IsInfinity(hours.Value)) return Dash;
        var m = (int)Math.Round(hours.Value * 60);
        return m >= 60 ? $"{m / 60} sa {m % 60} dk" : $"{m} dk";
    }

    /// <summary>Hours to "1:25", for places too narrow for <see cref="Dur"/>.</summary>
    public static string DurShort(double hours)
    {
        var m = (int)Math.Round(hours * 60);
        return $"{m / 60}:{m % 60:00}";
    }

    public static string Rate(double? b)
    {
        if (b is null) return Dash;
        if (b >= 1048576) return F1(b / 1048576) + " MB/sn";
        if (b >= 1024) return F0(b / 1024) + " KB/sn";
        return F0(b) + " B/sn";
    }
}
