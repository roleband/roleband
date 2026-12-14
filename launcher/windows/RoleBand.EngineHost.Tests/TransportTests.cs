using System.Net;
using System.Net.Sockets;
using System.Security.AccessControl;
using System.Security.Cryptography;
using System.Security.Principal;
using System.Text;
using System.Text.Json;
using Microsoft.VisualStudio.TestTools.UnitTesting;

namespace RoleBand.EngineHost.Tests;

[TestClass]
public sealed class TransportTests
{
    [TestMethod]
    public void IncompleteTrialCannotFallThroughToProductionState()
    {
        var resources = Path.Combine(Path.GetTempPath(), "roleband-incomplete-trial", Guid.NewGuid().ToString("N"));
        Directory.CreateDirectory(Path.Combine(resources, "engine"));
        Directory.CreateDirectory(Path.Combine(resources, "runtime"));
        File.WriteAllText(Path.Combine(resources, "engine", "release.json"), "{\"version\":\"0.1.1\"}");
        File.WriteAllText(Path.Combine(resources, "engine", "desktop.py"), "");
        File.WriteAllText(Path.Combine(resources, "runtime", "python.exe"), "");
        Assert.ThrowsExactly<IOException>(() => EngineConfiguration.Packaged(resources));
        File.WriteAllText(Path.Combine(resources, "trial.json"), JsonSerializer.Serialize(new { trial_only = false, trial_id = Guid.NewGuid().ToString("N") }));
        Assert.ThrowsExactly<IOException>(() => EngineConfiguration.Packaged(resources));
    }

    /// <summary>Folders a test made under %TEMP%, removed when it ends, whether it passed or not.</summary>
    private readonly List<string> made = [];

    [TestCleanup]
    public void RemoveMade()
    {
        foreach (var folder in made)
        {
            if (Directory.Exists(folder)) Directory.Delete(folder, recursive: true);
            // The folder named for the test is shared by every run of it, and goes once nothing is left in it.
            var parent = Path.GetDirectoryName(folder)!;
            try { if (Directory.Exists(parent) && !Directory.EnumerateFileSystemEntries(parent).Any()) Directory.Delete(parent); }
            catch (IOException) { }
        }
    }

    private string Scratch(string name)
    {
        var folder = Path.Combine(Path.GetTempPath(), name, Guid.NewGuid().ToString("N"));
        made.Add(folder);
        return folder;
    }

    private string Bundle(string name)
    {
        var resources = Scratch(name);
        Directory.CreateDirectory(Path.Combine(resources, "engine"));
        Directory.CreateDirectory(Path.Combine(resources, "runtime"));
        File.WriteAllText(Path.Combine(resources, "engine", "release.json"), "{\"version\":\"0.1.3\"}");
        File.WriteAllText(Path.Combine(resources, "engine", "desktop.py"), "");
        File.WriteAllText(Path.Combine(resources, "runtime", "python.exe"), "");
        return resources;
    }

    [TestMethod]
    public void AReleaseKeepsThePersonsOwnDataAndNeverATestFixture()
    {
        var resources = Bundle("roleband-release");
        File.WriteAllText(Path.Combine(resources, "build.json"), "{\"format\":1,\"channel\":\"release\"}");
        var installed = Path.Combine(KnownFolders.LocalAppData, "RoleBand", "data");
        var existed = Path.Exists(installed);
        var release = EngineConfiguration.Packaged(resources, fixture: true);
        Assert.AreEqual((installed, false, false), (release.State, release.SyntheticFixture, release.Development),
            "a fixture would write test data into the person's history");
        Assert.AreEqual(existed, Path.Exists(installed), "reading the configuration creates nothing");
        Assert.ThrowsExactly<IOException>(() => EngineConfiguration.Packaged(resources, Path.Combine(resources, "state")));
    }

