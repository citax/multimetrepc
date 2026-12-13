using System.Text.Json.Nodes;
using System.Windows.Threading;

namespace Multimetre.Desktop.Services;

/// <summary>
/// Polls /api/now while the window is visible, keeps ~10 minutes of values per
/// metric for the sparklines, and tells the UI when the collector is unreachable.
/// </summary>
public sealed class LiveState
{
    public static LiveState I { get; } = new();

    public const double SparkSpanS = 600;
    public JsonNode? Now { get; private set; }
    public JsonNode? Config { get; private set; }
    public Thresholds Limits { get; private set; } = new();
    public bool Offline { get; private set; }
    public bool HasData => Now is not null;
    public DateTime LastOk { get; private set; }

    public event Action? NowUpdated;
    public event Action? OfflineChanged;

    private readonly DispatcherTimer _timer = new(DispatcherPriority.Background) { Interval = TimeSpan.FromSeconds(2.5) };
    private readonly Dictionary<string, SortedList<double, double>> _series = new();
    private bool _busy;
    private DateTime _configAt = DateTime.MinValue;
    private static readonly string[] Keys = { "cpu_temp", "gpu_temp", "draw_w", "cpu_pct", "gpu_w", "cpu_pkg_w", "mem_pct", "nv_util", "batt_pct" };

    private LiveState()
    {
        _timer.Tick += async (_, _) => await PollAsync();
    }

    public bool Running => _timer.IsEnabled;

    /// <summary>Polling runs only while the window is on screen (battery!).</summary>
    public void SetActive(bool on)
    {
        if (on && !_timer.IsEnabled)
        {
            _timer.Start();
            _ = PollAsync();
        }
        else if (!on && _timer.IsEnabled)
        {
            _timer.Stop();
        }
    }

    public IReadOnlyList<(double ts, double v)> Series(string key)
    {
        if (!_series.TryGetValue(key, out var s) || s.Count == 0) return Array.Empty<(double, double)>();
        return s.Select(kv => (kv.Key, kv.Value)).ToList();
    }

    public async Task PollAsync()
    {
        if (_busy) return;
        _busy = true;
        try
        {
            if (Config is null || DateTime.Now - _configAt > TimeSpan.FromMinutes(5))
            {
                try
                {
                    var st = await Api.GetAsync("api/status");
                    Config = st?["config"];
                    Limits = Thresholds.From(Config);
                    _configAt = DateTime.Now;
                }
                catch { /* /api/now below decides offline */ }
            }
            var now = await Api.GetAsync("api/now");
            Now = now;
            LastOk = DateTime.Now;
            Absorb(now);
            SetOffline(false);
            NowUpdated?.Invoke();
        }
        catch
        {
            SetOffline(true);
        }
        finally
        {
            _busy = false;
        }
    }

    private void SetOffline(bool off)
    {
        if (Offline == off) return;
        Offline = off;
        OfflineChanged?.Invoke();
    }

    private void Absorb(JsonNode? now)
    {
        foreach (var r in now.A("recent")) Add(r);
        if (now?["sample"] is JsonNode s) Add(s);
        double newest = 0;
        foreach (var s2 in _series.Values) if (s2.Count > 0) newest = Math.Max(newest, s2.Keys[^1]);
        foreach (var s2 in _series.Values)
            while (s2.Count > 0 && s2.Keys[0] < newest - SparkSpanS) s2.RemoveAt(0);
    }

    private void Add(JsonNode r)
    {
        var ts = r.D("ts");
        if (ts is null) return;
        foreach (var k in Keys)
        {
            var v = r.D(k);
            if (v is null) continue;
            if (!_series.TryGetValue(k, out var s)) _series[k] = s = new SortedList<double, double>();
            s[ts.Value] = v.Value;
        }
    }
}
