using System.Text.Json;
using Microsoft.VisualStudio.TestTools.UnitTesting;

namespace RoleBand.EngineHost.Tests;

[TestClass]
public sealed class OtherCopyTests
{
    private readonly List<string> made = [];

    [TestCleanup]
    public void RemoveMade()
    {
        foreach (var folder in made) if (Directory.Exists(folder)) Directory.Delete(folder, recursive: true);
    }

    private string Resources(object? marker)
    {
        var folder = Path.Combine(Path.GetTempPath(), "roleband-other-copy", Guid.NewGuid().ToString("N"));
        made.Add(folder);
        Directory.CreateDirectory(folder);
        if (marker is not null) File.WriteAllText(Path.Combine(folder, "build.json"), JsonSerializer.Serialize(marker));
        return folder;
    }

    private static readonly object GitHub = new { channel = "release", package_name = "RoleBand.RoleBand", publisher = "CN=RoleBand, O=RoleBand, DC=roleband, DC=com" };
    private static readonly object Store = new { channel = "store", package_name = "12345RoleBandFixture.RoleBand", publisher = "CN=0A1B2C3D-4E5F-6071-8293-A4B5C6D7E8F9" };

    [TestMethod]
    public void EachCopyNamesTheOtherChannelsPackage()
    {
        Assert.AreEqual(new OtherCopy("release", "RoleBand.RoleBand", "CN=RoleBand, O=RoleBand, DC=roleband, DC=com"),
                        OtherCopy.Of(Resources(new { format = 1, channel = "store", other_copy = GitHub })));
        Assert.AreEqual(new OtherCopy("store", "12345RoleBandFixture.RoleBand", "CN=0A1B2C3D-4E5F-6071-8293-A4B5C6D7E8F9"),
                        OtherCopy.Of(Resources(new { format = 1, channel = "release", other_copy = Store })));
    }

    [TestMethod]
    public void AMarkerNamingNoOtherCopyItsOwnChannelOrAnIncompleteOneNamesNone()
    {
        foreach (var marker in new object?[]
                 {
                     null,
                     new { format = 1, channel = "release" },
                     new { format = 1, channel = "release", other_copy = GitHub },
                     new { format = 1, channel = "store", other_copy = Store },
                     new { format = 1, channel = "trial", other_copy = Store },
                     new { format = 1, channel = "release", other_copy = new { channel = "store", package_name = "12345RoleBandFixture.RoleBand" } },
                     new { format = 1, channel = "release", other_copy = new { channel = "store", package_name = " ", publisher = "CN=X" } },
                     new { format = 1, channel = "release", other_copy = "store" },
                 })
            Assert.IsNull(OtherCopy.Of(Resources(marker)), JsonSerializer.Serialize(marker));
        var damaged = Resources(null);
        File.WriteAllText(Path.Combine(damaged, "build.json"), "{");
        Assert.IsNull(OtherCopy.Of(damaged));
    }

    [TestMethod]
    public void SettingsSaysSoOnlyWhileWindowsHasTheOtherCopyInstalled()
    {
        var copy = new NativeCopy("en");
        var github = new OtherCopy("release", "RoleBand.RoleBand", "CN=RoleBand, O=RoleBand, DC=roleband, DC=com");
        var asked = new List<(string, string)>();
        Assert.AreEqual("RoleBand from GitHub is also installed. Each copy keeps its own history, and the roleband command works in the one opened last.",
                        OtherCopy.Notice(copy, github, (name, publisher) => { asked.Add((name, publisher)); return true; }));
        CollectionAssert.AreEqual(new[] { ("RoleBand.RoleBand", "CN=RoleBand, O=RoleBand, DC=roleband, DC=com") }, asked);
        Assert.IsNull(OtherCopy.Notice(copy, github, (_, _) => false));
        Assert.AreEqual(copy["windows-other-copy-store"], OtherCopy.Notice(copy, github with { Channel = "store" }, (_, _) => true));
        Assert.IsNull(OtherCopy.Notice(copy, null, (_, _) => throw new AssertFailedException("nothing to ask about")));
        foreach (var language in new[] { "es", "zh-Hans" })
            Assert.AreNotEqual(copy["windows-other-copy-store"], new NativeCopy(language)["windows-other-copy-store"], language);
    }

    [TestMethod]
    public void WindowsIsAskedForThisAccountsPackagesByNameAndPublisher()
    {
        var any = new Windows.Management.Deployment.PackageManager().FindPackagesForUser(string.Empty).FirstOrDefault();
        if (any is null) Assert.Inconclusive("This account has no packages to look for.");
        Assert.IsTrue(OtherCopy.InstalledForUser(any.Id.Name, any.Id.Publisher));
        Assert.IsFalse(OtherCopy.InstalledForUser(any.Id.Name, "CN=RoleBand Other Copy Fixture"), "another publisher is another app");
        Assert.IsFalse(OtherCopy.InstalledForUser("RoleBand.OtherCopyFixture", any.Id.Publisher));
    }
}
