using System.ComponentModel;
using System.Text.Json;
using RoleBand.EngineHost;

try
{
    CommandJob.Enter();
    // Both console hosts wait; Python receives the shared console's Ctrl+C itself.
    Console.CancelKeyPress += (_, received) => received.Cancel = true;
    if (PackageProcess.RelaunchConsoleIfNeeded() is int relayed) return relayed;
    var resources = Path.GetFullPath(Path.Combine(AppContext.BaseDirectory, "..", "Resources"));
    var python = Path.Combine(resources, "runtime", "python.exe");
    var entry = Path.Combine(resources, "engine", "packaged.py");
    if (!File.Exists(python) || !File.Exists(entry) || !File.Exists(Path.Combine(resources, "engine", "release.json")))
        throw new IOException("The packaged command is incomplete. Repair or reinstall RoleBand.");
    if (EngineConfiguration.CommandContext(resources, Environment.GetEnvironmentVariable("ROLEBAND_CLI_CONFIG"),
                                           Environment.GetEnvironmentVariable("ROLEBAND_STATE_DIR")) is string context)
        Environment.SetEnvironmentVariable("ROLEBAND_CLI_CONFIG", context);
    return PackageProcess.RunConsole(python, new[] { "-I", "-B", entry, "client" }.Concat(args));
}
catch (Exception error) when (error is IOException or Win32Exception or UnauthorizedAccessException
                             or JsonException or KeyNotFoundException or InvalidOperationException or ArgumentException or FormatException)
{
    // The client's internal error. Its 3 says the engine is unavailable, which callers retry; a command that cannot
    // start its own client does not mend on a retry.
    Console.Error.WriteLine($"roleband: {error.Message}");
    return 1;
}