    [TestMethod]
    public void AReleaseKeepsItsDataPrivateInsideTheFolderWindowsCreatesForThePackage()
    {
        // Windows creates the package's kept folder at install, protected, with explicit access for SYSTEM,
        // Administrators and the account: a folder that is not private by RoleBand's rule.
        var kept = Scratch("roleband-kept");
        Directory.CreateDirectory(kept);
        var windows = new DirectorySecurity();
        windows.SetAccessRuleProtection(true, false);
        foreach (var who in new[] { new SecurityIdentifier(WellKnownSidType.LocalSystemSid, null),
                                    new SecurityIdentifier(WellKnownSidType.BuiltinAdministratorsSid, null), PrivateStorage.AccountSid })
            windows.AddAccessRule(new FileSystemAccessRule(who, FileSystemRights.FullControl,
                InheritanceFlags.ContainerInherit | InheritanceFlags.ObjectInherit, PropagationFlags.None, AccessControlType.Allow));
        new DirectoryInfo(kept).SetAccessControl(windows);
        Assert.ThrowsExactly<IOException>(() => PrivateStorage.EnsureDirectory(kept), "the kept folder itself is not private");
        var data = Path.Combine(kept, "data");
        PrivateStorage.EnsureDirectory(Path.Combine(data, "logs"));
        PrivateStorage.Verify(data, true);
        PrivateStorage.Verify(Path.Combine(data, "logs"), true);
        PrivateStorage.EnsureDirectory(data);
        Assert.AreEqual("data", Path.GetFileName(EngineConfiguration.ReleaseState));
        Assert.AreEqual(Path.Combine(KnownFolders.LocalAppData, "RoleBand"), Path.GetDirectoryName(EngineConfiguration.ReleaseState));
    }

    [TestMethod]
    [DataRow("{\"format\":1,\"channel\":\"trial\"}")]
    [DataRow("{\"format\":2,\"channel\":\"release\"}")]
    [DataRow("{\"format\":2,\"channel\":\"store\"}")]
    [DataRow("{\"format\":1,\"channel\":\"Store\"}")]
    [DataRow("{\"channel\":\"release\"}")]
    [DataRow("[]")]
    [DataRow("release")]
    public void AnUnreadableReleaseMarkerIsNeverReadAsARelease(string marker)
    {
        var resources = Bundle("roleband-release-marker");
        File.WriteAllText(Path.Combine(resources, "build.json"), marker);
        Assert.ThrowsExactly<IOException>(() => EngineConfiguration.Packaged(resources));
    }

    [TestMethod]
    public void TheStoreCopyKeepsThePersonsOwnDataApartFromTheGitHubCopysAndNeverATestFixture()
    {
        var resources = Bundle("roleband-store");
        File.WriteAllText(Path.Combine(resources, "build.json"), "{\"format\":1,\"channel\":\"store\"}");
        var own = Scratch("roleband-store-state");
        var store = EngineConfiguration.Packaged(resources, own, fixture: true);
        Assert.AreEqual((own, true, true, false, false), (store.State, store.Store, store.Release, store.SyntheticFixture, store.Development),
            "the Store copy is a release of the person's own data");
        var installed = Path.Combine(KnownFolders.LocalAppData, "RoleBand");
        var existed = Path.Exists(installed);
        // Only a packaged process has a package folder; outside one, the Store copy never falls back to the GitHub copy's.
        Assert.Throws<Exception>(() => EngineConfiguration.Packaged(resources));
        Assert.Throws<Exception>(() => EngineConfiguration.StoreState);
        Assert.AreEqual(existed, Path.Exists(installed), "reading the configuration creates nothing");
        Assert.ThrowsExactly<IOException>(() => EngineConfiguration.Packaged(resources, Path.Combine(resources, "state")));
        File.WriteAllText(Path.Combine(resources, "build.json"), "{\"format\":1,\"channel\":\"release\"}");
        Assert.IsFalse(EngineConfiguration.Packaged(resources, own).Store, "the GitHub copy is not the Store's");
    }

