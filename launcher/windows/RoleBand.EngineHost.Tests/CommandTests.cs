using System.Diagnostics;
using System.Reflection;
using System.Text;
using System.Text.Json;
using Microsoft.VisualStudio.TestTools.UnitTesting;

namespace RoleBand.EngineHost.Tests;

[TestClass]
public sealed class CommandTests
{
    private readonly string parent = Path.GetFullPath(Path.Combine(Path.GetTempPath(), "roleband-command-tests"));
    private string root = "";
    private string executable = "";
    private string resources = "";
    private string? selectedConfig = "relative-config.json";
    private readonly List<Process> started = [];

    private static string Build(string key) => Assembly.GetExecutingAssembly().GetCustomAttributes<AssemblyMetadataAttribute>()
        .Single(item => item.Key == key).Value!;

    [TestInitialize]
    public void Prepare()
    {
        root = Path.Combine(parent, Guid.NewGuid().ToString("N"));
        var bundle = Path.Combine(root, "bundle 東京");
        var command = Path.Combine(bundle, "Command");
        resources = Path.Combine(bundle, "Resources");
        var runtime = Path.Combine(resources, "runtime");
        Directory.CreateDirectory(command);
        Directory.CreateDirectory(runtime);
        Directory.CreateDirectory(Path.Combine(resources, "engine"));
        foreach (var file in Directory.GetFiles(Build("CommandBuild"))) File.Copy(file, Path.Combine(command, Path.GetFileName(file)));
        foreach (var file in Directory.GetFiles(Build("ConsoleProbeBuild"))) File.Copy(file, Path.Combine(runtime, Path.GetFileName(file)));
        File.Copy(Path.Combine(runtime, "ConsoleProbe.exe"), Path.Combine(runtime, "python.exe"));
        File.WriteAllText(Path.Combine(resources, "engine", "packaged.py"), "boundary probe");
        File.WriteAllText(Path.Combine(resources, "engine", "desktop.py"), "boundary probe");
        File.WriteAllText(Path.Combine(resources, "engine", "release.json"), "{\"version\":\"0.0.0\"}");
        File.WriteAllText(Path.Combine(resources, "build.json"), "{\"format\":1,\"channel\":\"release\"}");
        executable = Path.Combine(command, "roleband.exe");
    }

    [TestCleanup]
    public void Cleanup()
    {
        foreach (var process in started)
        {
            if (!process.HasExited) { process.Kill(entireProcessTree: true); process.WaitForExit(); }
            process.Dispose();
        }
        if (!Path.GetFullPath(root).StartsWith(parent + Path.DirectorySeparatorChar, StringComparison.OrdinalIgnoreCase))
            throw new IOException("Cleanup must stay in the command fixture.");
        Directory.Delete(root, recursive: true);
    }

    private Process Start(params string[] args)
    {
        var start = new ProcessStartInfo(executable)
        {
            UseShellExecute = false, CreateNoWindow = true, WorkingDirectory = root,
            RedirectStandardInput = true, RedirectStandardOutput = true, RedirectStandardError = true,
            StandardInputEncoding = new UTF8Encoding(false), StandardOutputEncoding = Encoding.UTF8,
            StandardErrorEncoding = Encoding.UTF8,
        };
        foreach (var arg in args) start.ArgumentList.Add(arg);
        start.Environment["ROLEBAND_STATE_DIR"] = Path.Combine(root, "state");
        start.Environment["HOME"] = Path.Combine(root, "absent-home");
        start.Environment["USERPROFILE"] = Path.Combine(root, "absent-home");
        start.Environment["ROLEBAND_PGDATA"] = Path.Combine(root, "state", "db");
        start.Environment["ROLEBAND_CACHE_DIR"] = Path.Combine(root, "state", "cache");
        start.Environment["ROLEBAND_PLUGINS_DIR"] = Path.Combine(root, "state", "plugins");
        if (selectedConfig is null) start.Environment.Remove("ROLEBAND_CLI_CONFIG");
        else start.Environment["ROLEBAND_CLI_CONFIG"] = selectedConfig;
        start.Environment["CODEX_THREAD_ID"] = "test-host";
        start.Environment["PYTHONPATH"] = "caller-selected-path";
        var process = Process.Start(start)!;
        started.Add(process);
        return process;
    }

