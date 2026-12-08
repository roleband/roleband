using Microsoft.VisualStudio.TestTools.UnitTesting;

namespace RoleBand.EngineHost.Tests;

[TestClass]
public sealed class TrayTests
{
    [TestMethod]
    public void EveryEngineStateIsNamedInEveryLanguage()
    {
        foreach (var language in new[] { "en", "es", "zh-Hans" })
        {
            var copy = new NativeCopy(language);
            foreach (var state in Enum.GetValues<EngineState>())
            {
                var text = copy[TrayModel.For(new EngineSnapshot(state)).StatusKey];
                Assert.IsFalse(string.IsNullOrWhiteSpace(text), $"{language} {state}");
            }
            _ = copy["first-open"];
            _ = copy["open"];
            _ = copy["quit"];
        }
    }

    [TestMethod]
    public void OpenRadarWaitsForAnEngineThatAnswers()
    {
        foreach (var state in Enum.GetValues<EngineState>())
            Assert.AreEqual(state == EngineState.Ready, TrayModel.For(new EngineSnapshot(state)).CanOpenRadar, state.ToString());
    }

    [TestMethod]
    public void StatesOnTheirWayElsewhereAreBusy()
    {
        var busy = Enum.GetValues<EngineState>().Where(state => TrayModel.For(new EngineSnapshot(state)).Busy).ToHashSet();
        CollectionAssert.AreEquivalent(
            new[] { EngineState.Starting, EngineState.Preparing, EngineState.Recovering, EngineState.Stopping }, busy.ToArray());
    }

    [TestMethod]
    public void TheIconNeverAsksTheShellToDrawItsTooltip()
    {
        // NIF_SHOWTIP: under version-4 notifications the shell draws the standard tooltip only when asked.
        const uint ShowTip = 0x80;
        uint[] sent = [TrayShell.Place, .. new[] { false, true }.SelectMany(icon =>
            new[] { false, true }.Select(text => TrayShell.Change(icon, text)))];
        foreach (var flags in sent)
            Assert.AreEqual(0u, flags & ShowTip, $"0x{flags:X} asks for the tooltip");
        Assert.AreEqual(TrayShell.Message | TrayShell.Icon | TrayShell.Tip, sent[0], "the icon is added with its name");
        Assert.AreEqual(0u, TrayShell.Change(icon: false, text: false), "nothing changed sends nothing");
        Assert.AreEqual(TrayShell.Icon, TrayShell.Change(icon: true, text: false));
        Assert.AreEqual(TrayShell.Tip, TrayShell.Change(icon: false, text: true), "a scan's new state renames the icon");
        Assert.AreEqual(TrayShell.Icon | TrayShell.Tip, TrayShell.Change(icon: true, text: true));
    }

    [TestMethod]
    public void TheIconNameNamesTheProductAndStateOnOneLineWithinTheShellLimit()
    {
        foreach (var language in new[] { "en", "es", "zh-Hans" })
        {
            var copy = new NativeCopy(language);
            foreach (var state in Enum.GetValues<EngineState>())
            {
                var tip = Companion.Tip(copy[TrayModel.For(new EngineSnapshot(state)).StatusKey]);
                Assert.IsTrue(tip.StartsWith("RoleBand: ", StringComparison.Ordinal), tip);
                Assert.IsFalse(tip.Contains('\n'), tip);
            }
        }
        var longest = Companion.Tip(new string('x', 200) + "\n" + new string('y', 10));
        Assert.AreEqual((127, '…'), (longest.Length, longest[^1]), "the shell keeps 127 characters; the cut is marked");
        Assert.AreEqual("RoleBand: two lines", Companion.Tip("two\nlines"));
    }
}
