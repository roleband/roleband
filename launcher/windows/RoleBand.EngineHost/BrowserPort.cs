using System.Text;
using System.Text.Json;
using System.Text.RegularExpressions;

namespace RoleBand.EngineHost;

public static class BrowserPort
{
    private static readonly JsonDocument Policy = JsonDocument.Parse(
        typeof(BrowserPort).Assembly.GetManifestResourceStream("RoleBand.BrowserPorts")
        ?? throw new IOException("Browser port policy is missing."));
    /// <summary>The port a copy's first use searches from. The Microsoft Store copy has its own, outside the GitHub copy's
    /// search, so both can start at login without either finding the other on its port.</summary>
    public static int Preferred(bool store) => Policy.RootElement.GetProperty(store ? "store_preferred" : "preferred").GetInt32();
    public static int SearchSpan => Policy.RootElement.GetProperty("search_span").GetInt32();
    public static int Minimum => Policy.RootElement.GetProperty("minimum").GetInt32();
    public static int Maximum => Policy.RootElement.GetProperty("maximum").GetInt32();
    public static bool Usable(int port) => port >= Minimum && port <= Maximum
        && !Policy.RootElement.GetProperty("blocked").EnumerateArray().Any(item => item.GetInt32() == port);
}

/// <summary>The engine's answer to a move it did not make. Busy: the port was in use, with a free one after it if one was
/// found. Otherwise the move failed: at once, when the engine could not begin it or another move was not yet proven, or
/// after the new port was not proven and accepted in time and the engine returned to the port it serves.</summary>
public sealed record PortRefusal(string Request, int Port, int? Suggested, bool Busy);

public sealed record BrowserPortState(string Marker, string WorkspaceId, int? Selected, string? AttemptId, int? Candidate,
                                      string? Phase, int? Blocked, int? Suggested, bool Ready, PortRefusal? Refused = null)
{
    public bool Conflict => Blocked is not null;

    /// <summary>The engine serves its selection, with no adoption or move under way.</summary>
    public bool Settled => !Conflict && Phase is "committed" or "acknowledged" && Selected == Candidate;

    public static BrowserPortState? Read(JsonElement health, string marker, int endpointPort)
    {
        if (!health.TryGetProperty("browser_port", out var value) || value.ValueKind == JsonValueKind.Null) return null;
        string? Text(string name) => value.GetProperty(name).ValueKind == JsonValueKind.Null ? null : value.GetProperty(name).GetString();
        int? Port(string name)
        {
            var item = value.GetProperty(name);
            return item.ValueKind == JsonValueKind.Null ? null : Checked(item.GetInt32());
        }
        static int Checked(int port) => BrowserPort.Usable(port) ? port : throw new IOException("The engine named an unusable browser port.");
        PortRefusal? refused = null;
        if (value.TryGetProperty("refused", out var refusal) && refusal.ValueKind != JsonValueKind.Null)
        {
            var reason = refusal.GetProperty("reason").GetString();
            var suggested = refusal.GetProperty("suggested");
            refused = new PortRefusal(refusal.GetProperty("request").GetString() ?? "", Checked(refusal.GetProperty("port").GetInt32()),
                suggested.ValueKind == JsonValueKind.Null ? null : Checked(suggested.GetInt32()), reason == "busy");
            if (!Regex.IsMatch(refused.Request, @"\A[0-9a-f]{32}\z") || reason is not ("busy" or "failed"))
                throw new IOException("The engine's port refusal does not match this session.");
        }
        var state = new BrowserPortState(Text("marker")!, Text("workspace_id")!, Port("selected"), Text("attempt_id"),
            Port("candidate"), Text("phase"), Port("blocked"), Port("suggested"), value.GetProperty("ready").GetBoolean(), refused);
        if (value.GetProperty("format").GetInt32() != 1 || state.Marker != marker
            || !Regex.IsMatch(state.WorkspaceId ?? "", @"\Aws_[0-9a-f]{32}\z")
            || (state.Conflict
                ? state.Candidate is not null || state.AttemptId is not null || state.Phase is not null || state.Ready
                : state.Candidate is null || !Regex.IsMatch(state.AttemptId ?? "", @"\A[0-9a-f]{32}\z")
                    || state.Phase is not ("bound" or "published" or "committed" or "acknowledged") || state.Suggested is not null)
            || state.Ready && state.Candidate != endpointPort
            || state.Phase is "committed" or "acknowledged" && state.Selected != state.Candidate)
            throw new IOException("The engine's port adoption does not match this session.");
        return state;
    }

    /// <summary>Asks the serving engine to move to <paramref name="port"/>; its answer names <paramref name="request"/>.</summary>
    public string MoveCommand(int port, string request)
    {
        using var buffer = new MemoryStream();
        using (var writer = new Utf8JsonWriter(buffer))
        {
            writer.WriteStartObject();
            writer.WriteString("command", "move-port");
            writer.WriteString("marker", Marker);
            writer.WriteNumber("port", port);
            writer.WriteString("request", request);
            writer.WriteEndObject();
        }
        return Encoding.UTF8.GetString(buffer.ToArray());
    }

    public string Command(string command, int? port = null)
    {
        using var buffer = new MemoryStream();
        using (var writer = new Utf8JsonWriter(buffer))
        {
            writer.WriteStartObject();
            writer.WriteString("command", command);
            writer.WriteString("marker", Marker);
            if (port is { } choice) writer.WriteNumber("port", choice);
            else
            {
                writer.WriteString("workspace_id", WorkspaceId);
                writer.WriteString("attempt_id", AttemptId);
                writer.WriteNumber("candidate", Candidate ?? throw new IOException("No candidate port is ready."));
                writer.WriteBoolean("ready", Ready);
            }
            writer.WriteEndObject();
        }
        return Encoding.UTF8.GetString(buffer.ToArray());
    }
}
