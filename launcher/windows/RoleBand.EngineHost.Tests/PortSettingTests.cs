using Microsoft.VisualStudio.TestTools.UnitTesting;

namespace RoleBand.EngineHost.Tests;

[TestClass]
public sealed class PortSettingTests
{
    private static readonly string Marker = new('a', 32), Request = new('e', 32), Workspace = "ws_" + new string('b', 32);

    private static BrowserPortState Serving(int port, PortRefusal? refused = null, string? marker = null) =>
        new(marker ?? Marker, Workspace, port, new string('c', 32), port, "acknowledged", null, null, true, refused);

    /// <summary>An engine proving a new port while it still has the old one selected.</summary>
    private static BrowserPortState Adopting(int? selected, int candidate) =>
        new(Marker, Workspace, selected, new string('d', 32), candidate, "published", null, null, true);

    private static EngineSnapshot Ready(BrowserPortState? port) => new(EngineState.Ready, Port: port);

    private static readonly int GitHub = BrowserPort.Preferred(store: false), Store = BrowserPort.Preferred(store: true);

    [TestMethod]
    public void TheCardShowsTheServedPortAndOffersAChangeOnlyWhileTheEngineServesIt()
    {
        Assert.AreEqual(new PortCard(8020, true, false, true), PortSetting.Card(Ready(Serving(8020)), null, GitHub));
        Assert.AreEqual(new PortCard(GitHub, true, false, false), PortSetting.Card(Ready(Serving(GitHub)), null, GitHub),
            "the default port offers no way back to itself");
        Assert.AreEqual(new PortCard(8020, false, false, false),
            PortSetting.Card(new EngineSnapshot(EngineState.Stopped, Port: Serving(8020)), null, GitHub));
        var asked = new PortMove(Marker, Request, 8030, 0);
        Assert.AreEqual(new PortCard(8020, false, true, false), PortSetting.Card(Ready(Serving(8020)), asked, GitHub),
            "while the engine has not answered, the port it serves stays shown and cannot change again");
        Assert.AreEqual(new PortCard(8020, false, true, false),
            PortSetting.Card(new EngineSnapshot(EngineState.Preparing, Port: Adopting(8020, 8030)), asked, GitHub));
    }

    [TestMethod]
    public void EachCopyOffersAWayBackToItsOwnDefaultPort()
    {
        Assert.AreEqual(new PortCard(Store, true, false, false), PortSetting.Card(Ready(Serving(Store)), null, Store),
            "the Store copy on its own default port offers no way back");
        Assert.AreEqual(new PortCard(GitHub, true, false, true), PortSetting.Card(Ready(Serving(GitHub)), null, Store),
            "the Store copy on the GitHub copy's port offers its own back, not that one");
        Assert.AreEqual(new PortCard(Store, true, false, true), PortSetting.Card(Ready(Serving(Store)), null, GitHub));
    }

    [TestMethod]
    public void NoCardShowsBeforeTheFirstPortIsAcceptedOrWhileAnotherProgramHoldsIt()
    {
        Assert.IsNull(PortSetting.Card(Ready(null), null, GitHub));
        Assert.IsNull(PortSetting.Card(new EngineSnapshot(EngineState.Preparing, Port: Adopting(null, 8020)), null, GitHub));
        Assert.IsNull(PortSetting.Card(new EngineSnapshot(EngineState.Preparing, Port: Adopting(8010, 8020)), null, GitHub),
            "a startup that adopts a chosen port is not a move the card follows");
        var conflict = new BrowserPortState(Marker, Workspace, 8010, null, null, null, 8010, 8011, false);
        Assert.IsNull(PortSetting.Card(new EngineSnapshot(EngineState.Preparing, Port: conflict), null, GitHub));
    }

    [TestMethod]
    public void AMoveIsAnsweredByItsOwnRequestOrByTheEngineServingTheNewPort()
    {
        var asked = new PortMove(Marker, Request, 8030, 100);
        Assert.AreEqual(PortMoveOutcome.Waiting, PortSetting.Outcome(Ready(Serving(8020)), asked, 101, out _));
        Assert.AreEqual(PortMoveOutcome.Waiting,
            PortSetting.Outcome(Ready(Serving(8020, new PortRefusal(new string('f', 32), 8030, 8031, true))), asked, 101, out _),
            "an answer to an earlier request is not this one's");
        Assert.AreEqual(PortMoveOutcome.Waiting,
            PortSetting.Outcome(new EngineSnapshot(EngineState.Preparing, Port: Adopting(8020, 8030)), asked, 101, out _));
        Assert.AreEqual(PortMoveOutcome.Moved, PortSetting.Outcome(Ready(Serving(8030)), asked, 101, out _));
        Assert.AreEqual(PortMoveOutcome.Busy,
            PortSetting.Outcome(Ready(Serving(8020, new PortRefusal(Request, 8030, 8031, true))), asked, 101, out var suggested));
        Assert.AreEqual(8031, suggested);
        Assert.AreEqual(PortMoveOutcome.Failed,
            PortSetting.Outcome(Ready(Serving(8020, new PortRefusal(Request, 8030, null, false))), asked, 101, out suggested));
        Assert.IsNull(suggested);
    }

    [TestMethod]
    public void AMoveWhoseEngineIsGoneOrThatOutlastsItsGraceFailed()
    {
        var asked = new PortMove(Marker, Request, 8030, 100);
        Assert.AreEqual(PortMoveOutcome.Failed, PortSetting.Outcome(Ready(Serving(8020, marker: new string('9', 32))), asked, 101, out _),
            "an engine started after the one asked never heard the request");
        Assert.AreEqual(PortMoveOutcome.Failed, PortSetting.Outcome(new EngineSnapshot(EngineState.Recovering), asked, 101, out _));
        Assert.AreEqual(PortMoveOutcome.Failed,
            PortSetting.Outcome(new EngineSnapshot(EngineState.Attention, Port: Serving(8020)), asked, 101, out _));
        var grace = EngineSession.MoveGrace.TotalSeconds;
        Assert.AreEqual(PortMoveOutcome.Waiting, PortSetting.Outcome(Ready(Serving(8020)), asked, 100 + grace - 1, out _));
        Assert.AreEqual(PortMoveOutcome.Failed, PortSetting.Outcome(Ready(Serving(8020)), asked, 100 + grace + 1, out _));
    }
}
