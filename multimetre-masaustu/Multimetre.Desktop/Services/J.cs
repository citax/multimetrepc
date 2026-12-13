using System.Text.Json.Nodes;

namespace Multimetre.Desktop.Services;

/// <summary>Null-tolerant readers for the collector's JSON (fields may be missing or null).</summary>
public static class J
{
    public static double? D(this JsonNode? n, string key)
    {
        var v = n?[key];
        if (v is JsonValue jv)
        {
            if (jv.TryGetValue<double>(out var d)) return d;
            if (jv.TryGetValue<long>(out var l)) return l;
            if (jv.TryGetValue<bool>(out var b)) return b ? 1 : 0;
        }
        return null;
    }

    public static string? S(this JsonNode? n, string key)
    {
        var v = n?[key];
        if (v is JsonValue jv)
        {
            if (jv.TryGetValue<string>(out var s)) return s;
            return jv.ToJsonString();
        }
        return null;
    }

    public static bool? B(this JsonNode? n, string key)
    {
        var v = n?[key];
        if (v is JsonValue jv)
        {
            if (jv.TryGetValue<bool>(out var b)) return b;
            if (jv.TryGetValue<double>(out var d)) return d != 0;
        }
        return null;
    }

    public static IEnumerable<JsonNode> A(this JsonNode? n, string key)
    {
        if (n?[key] is JsonArray arr)
            foreach (var x in arr)
                if (x is not null) yield return x;
    }

    public static IEnumerable<JsonNode> Items(this JsonNode? n)
    {
        if (n is JsonArray arr)
            foreach (var x in arr)
                if (x is not null) yield return x;
    }
}