    [TestMethod]
    public async Task PreservesStreamsArgumentsEnvironmentDirectoryAndExitCode()
    {
        string[] words = ["37", "", "two words", "café 東京", "a\"quoted", "C:\\folder with spaces\\", "--package-process-tree"];
        var process = Start(words);
        await process.StandardInput.WriteAsync("stdin: café 東京\n");
        process.StandardInput.Close();
        var output = process.StandardOutput.ReadToEndAsync();
        var errors = process.StandardError.ReadToEndAsync();
        await process.WaitForExitAsync().WaitAsync(TimeSpan.FromSeconds(15));
        Assert.AreEqual(37, process.ExitCode);
        Assert.AreEqual("stderr: café 東京" + Environment.NewLine, await errors);
        using var report = JsonDocument.Parse(await output);
        var args = report.RootElement.GetProperty("args").EnumerateArray().Select(value => value.GetString()).ToArray();
        CollectionAssert.AreEqual(new[] { "-I", "-B", Path.Combine(resources, "engine", "packaged.py"), "client" }.Concat(words).ToArray(), args);
        Assert.AreEqual(root, report.RootElement.GetProperty("cwd").GetString());
        Assert.AreEqual("stdin: café 東京\n", report.RootElement.GetProperty("stdin").GetString());
        Assert.AreEqual("relative-config.json", report.RootElement.GetProperty("config").GetString());
        Assert.AreEqual("test-host", report.RootElement.GetProperty("host").GetString());
        Assert.AreEqual("caller-selected-path", report.RootElement.GetProperty("pythonpath").GetString());
    }

    [TestMethod]
    public async Task ConcurrentCommandsKeepTheirOwnStreamsAndResults()
    {
        var first = Start("7");
        var second = Start("9");
        await first.StandardInput.WriteAsync("first"); first.StandardInput.Close();
        await second.StandardInput.WriteAsync("second"); second.StandardInput.Close();
        var left = first.StandardOutput.ReadToEndAsync();
        var right = second.StandardOutput.ReadToEndAsync();
        await Task.WhenAll(first.WaitForExitAsync(), second.WaitForExitAsync()).WaitAsync(TimeSpan.FromSeconds(15));
        Assert.AreEqual(7, first.ExitCode); Assert.AreEqual(9, second.ExitCode);
        using var leftJson = JsonDocument.Parse(await left);
        using var rightJson = JsonDocument.Parse(await right);
        Assert.AreEqual("first", leftJson.RootElement.GetProperty("stdin").GetString());
        Assert.AreEqual("second", rightJson.RootElement.GetProperty("stdin").GetString());
    }

    [TestMethod]
    public async Task EndingTheCallerEndsTheWholeCommandTree()
    {
        var process = Start("hold");
        var line = await process.StandardOutput.ReadLineAsync().WaitAsync(TimeSpan.FromSeconds(10));
        using var report = JsonDocument.Parse(line!);
        using var interpreter = Process.GetProcessById(report.RootElement.GetProperty("pid").GetInt32());
        using var descendant = Process.GetProcessById(report.RootElement.GetProperty("child").GetInt32());
        try
        {
            process.Kill();
            await Task.WhenAll(process.WaitForExitAsync(), interpreter.WaitForExitAsync(), descendant.WaitForExitAsync())
                .WaitAsync(TimeSpan.FromSeconds(10));
        }
        finally
        {
            // A job that no longer ends the tree leaves both running and holding the fixture the cleanup deletes.
            foreach (var left in new[] { interpreter, descendant })
                if (!left.HasExited) { left.Kill(entireProcessTree: true); left.WaitForExit(); }
        }
    }

    [TestMethod]
    public async Task BrokenOutputPipeDoesNotKeepTheCommandAlive()
    {
        var process = Start("stream");
        Assert.IsNotNull(await process.StandardOutput.ReadLineAsync().WaitAsync(TimeSpan.FromSeconds(10)));
        process.StandardOutput.Close();
        await process.WaitForExitAsync().WaitAsync(TimeSpan.FromSeconds(10));
        Assert.AreEqual(0, process.ExitCode);
    }

    [TestMethod]
    public async Task MissingBundledPythonFailsWithoutSearchingPath()
    {
        File.Delete(Path.Combine(resources, "runtime", "python.exe"));
        var process = Start("0");
        process.StandardInput.Close();
        var errors = process.StandardError.ReadToEndAsync();
        await process.WaitForExitAsync().WaitAsync(TimeSpan.FromSeconds(10));
        // 1 is the client's internal error. Its 3 says the engine is unavailable, which an agent retries; a broken
        // installation never mends by retrying.
        Assert.AreEqual(1, process.ExitCode);
        StringAssert.Contains(await errors, "incomplete");
        Assert.AreEqual("", await process.StandardOutput.ReadToEndAsync());
    }

    [TestMethod]
    public async Task AnInterpreterWindowsCannotStartIsAnInternalError()
    {
        File.WriteAllText(Path.Combine(resources, "runtime", "python.exe"), "not a program");
        var process = Start("0");
        process.StandardInput.Close();
        var errors = process.StandardError.ReadToEndAsync();
        await process.WaitForExitAsync().WaitAsync(TimeSpan.FromSeconds(10));
        Assert.AreEqual(1, process.ExitCode, "a damaged runtime is not an engine that may answer a retry");
        StringAssert.StartsWith(await errors, "roleband: ");
        Assert.AreEqual("", await process.StandardOutput.ReadToEndAsync());
    }

