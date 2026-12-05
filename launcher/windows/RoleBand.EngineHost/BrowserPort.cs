using System.Text;
using System.Text.Json;
using System.Text.RegularExpressions;

namespace RoleBand.EngineHost;

public static class BrowserPort
{
    private static readonly JsonDocument Policy = JsonDocument.Parse(
        typeof(BrowserPort).Assembly.GetManifestResourceStream("RoleBand.BrowserPorts")
        ?? throw new IOException("Browser port policy is missing."));
    public static int Preferred => Policy.RootElement.GetProperty("preferred").GetInt32();
    public static bool Usable(int port) => port >= Policy.RootElement.GetProperty("minimum").GetInt32()
        && port <= Policy.RootElement.GetProperty("maximum").GetInt32()
        && !Policy.RootElement.GetProperty("blocked").EnumerateArray().Any(item => item.GetInt32() == port);
}

public sealed record BrowserPortState(string Marker, string WorkspaceId, int? Selected, string? AttemptId, int? Candidate,
                                      string? Phase, int? Blocked, int? Suggested, bool Ready)
{
    public bool Conflict => Blocked is not null;

    public static BrowserPortState? Read(JsonElement health, string marker, int endpointPort)
    {
        if (!health.TryGetProperty("browser_port", out var value) || value.ValueKind == JsonValueKind.Null) return null;
        string? Text(string name) => value.GetProperty(name).ValueKind == JsonValueKind.Null ? null : value.GetProperty(name).GetString();
        int? Port(string name)
        {
            var item = value.GetProperty(name);
            if (item.ValueKind == JsonValueKind.Null) return null;
            var port = item.GetInt32();
            return BrowserPort.Usable(port) ? port : throw new IOException("The engine named an unusable browser port.");
        }
        var state = new BrowserPortState(Text("marker")!, Text("workspace_id")!, Port("selected"), Text("attempt_id"),
            Port("candidate"), Text("phase"), Port("blocked"), Port("suggested"), value.GetProperty("ready").GetBoolean());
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
