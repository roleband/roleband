namespace RoleBand.EngineHost;

/// <summary>A move the person asked for that the engine has not answered yet. <paramref name="Since"/> is on
/// <see cref="EngineSession.AwakeSeconds"/>, the clock the move's grace runs on.</summary>
public sealed record PortMove(string Marker, string Request, int Port, double Since);

public enum PortMoveOutcome { Waiting, Moved, Busy, Failed }

/// <summary>What the Settings port card shows: the port Radar opens at, whether it can change now, and whether a move is
/// under way.</summary>
public sealed record PortCard(int Port, bool CanChange, bool Moving, bool OffersPreferred);

/// <summary>The port card of Settings: the port a serving engine opens Radar at, and the person's move to another.</summary>
public static class PortSetting
{
    /// <summary>The card, once the engine serves a committed port; none while it waits for a port another program holds or
    /// before its first port is accepted. It offers a way back to <paramref name="preferred"/>, the copy's own default port,
    /// while the engine serves another.</summary>
    public static PortCard? Card(EngineSnapshot engine, PortMove? pending, int preferred)
    {
        if (engine.Port is not { Conflict: false, Selected: { } selected } port) return null;
        if (!port.Settled && pending is null) return null;
        var canChange = engine.State == EngineState.Ready && port.Settled && pending is null;
        return new PortCard(selected, canChange, pending is not null, canChange && selected != preferred);
    }

    /// <summary>Where <paramref name="move"/> stands: moved once the engine serves the new port; busy or failed as the engine
    /// answered that request; failed when the engine that was asked is gone or the move outlasted its grace.</summary>
    public static PortMoveOutcome Outcome(EngineSnapshot engine, PortMove move, double now, out int? suggested)
    {
        suggested = null;
        var port = engine.Port;
        // A port state of another engine session, or none, belongs to an engine started after the one that was asked.
        if (port is null || port.Marker != move.Marker) return PortMoveOutcome.Failed;
        if (port.Refused is { } refusal && refusal.Request == move.Request)
        {
            suggested = refusal.Suggested;
            return refusal.Busy ? PortMoveOutcome.Busy : PortMoveOutcome.Failed;
        }
        if (port.Settled && port.Selected == move.Port) return PortMoveOutcome.Moved;
        if (engine.State is EngineState.Stopped or EngineState.Stopping or EngineState.Attention or EngineState.Recovering
            || now - move.Since > EngineSession.MoveGrace.TotalSeconds)
            return PortMoveOutcome.Failed;
        return PortMoveOutcome.Waiting;
    }
}