    [TestMethod]
    [DataRow(null)]
    [DataRow("")]
    public async Task TrialDefaultCannotSelectTheProductionContext(string? configured)
    {
        selectedConfig = configured;
        File.Delete(Path.Combine(resources, "build.json"));
        File.WriteAllText(Path.Combine(resources, "trial.json"), "{\"trial_only\":true,\"trial_id\":\"aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa\"}");
        var process = Start("0");
        process.StandardInput.Close();
        var output = process.StandardOutput.ReadToEndAsync();
        await process.WaitForExitAsync().WaitAsync(TimeSpan.FromSeconds(15));
        Assert.AreEqual(0, process.ExitCode);
        using var report = JsonDocument.Parse(await output);
        Assert.AreEqual(Path.Combine(root, "state", "cli.json"), report.RootElement.GetProperty("config").GetString());
    }

    [TestMethod]
    [DataRow("store", 0)]
    [DataRow("beta", 1)]
    public async Task TheStoreCopysCommandReadsTheAppContextAsAReleaseDoes(string channel, int exitCode)
    {
        File.WriteAllText(Path.Combine(resources, "build.json"), $"{{\"format\":1,\"channel\":\"{channel}\"}}");
        var process = Start("0");
        process.StandardInput.Close();
        var output = process.StandardOutput.ReadToEndAsync();
        await process.WaitForExitAsync().WaitAsync(TimeSpan.FromSeconds(15));
        Assert.AreEqual(exitCode, process.ExitCode, "only a release or Store marker is a channel the command runs");
        if (exitCode == 0)
        {
            using var report = JsonDocument.Parse(await output);
            Assert.AreEqual("relative-config.json", report.RootElement.GetProperty("config").GetString());
        }
        else Assert.AreEqual("", await output);
    }

    [TestMethod]
    public async Task AmbiguousPackageChannelDoesNotStartTheClient()
    {
        File.WriteAllText(Path.Combine(resources, "trial.json"), "{\"trial_only\":true}");
        var process = Start("0");
        process.StandardInput.Close();
        var errors = process.StandardError.ReadToEndAsync();
        await process.WaitForExitAsync().WaitAsync(TimeSpan.FromSeconds(15));
        Assert.AreEqual(1, process.ExitCode, "an installation that names no one channel is no engine to retry");
        Assert.AreEqual("", await process.StandardOutput.ReadToEndAsync());
        StringAssert.Contains(await errors, "trial identity");
    }

    [TestMethod]
    public async Task CtrlCReachesTheInterpreterAndPreservesItsExitStatus()
    {
        var start = new ProcessStartInfo(Path.Combine(resources, "runtime", "ConsoleProbe.exe"))
        {
            UseShellExecute = false, CreateNoWindow = true, WindowStyle = ProcessWindowStyle.Hidden,
            RedirectStandardOutput = true, RedirectStandardError = true,
        };
        start.ArgumentList.Add("--cancel-driver");
        start.ArgumentList.Add(executable);
        start.ArgumentList.Add(Path.Combine(root, "ready"));
        start.Environment["ROLEBAND_STATE_DIR"] = Path.Combine(root, "state");
        var process = Process.Start(start)!;
        started.Add(process);
        await process.WaitForExitAsync().WaitAsync(TimeSpan.FromSeconds(25));
        Assert.AreEqual(130, process.ExitCode, await process.StandardError.ReadToEndAsync());
    }

    [TestMethod]
    public async Task ACallerWithoutStandardInputGivesTheClientAValidEmptyStream()
    {
        var start = new ProcessStartInfo(Path.Combine(resources, "runtime", "ConsoleProbe.exe"))
        {
            UseShellExecute = false, CreateNoWindow = true,
            RedirectStandardOutput = true, RedirectStandardError = true,
        };
        start.ArgumentList.Add("--null-input-driver");
        start.ArgumentList.Add(executable);
        start.Environment["ROLEBAND_STATE_DIR"] = Path.Combine(root, "state");
        var process = Process.Start(start)!;
        started.Add(process);
        var output = process.StandardOutput.ReadToEndAsync();
        var errors = process.StandardError.ReadToEndAsync();
        await process.WaitForExitAsync().WaitAsync(TimeSpan.FromSeconds(15));
        Assert.AreEqual(0, process.ExitCode, await errors);
        using var report = JsonDocument.Parse(await output);
        Assert.AreEqual("", report.RootElement.GetProperty("stdin").GetString());
        Assert.IsTrue(report.RootElement.GetProperty("stdin_valid").GetBoolean());
    }
}
