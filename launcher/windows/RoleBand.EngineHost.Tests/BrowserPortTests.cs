using System.Text.Json;
using System.Text.Json.Nodes;
using Microsoft.VisualStudio.TestTools.UnitTesting;

namespace RoleBand.EngineHost.Tests;

[TestClass]
public sealed class BrowserPortTests
{
    private const string Marker = "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa";
    private static JsonObject Frame() => new()
    {
        ["format"] = 1, ["marker"] = Marker, ["workspace_id"] = "ws_bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb",
        ["selected"] = null, ["attempt_id"] = "cccccccccccccccccccccccccccccccc", ["candidate"] = 8011,
        ["phase"] = "published", ["blocked"] = null, ["suggested"] = null, ["ready"] = true,
    };

    private static BrowserPortState Read(JsonObject frame)
    {
        using var health = JsonDocument.Parse(new JsonObject { ["browser_port"] = frame.DeepClone() }.ToJsonString());
        return BrowserPortState.Read(health.RootElement, Marker, 8011) ?? throw new AssertFailedException("Port state was lost.");
    }

    [TestMethod]
    public void AReadyProofNamesTheSessionWorkspaceAttemptAndActualPort()
    {
        var state = Read(Frame());
        using var command = JsonDocument.Parse(state.Command("accept-port"));
        var value = command.RootElement;
        Assert.AreEqual("accept-port", value.GetProperty("command").GetString());
        Assert.AreEqual(state.Marker, value.GetProperty("marker").GetString());
        Assert.AreEqual(state.WorkspaceId, value.GetProperty("workspace_id").GetString());
        Assert.AreEqual(state.AttemptId, value.GetProperty("attempt_id").GetString());
        Assert.AreEqual(8011, value.GetProperty("candidate").GetInt32());
        Assert.IsTrue(value.GetProperty("ready").GetBoolean());
    }

    [TestMethod]
    [DataRow("format", "2")]
    [DataRow("marker", "\"dddddddddddddddddddddddddddddddd\"")]
    [DataRow("workspace_id", "\"ws_short\"")]
    [DataRow("attempt_id", "null")]
    [DataRow("candidate", "8012")]
    [DataRow("candidate", "6000")]
    [DataRow("phase", "\"future\"")]
    [DataRow("blocked", "8010")]
    [DataRow("suggested", "8013")]
    [DataRow("phase", "\"committed\"")]
    public void InvalidOrForeignProofsCannotBeAccepted(string field, string json)
    {
        var frame = Frame();
        frame[field] = JsonNode.Parse(json);
        Assert.ThrowsExactly<IOException>(() => Read(frame));
    }

    [TestMethod]
    public void APortConflictOffersLocalizedRecoveryWithoutRestartingTheEngine()
    {
        var frame = Frame();
        frame["candidate"] = null;
        frame["attempt_id"] = null;
        frame["phase"] = null;
        frame["ready"] = false;
        frame["selected"] = 8010;
        frame["blocked"] = 8010;
        frame["suggested"] = 8011;
        var conflict = Read(frame);
        var snapshot = new EngineSnapshot(EngineState.Preparing, Port: conflict);
        Assert.IsFalse(TrayModel.For(snapshot).Busy);
        Assert.IsFalse(TrayModel.For(snapshot).CanOpenRadar);
        var problem = SettingsPanel.Problem(snapshot, false, false) ?? throw new AssertFailedException("No port controls.");
        Assert.IsFalse(problem.Restart);
        Assert.AreEqual(conflict, problem.Port);
        foreach (var language in new[] { "en", "es", "zh-Hans" })
        {
            var copy = new NativeCopy(language);
            var (title, message) = problem.Words(copy);
            StringAssert.Contains(title, "8010");
            StringAssert.Contains(message, "8011");
            var view = Companion.View(copy, snapshot, null, null, null, true, DateTimeOffset.UtcNow);
            Assert.IsFalse(view.Busy);
            Assert.IsTrue(view.Details);
            Assert.AreEqual(TrayBadge.Attention, view.Badge);
            Assert.AreEqual(title, view.Title);
            Assert.AreEqual(DefaultCommand.Settings, Companion.Default(snapshot, true));
            Assert.AreEqual(DefaultCommand.Settings, Companion.Default(snapshot, false));
            var menu = Companion.Menu(copy, snapshot, view, true);
            Assert.IsTrue(menu.Single(item => item.Command == MenuCommand.Settings).Default);
            Assert.IsFalse(menu.Any(item => item.Command == MenuCommand.Restart));
        }
        using var command = JsonDocument.Parse(conflict.Command("choose-port", 8012));
        Assert.AreEqual(8012, command.RootElement.GetProperty("port").GetInt32());
        Assert.AreEqual(Marker, command.RootElement.GetProperty("marker").GetString());
    }

