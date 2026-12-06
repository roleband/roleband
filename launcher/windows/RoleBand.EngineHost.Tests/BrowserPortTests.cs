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
        using var health = JsonDocument.Parse(new JsonObject { ["browser_port"] = frame }.ToJsonString());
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

    [TestMethod]
    [DataRow(1023)]
    [DataRow(65536)]
    [DataRow(6000)]
    [DataRow(10080)]
    public void BrowserBlockedAndOutOfRangePortsAreRefused(int port) => Assert.IsFalse(BrowserPort.Usable(port));
}
