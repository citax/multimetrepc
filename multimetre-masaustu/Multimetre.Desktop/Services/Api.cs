using System.Diagnostics;
using System.IO;
using System.Net.Http;
using System.Text;
using System.Text.Json.Nodes;

namespace Multimetre.Desktop.Services;

/// <summary>Talks to the Python collector's local JSON API (127.0.0.1 only).</summary>
public static class Api
{
    public static string BaseUrl { get; set; } = "http://127.0.0.1:47800/";

    private static readonly HttpClient Http = new(new SocketsHttpHandler
    {
        UseProxy = false,
        PooledConnectionLifetime = TimeSpan.FromMinutes(5),
        ConnectTimeout = TimeSpan.FromSeconds(2),
    })
    { Timeout = TimeSpan.FromSeconds(8) };

    public static async Task<JsonNode?> GetAsync(string path, CancellationToken ct = default)
    {
        using var r = await Http.GetAsync(BaseUrl + path.TrimStart('/'), ct).ConfigureAwait(false);
        r.EnsureSuccessStatusCode();
        var s = await r.Content.ReadAsStringAsync(ct).ConfigureAwait(false);
        return JsonNode.Parse(s);
    }

    /// <summary>POSTs need the X-Multimetre header (the server's CSRF guard).</summary>
    public static async Task<JsonNode?> PostAsync(string path, object body, TimeSpan? timeout = null)
    {
        using var req = new HttpRequestMessage(HttpMethod.Post, BaseUrl + path.TrimStart('/'));
        req.Headers.Add("X-Multimetre", "1");
        req.Content = new StringContent(System.Text.Json.JsonSerializer.Serialize(body), Encoding.UTF8, "application/json");
        using var cts = new CancellationTokenSource(timeout ?? TimeSpan.FromSeconds(8));
        using var r = await Http.SendAsync(req, cts.Token).ConfigureAwait(false);
        r.EnsureSuccessStatusCode();
        return JsonNode.Parse(await r.Content.ReadAsStringAsync().ConfigureAwait(false));
    }

    public static async Task<bool> PingAsync()
    {
        try
        {
            var n = await GetAsync("api/ping").ConfigureAwait(false);
            return n.B("multimetre") == true;
        }
        catch
        {
            return false;
        }
    }

    /// <summary>Written by kur.ps1: where pythonw.exe and multimetre.py are ("pythonw", "betik").</summary>
    private static string LaunchFile => Path.Combine(
        Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "Multimetre", "baslat.json");

    /// <summary>Starts the background collector (pythonw multimetre.py --arka-plan), no admin needed.
    /// The collector is single-instance, so starting it twice is harmless.
    /// False when the install record is missing or points to files that are gone.</summary>
    public static bool StartCollector()
    {
        try
        {
            var n = JsonNode.Parse(File.ReadAllText(LaunchFile));
            string? pythonw = n.S("pythonw"), script = n.S("betik");
            if (!File.Exists(pythonw) || !File.Exists(script)) return false;
            var psi = new ProcessStartInfo(pythonw!)
            {
                CreateNoWindow = true,
                UseShellExecute = false,
                WorkingDirectory = Path.GetDirectoryName(script)!,
            };
            psi.ArgumentList.Add(script!);
            psi.ArgumentList.Add("--arka-plan");
            using var p = Process.Start(psi);
            return p is not null;
        }
        catch
        {
            return false;
        }
    }
}