    [TestMethod]
    public void TrialStateCannotBeTheStoreCopysPackageFolder()
    {
        var resources = Bundle("roleband-trial-packages");
        File.WriteAllText(Path.Combine(resources, "trial.json"), JsonSerializer.Serialize(new { trial_only = true, trial_id = Guid.NewGuid().ToString("N") }));
        var packages = Path.Combine(KnownFolders.LocalAppData, "Packages");
        var store = Path.Combine(packages, "RoleBand.StoreTest_" + Guid.NewGuid().ToString("N")[..13], "LocalState", "data");
        Assert.ThrowsExactly<IOException>(() => EngineConfiguration.Packaged(resources, store));
        Assert.IsFalse(Path.Exists(Path.GetDirectoryName(Path.GetDirectoryName(store))), "refused before anything is created");
    }

    [TestMethod]
    public void ABundleNamingBothATrialAndAReleaseIsRefused()
    {
        var resources = Bundle("roleband-both-markers");
        File.WriteAllText(Path.Combine(resources, "build.json"), "{\"format\":1,\"channel\":\"release\"}");
        File.WriteAllText(Path.Combine(resources, "trial.json"),
            JsonSerializer.Serialize(new { trial_only = true, trial_id = Guid.NewGuid().ToString("N") }));
        Assert.ThrowsExactly<IOException>(() => EngineConfiguration.Packaged(resources));
    }