    private static JsonObject Serving(int port = 8011)
    {
        var frame = Frame();
        frame["selected"] = port;
        frame["candidate"] = port;
        frame["phase"] = "acknowledged";
        return frame;
    }

    [TestMethod]
    public void TheEnginesAnswerToAMoveNamesItsRequestAndAnyFreePortAfterIt()
    {
        var frame = Serving();
        Assert.IsNull(Read(frame).Refused, "an engine that answers no move says nothing of one");
        Assert.IsTrue(Read(frame).Settled);
        frame["refused"] = null;
        Assert.IsNull(Read(frame).Refused);
        frame["refused"] = new JsonObject { ["request"] = new string('e', 32), ["port"] = 8020, ["suggested"] = 8021, ["reason"] = "busy" };
        Assert.AreEqual(new PortRefusal(new string('e', 32), 8020, 8021, true), Read(frame).Refused);
        frame["refused"] = new JsonObject { ["request"] = new string('e', 32), ["port"] = 8020, ["suggested"] = null, ["reason"] = "failed" };
        var failed = Read(frame);
        Assert.AreEqual(new PortRefusal(new string('e', 32), 8020, null, false), failed.Refused);
        Assert.IsTrue(failed.Settled, "a refused move leaves the engine serving its port");
    }

    [TestMethod]
    [DataRow("request", "\"short\"")]
    [DataRow("reason", "\"other\"")]
    [DataRow("port", "6000")]
    [DataRow("suggested", "10080")]
    public void AMalformedMoveAnswerIsRefused(string field, string json)
    {
        var frame = Serving();
        var refused = new JsonObject { ["request"] = new string('e', 32), ["port"] = 8020, ["suggested"] = 8021, ["reason"] = "busy" };
        refused[field] = JsonNode.Parse(json);
        frame["refused"] = refused;
        Assert.ThrowsExactly<IOException>(() => Read(frame));
    }

    [TestMethod]
    public void AMoveRequestNamesTheEngineSessionThePortAndTheRequestAlone()
    {
        using var command = JsonDocument.Parse(Read(Serving()).MoveCommand(8020, new string('e', 32)));
        var value = command.RootElement;
        Assert.AreEqual("move-port", value.GetProperty("command").GetString());
        Assert.AreEqual(Marker, value.GetProperty("marker").GetString());
        Assert.AreEqual(8020, value.GetProperty("port").GetInt32());
        Assert.AreEqual(new string('e', 32), value.GetProperty("request").GetString());
        Assert.AreEqual(4, value.EnumerateObject().Count(), "a move names no adoption: the engine starts its own attempt");
    }

    [TestMethod]
    [DataRow(1023)]
    [DataRow(65536)]
    [DataRow(6000)]
    [DataRow(10080)]
    public void BrowserBlockedAndOutOfRangePortsAreRefused(int port) => Assert.IsFalse(BrowserPort.Usable(port));

    [TestMethod]
    public void EachCopysEngineStartsFromItsOwnPortOutsideTheOthersFirstSearch()
    {
        int github = BrowserPort.Preferred(store: false), store = BrowserPort.Preferred(store: true);
        Assert.AreEqual(8010, github, "the GitHub copy keeps the address it has always had");
        Assert.AreEqual(8120, store, "the Store copy's address is its own and stays put once people have it");
        Assert.IsTrue(BrowserPort.Usable(store));
        Assert.IsTrue(Math.Abs(store - github) > BrowserPort.SearchSpan,
            "a first use that finds its port taken searches past it, and must not reach the other copy's port");
        var state = Path.Combine(Path.GetTempPath(), "roleband-port-tests", Guid.NewGuid().ToString("N"));
        string Named(bool storeCopy) => new EngineConfiguration(state, state, "must-not-run.exe", "must-not-run.exe", "test",
            true, true, storeCopy).EngineStart([]).Environment["ROLEBAND_API_PORT"]!;
        Assert.AreEqual(github.ToString(System.Globalization.CultureInfo.InvariantCulture), Named(storeCopy: false));
        Assert.AreEqual(store.ToString(System.Globalization.CultureInfo.InvariantCulture), Named(storeCopy: true));
    }

    [TestMethod]
    public void TheRangeAPersonMayTypeIsThePolicysOwn()
    {
        Assert.AreEqual((1024, 65535), (BrowserPort.Minimum, BrowserPort.Maximum));
        Assert.IsTrue(BrowserPort.Usable(BrowserPort.Minimum) && BrowserPort.Usable(BrowserPort.Maximum));
        Assert.IsFalse(BrowserPort.Usable(BrowserPort.Minimum - 1) || BrowserPort.Usable(BrowserPort.Maximum + 1));
    }
}
