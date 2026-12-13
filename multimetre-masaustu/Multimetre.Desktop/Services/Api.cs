using System.Diagnostics;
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

    /// <summary>Starts the background collector through its scheduled task (no admin needed).</summary>
    public static bool StartCollector()
    {
        try
        {
            var psi = new ProcessStartInfo("schtasks.exe", "/run /tn Multimetre")
            {
                CreateNoWindow = true,
                UseShellExecute = false,
                WindowStyle = ProcessWindowStyle.Hidden,
            };
            using var p = Process.Start(psi);
            p?.WaitForExit(10000);
            return p?.ExitCode == 0;
        }
        catch
        {
            return false;
        }
    }
}