    [TestMethod]
    public void TrialStateCannotBeAnInstalledDataRoot()
    {
        var resources = Path.Combine(Path.GetTempPath(), "roleband-root-trial", Guid.NewGuid().ToString("N"));
        Directory.CreateDirectory(Path.Combine(resources, "engine"));
        Directory.CreateDirectory(Path.Combine(resources, "runtime"));
        File.WriteAllText(Path.Combine(resources, "engine", "release.json"), "{\"version\":\"0.1.1\"}");
        File.WriteAllText(Path.Combine(resources, "engine", "desktop.py"), "");
        File.WriteAllText(Path.Combine(resources, "runtime", "python.exe"), "");
        File.WriteAllText(Path.Combine(resources, "trial.json"), JsonSerializer.Serialize(new { trial_only = true, trial_id = Guid.NewGuid().ToString("N") }));
        var checkout = new DirectoryInfo(AppContext.BaseDirectory);
        while (!File.Exists(Path.Combine(checkout.FullName, "backend", "desktop.py")))
            checkout = checkout.Parent ?? throw new IOException("Source checkout not found.");
        var installed = Path.Combine(KnownFolders.LocalAppData, "RoleBand");
        var legacy = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.UserProfile), ".roleband");
        foreach (var state in new[] { installed, Path.Combine(installed, "db"), legacy, Path.Combine(legacy, "trial") })
        {
            var existed = Path.Exists(state);
            Assert.ThrowsExactly<IOException>(() => EngineConfiguration.Packaged(resources, state));
            Assert.ThrowsExactly<IOException>(() => EngineConfiguration.Source(checkout.FullName, state));
            Assert.AreEqual(existed, Path.Exists(state));
        }
        // A sibling whose name merely starts with an installed root's name is a trial root.
        var sibling = Path.Combine(KnownFolders.LocalAppData, "RoleBandTrials", Guid.NewGuid().ToString("N"));
        Assert.AreEqual(sibling, EngineConfiguration.Packaged(resources, sibling).State);
        Assert.AreEqual(sibling, EngineConfiguration.Source(checkout.FullName, sibling).State);
        Assert.IsFalse(Path.Exists(sibling));
    }

    [TestMethod]
    [DataRow(0)]
    [DataRow(1)]
    [DataRow(2)]
    public async Task ForeignListenerCannotAuthenticateOrCaptureReusableCredentials(int mode)
    {
        var state = Scratch("roleband-transport-tests");
        PrivateStorage.EnsureDirectory(state);
        PrivateStorage.EnsureDirectory(Path.Combine(state, "launcher"));
        using var listener = new TcpListener(IPAddress.Loopback, 0);
        listener.Start();
        var port = ((IPEndPoint)listener.LocalEndpoint).Port;
        var secret = Convert.ToHexStringLower(RandomNumberGenerator.GetBytes(32));
        var instance = Guid.NewGuid().ToString("N");
        var origin = $"http://{instance}.localhost:{port}";
        File.WriteAllText(Path.Combine(state, "launcher", "http-engine.json"),
            JsonSerializer.Serialize(new { format = 1, instance, secret, origin }));
        var server = Task.Run(async () =>
        {
            using var timeout = new CancellationTokenSource(TimeSpan.FromSeconds(10));
            using var peer = await listener.AcceptTcpClientAsync(timeout.Token);
            using var stream = peer.GetStream();
            using var reader = new StreamReader(stream, Encoding.ASCII, leaveOpen: true);
            var lines = new List<string>();
            while (await reader.ReadLineAsync(timeout.Token) is { Length: > 0 } line) lines.Add(line);
            var authorization = lines.Single(line => line.StartsWith("Authorization: ", StringComparison.Ordinal))[15..];
            var proof = Convert.ToHexStringLower(HMACSHA256.HashData(Convert.FromHexString(secret),
                Encoding.UTF8.GetBytes($"response-v1\n{authorization}\n200\n{Convert.ToHexStringLower(SHA256.HashData("{}"u8))}")));
            var header = mode == 1 ? $"X-RoleBand-Proof: {proof}\r\n" : "";
            var content = mode == 1 ? "{\"forged\":true}" : "{}";
            var reply = $"HTTP/1.1 200 OK\r\nContent-Length: {Encoding.UTF8.GetByteCount(content)}\r\n{header}Connection: close\r\n\r\n{content}";
            if (mode == 2) reply = "HTTP/1.1 200 OK\r\nContent-Length: 100\r\nConnection: close\r\n\r\n";
            await stream.WriteAsync(Encoding.UTF8.GetBytes(reply), timeout.Token);
            if (mode == 2)
            {
                var probe = new byte[1];
                Assert.AreEqual(0, await stream.ReadAsync(probe, timeout.Token));
            }
            return lines;
        });
        using var client = new EngineClient(state, release: false);
        if (mode == 2)
            await Assert.ThrowsAsync<OperationCanceledException>(() => client.RequestAsync(HttpMethod.Get, "/api/launcher-health"));
        else
            await Assert.ThrowsAsync<IOException>(() => client.RequestAsync(HttpMethod.Get, "/api/launcher-health"));
        var wire = await server;
        Assert.IsTrue(wire.Contains($"Host: {instance}.localhost:{port}"));
        Assert.IsFalse(string.Join('\n', wire).Contains(secret, StringComparison.Ordinal));
        Assert.IsFalse(wire.Any(line => line.StartsWith("Cookie:", StringComparison.OrdinalIgnoreCase)));
    }

    private string Discovery(string origin, string instance)
    {
        var state = Scratch("roleband-transport-tests");
        PrivateStorage.EnsureDirectory(state);
        PrivateStorage.EnsureDirectory(Path.Combine(state, "launcher"));
        var secret = Convert.ToHexStringLower(RandomNumberGenerator.GetBytes(32));
        File.WriteAllText(Path.Combine(state, "launcher", "http-engine.json"),
            JsonSerializer.Serialize(new { format = 1, instance, secret, origin }));
        return state;
    }

    [TestMethod]
    [DataRow("http://{0}.localhost:51234", false, DisplayName = "a trial or source engine's own host")]
    [DataRow("http://roleband.localhost:51234", true, DisplayName = "the release host of an installed release")]
    public void DiscoveryNamesTheHostItsKindOfEngineServes(string template, bool release)
    {
        var instance = Guid.NewGuid().ToString("N");
        var origin = string.Format(System.Globalization.CultureInfo.InvariantCulture, template, instance);
        using var client = new EngineClient(Discovery(origin, instance), release);
        Assert.AreEqual(origin, client.Origin.GetLeftPart(UriPartial.Authority));
    }

    [TestMethod]
    [DataRow("http://roleband.localhost:51234", false, DisplayName = "the release host named to a trial or source engine")]
    [DataRow("http://{0}.localhost:51234", true, DisplayName = "an engine's own host named to an installed release")]
    public void DiscoveryRefusesTheHostOfTheOtherKindOfEngine(string template, bool release)
    {
        // A trial or source engine never serves the address a person keeps for their release, and a release never serves
        // another: either in discovery is not this app's engine.
        var instance = Guid.NewGuid().ToString("N");
        var origin = string.Format(System.Globalization.CultureInfo.InvariantCulture, template, instance);
        Assert.ThrowsExactly<IOException>(() => new EngineClient(Discovery(origin, instance), release));
    }

    [TestMethod]
    public void OnlyAnInstalledReleaseIsAReleaseConfiguration()
    {
        var resources = Bundle("roleband-release-kind");
        File.WriteAllText(Path.Combine(resources, "build.json"), "{\"format\":1,\"channel\":\"release\"}");
        Assert.IsTrue(EngineConfiguration.Packaged(resources).Release);
        File.Delete(Path.Combine(resources, "build.json"));
        File.WriteAllText(Path.Combine(resources, "trial.json"),
            JsonSerializer.Serialize(new { trial_only = true, trial_id = Guid.NewGuid().ToString("N") }));
        var trial = Path.Combine(KnownFolders.LocalAppData, "RoleBandTrials", Guid.NewGuid().ToString("N"));
        Assert.IsFalse(EngineConfiguration.Packaged(resources, trial).Release);
        var checkout = new DirectoryInfo(AppContext.BaseDirectory);
        while (!File.Exists(Path.Combine(checkout.FullName, "backend", "desktop.py")))
            checkout = checkout.Parent ?? throw new IOException("Source checkout not found.");
        Assert.IsFalse(EngineConfiguration.Source(checkout.FullName, trial).Release);
        Assert.IsFalse(Path.Exists(trial), "reading the configuration creates nothing");
    }

    [TestMethod]
    [DataRow("http://{1}.localhost:51234", DisplayName = "another engine's host")]
    [DataRow("http://RoleBand.localhost:51234", DisplayName = "not the exact spelling")]
    [DataRow("http://roleband.localhost.:51234", DisplayName = "trailing dot")]
    [DataRow("http://app.roleband.localhost:51234", DisplayName = "child of the release host")]
    [DataRow("http://roleband-trial-{0}.localhost:51234", DisplayName = "trial TLS host")]
    [DataRow("https://roleband.localhost:51234", DisplayName = "not plain HTTP")]
    [DataRow("http://roleband.localhost:51234/", DisplayName = "a path")]
    [DataRow("http://user@roleband.localhost:51234", DisplayName = "user info")]
    [DataRow("http://roleband.localhost", DisplayName = "no port")]
    [DataRow("http://127.0.0.1:51234", DisplayName = "numeric loopback")]
    [DataRow("http://localhost:51234", DisplayName = "bare localhost")]
    public void DiscoveryRefusesAnyOtherBrowserOrigin(string template)
    {
        var instance = Guid.NewGuid().ToString("N");
        var origin = string.Format(System.Globalization.CultureInfo.InvariantCulture, template, instance, Guid.NewGuid().ToString("N"));
        foreach (var release in new[] { false, true })
            Assert.ThrowsExactly<IOException>(() => new EngineClient(Discovery(origin, instance), release), $"release: {release}");
    }

    [TestMethod]
    public async Task AReleaseEngineIsAskedAtItsStableHostAndSignedForIt()
    {
        using var listener = new TcpListener(IPAddress.Loopback, 0);
        listener.Start();
        var port = ((IPEndPoint)listener.LocalEndpoint).Port;
        var origin = $"http://{EngineClient.ReleaseHost}:{port}";
        var state = Discovery(origin, Guid.NewGuid().ToString("N"));
        using var record = JsonDocument.Parse(File.ReadAllBytes(Path.Combine(state, "launcher", "http-engine.json")));
        var secret = Convert.FromHexString(record.RootElement.GetProperty("secret").GetString()!);
        var server = Task.Run(async () =>
        {
            using var timeout = new CancellationTokenSource(TimeSpan.FromSeconds(10));
            using var peer = await listener.AcceptTcpClientAsync(timeout.Token);
            using var stream = peer.GetStream();
            using var reader = new StreamReader(stream, Encoding.ASCII, leaveOpen: true);
            var lines = new List<string>();
            while (await reader.ReadLineAsync(timeout.Token) is { Length: > 0 } line) lines.Add(line);
            var authorization = lines.Single(line => line.StartsWith("Authorization: ", StringComparison.Ordinal))[15..];
            var parts = authorization["RoleBand ".Length..].Split(':');
            var expected = EngineClient.Sign(secret, parts[0], parts[1], parts[2], "GET", origin, "/api/status", []);
            const string content = "{\"ok\":true}";
            var status = expected == parts[3] ? 200 : 401;
            var proof = Convert.ToHexStringLower(HMACSHA256.HashData(secret, Encoding.UTF8.GetBytes(
                $"response-v1\n{authorization}\n{status}\n{Convert.ToHexStringLower(SHA256.HashData(Encoding.UTF8.GetBytes(content)))}")));
            await stream.WriteAsync(Encoding.UTF8.GetBytes(
                $"HTTP/1.1 {status} Status\r\nContent-Length: {content.Length}\r\nX-RoleBand-Proof: {proof}\r\nConnection: close\r\n\r\n{content}"), timeout.Token);
            return lines;
        });
        using var client = new EngineClient(state, release: true);
        using var answer = await client.RequestAsync(HttpMethod.Get, "/api/status");
        Assert.IsTrue(answer.RootElement.GetProperty("ok").GetBoolean(), "the signature names the release origin");
        Assert.IsTrue((await server).Contains($"Host: {EngineClient.ReleaseHost}:{port}"));
    }

    /// <summary>A listener that answers one request with <paramref name="status"/> after <paramref name="delay"/>,
    /// proving the reply as the engine would when <paramref name="proven"/>.</summary>
    private async Task<T> Scripted<T>(int status, bool proven, TimeSpan delay, Func<EngineClient, Task<T>> request)
    {
        var state = Scratch("roleband-transport-tests");
        PrivateStorage.EnsureDirectory(state);
        PrivateStorage.EnsureDirectory(Path.Combine(state, "launcher"));
        using var listener = new TcpListener(IPAddress.Loopback, 0);
        listener.Start();
        var port = ((IPEndPoint)listener.LocalEndpoint).Port;
        var secret = Convert.ToHexStringLower(RandomNumberGenerator.GetBytes(32));
        var instance = Guid.NewGuid().ToString("N");
        File.WriteAllText(Path.Combine(state, "launcher", "http-engine.json"),
            JsonSerializer.Serialize(new { format = 1, instance, secret, origin = $"http://{instance}.localhost:{port}" }));
        var server = Task.Run(async () =>
        {
            using var timeout = new CancellationTokenSource(TimeSpan.FromSeconds(30));
            using var peer = await listener.AcceptTcpClientAsync(timeout.Token);
            using var stream = peer.GetStream();
            using var reader = new StreamReader(stream, Encoding.ASCII, leaveOpen: true);
            var lines = new List<string>();
            while (await reader.ReadLineAsync(timeout.Token) is { Length: > 0 } line) lines.Add(line);
            await Task.Delay(delay, timeout.Token);
            var authorization = lines.Single(line => line.StartsWith("Authorization: ", StringComparison.Ordinal))[15..];
            const string content = "{\"status\":\"cancelled\"}";
            var proof = Convert.ToHexStringLower(HMACSHA256.HashData(Convert.FromHexString(secret), Encoding.UTF8.GetBytes(
                $"response-v1\n{authorization}\n{status}\n{Convert.ToHexStringLower(SHA256.HashData(Encoding.UTF8.GetBytes(content)))}")));
            var header = proven ? $"X-RoleBand-Proof: {proof}\r\n" : "";
            await stream.WriteAsync(Encoding.UTF8.GetBytes(
                $"HTTP/1.1 {status} Status\r\nContent-Length: {content.Length}\r\n{header}Connection: close\r\n\r\n{content}"), timeout.Token);
        });
        using var client = new EngineClient(state, release: false);
        try { return await request(client); }
        finally { await server.ContinueWith(_ => { }); }
    }

    [TestMethod]
    public async Task OnlyTheEngineItselfCanDeclineAChange()
    {
        await Assert.ThrowsExactlyAsync<EngineConflictException>(() => Scripted(409, true, TimeSpan.Zero,
            client => client.RequestAsync(HttpMethod.Post, "/api/sync", "{}"u8.ToArray())));
        var forged = await Assert.ThrowsAsync<IOException>(() => Scripted(409, false, TimeSpan.Zero,
            client => client.RequestAsync(HttpMethod.Post, "/api/sync", "{}"u8.ToArray())));
        Assert.IsNotInstanceOfType<EngineConflictException>(forged, "an unproven refusal is a foreign listener, not the engine");
        var refused = await Assert.ThrowsAsync<IOException>(() => Scripted(422, true, TimeSpan.Zero,
            client => client.RequestAsync(HttpMethod.Put, "/api/schedule/plan?tz=UTC", "{}"u8.ToArray())));
        Assert.IsNotInstanceOfType<EngineConflictException>(refused);
    }

    [TestMethod]
    public async Task AChangeWaitsLongerForItsAnswerThanARead()
    {
        var delay = TimeSpan.FromSeconds(4);
        await Assert.ThrowsAsync<OperationCanceledException>(() => Scripted(200, true, delay,
            client => client.RequestAsync(HttpMethod.Get, "/api/status")));
        using var answer = await Scripted(200, true, delay,
            client => client.RequestAsync(HttpMethod.Post, "/api/sync/cancel", "{}"u8.ToArray(), timeout: ScanControl.MutationTimeout));
        Assert.AreEqual("cancelled", answer.RootElement.GetProperty("status").GetString());
    }

    [TestMethod]
    public void StorageRejectsForeignAclWithoutRepairingItAndLeaseIsExclusive()
    {
        var state = Path.Combine(Path.GetTempPath(), "roleband-storage-tests", Guid.NewGuid().ToString("N"));
        using (var lease = PrivateStorage.Lease(state, "desktop.lock"))
            Assert.ThrowsExactly<IOException>(() => PrivateStorage.Lease(state, "desktop.lock"));
        using (PrivateStorage.Lease(state, "desktop.lock")) { }
        var directory = new DirectoryInfo(state);
        var security = directory.GetAccessControl();
        var everyone = new SecurityIdentifier(WellKnownSidType.WorldSid, null);
        security.AddAccessRule(new FileSystemAccessRule(everyone, FileSystemRights.Read, AccessControlType.Allow));
        directory.SetAccessControl(security);
        Assert.ThrowsExactly<IOException>(() => PrivateStorage.EnsureDirectory(state));
        Assert.IsTrue(directory.GetAccessControl().GetAccessRules(true, true, typeof(SecurityIdentifier))
            .Cast<FileSystemAccessRule>().Any(rule => everyone.Equals(rule.IdentityReference)));
    }
}
