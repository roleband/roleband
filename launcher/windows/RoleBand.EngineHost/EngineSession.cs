using System.ComponentModel;
using System.Diagnostics;
using System.Runtime.InteropServices;
using System.Text;
using System.Text.Json;

namespace RoleBand.EngineHost;

public enum EngineState { Stopped, Starting, Preparing, Ready, Recovering, Stopping, Attention }
/// <param name="Preparation">The engine's last account of its first preparation, kept through a failure so it can say which part failed.</param>
public sealed record EngineSnapshot(EngineState State, string? Diagnostic = null, int? ProcessId = null,
                                   EnginePreparation? Preparation = null, BrowserPortState? Port = null);

/// <summary>How long the session waits and how often it restarts. Tests shorten these.</summary>
/// <param name="PreparationDeadline">How long an engine that is not yet ready may go without its preparation changing.
/// The engine bounds each step of its own preparation, such as a database migration, within this.</param>
/// <param name="SilentPreparation">How long an engine that is not yet ready may go without answering at all.</param>
public sealed record EngineSessionOptions(
    TimeSpan StopTimeout, TimeSpan RestartWindow, int RestartLimit, TimeSpan FirstBackoff, TimeSpan MaximumBackoff,
    TimeSpan PreparationDeadline, TimeSpan SilentPreparation, long LogLimitBytes)
{
    public static EngineSessionOptions Default { get; } = new(
        TimeSpan.FromSeconds(90), TimeSpan.FromMinutes(10), 3, TimeSpan.FromSeconds(1), TimeSpan.FromSeconds(60),
        TimeSpan.FromSeconds(1920), TimeSpan.FromSeconds(60), 10 * 1024 * 1024);
}

// One monitor owns the engine process from spawn to exit. It alone sends the stop
// request, at most once per process, and the lease is released only when no engine
// process of this session remains. An engine that did not confirm a stop is kept, with
// the lease, until it exits; its exit releases the lease, so the session can start again.
public sealed class EngineSession : IAsyncDisposable
{
    private enum Outcome { Exited, Unhealthy, PreparationFailed, Cancelled }

    private const string Preserved = "The engine has not confirmed a clean stop. Its process was preserved.";

    /// <summary>How long an exited engine's output is still read: a process it started can hold its pipes open.</summary>
    private static readonly TimeSpan DrainGrace = TimeSpan.FromSeconds(5);

    /// <summary>How long a port move may leave the engine unanswering: its API process restarts on the new port, and the
    /// engine itself returns to the old one if the new one is not proven and accepted within two minutes. The return
    /// restarts the API once more: up to 30 seconds to stop it and 60 for the new process to answer, then a margin.</summary>
    public static readonly TimeSpan MoveGrace = TimeSpan.FromSeconds(240);

    /// <summary>How long a port acceptance or acknowledgement may take to reach the engine's input. A write to a pipe the
    /// engine no longer reads waits until the engine reads or exits, so one that has not ended by then is a failed read.</summary>
    private static readonly TimeSpan CommandWrite = TimeSpan.FromSeconds(5);

    private readonly EngineConfiguration configuration;
    private readonly EngineSessionOptions options;
    private readonly DesktopLog log;
    private readonly SemaphoreSlim operations = new(1);
    private readonly SemaphoreSlim input = new(1);
    private readonly Lock signalGate = new();
    private FileStream? lease;
    private Process? process;
    private Task? stopSignal;
    private Task? drains;
    private CancellationTokenSource? stopping;
    private Task? monitor;
    private EngineSnapshot snapshot = new(EngineState.Stopped);
    private EnginePreparation? preparation;
    private BrowserPortState? port;
    private sealed record AskedMove(string Marker, string Request, int Port);
    // The move asked of the engine that has not been answered yet, and until when its restart is not a failure.
    private AskedMove? move;
    private double moveUntil;
    // 1 while a move is being handed to the engine: the session tracks one move at a time.
    private int asking;
    public EngineSnapshot Snapshot => Volatile.Read(ref snapshot);
    public bool OwnsEngine => lease is not null;
    /// <summary>The last start ended because the engine could not prepare its database.</summary>
    public bool PreparationFailed { get; private set; }

    /// <summary>The last start ended because the engine kept exiting until the restart limit.</summary>
    public bool GaveUp { get; private set; }
    public event Action<EngineSnapshot>? Changed;

    public EngineSession(EngineConfiguration configuration, EngineSessionOptions? options = null)
    {
        this.configuration = configuration;
        this.options = options ?? EngineSessionOptions.Default;
        log = new DesktopLog(Path.Combine(configuration.State, "logs", "desktop.log"), this.options.LogLimitBytes);
    }

    private void Publish(EngineState state, string? diagnostic = null)
    {
        var next = new EngineSnapshot(state, diagnostic, process is { HasExited: false } ? process.Id : null, preparation, port);
        Volatile.Write(ref snapshot, next);
        Changed?.Invoke(next);
    }

    public async Task StartAsync()
    {
        await operations.WaitAsync();
        try
        {
            if (monitor is { IsCompleted: false }) return;
            if (process is { } kept)
            {
                // A kept engine still running holds the data; one that has exited is let go here.
                if (!kept.HasExited) return;
                await ReleaseKeptAsync();
            }
            PreparationFailed = false;
            GaveUp = false;
            preparation = null;
            port = null;
            lease = PrivateStorage.Lease(configuration.State, "desktop.lock");
            PrivateStorage.EnsureDirectory(Path.Combine(configuration.State, "logs"));
            RecoveryGuard.RequireLaunchable(configuration.State);
            RefuseLivePredecessor();
            stopping?.Dispose();
            stopping = new CancellationTokenSource();
            Publish(EngineState.Starting);
            monitor = MonitorAsync(stopping.Token);
        }
        catch (Exception error)
        {
            ReleaseLease();
            Publish(EngineState.Attention, error.Message);
        }
        finally { operations.Release(); }
    }

    private void RefuseLivePredecessor()
    {
        var path = Path.Combine(configuration.State, "launcher", "owned-engine.json");
        if (!File.Exists(path)) return;
        // A record that fails the private-state check stays a refusal; one whose content cannot be read names no
        // process, so nothing it says can still be running. The next engine publishes its own over it.
        using var record = ReadRecord(PrivateStorage.Read(path));
        if (record is null)
        {
            log.Append("The previous engine's record could not be read; it names no engine that is still running.");
            return;
        }
        var root = record.RootElement;
        // Windows reuses process IDs: only a running process that started when the record says
        // is the recorded engine. A record of an engine that has exited blocks nothing.
        if (Number(root, "pid") is not { } pid || !pid.TryGetInt32(out var id)
            || Number(root, "started") is not { } start || !start.TryGetDouble(out var started)
            || !double.IsFinite(started) || started <= 0
            || ProcessClock.RunningSince(id) is not { } began || Math.Abs(began - started) >= 0.002)
            return;
        if (!SameInstallation(root)) throw new IOException("A different installation owns this engine record.");
        throw new IOException("The previous engine is still closing or another app owns it.");
    }

    private static JsonDocument? ReadRecord(byte[] bytes)
    {
        try
        {
            var record = JsonDocument.Parse(bytes);
            if (record.RootElement.ValueKind == JsonValueKind.Object) return record;
            record.Dispose();
            return null;
        }
        catch (JsonException) { return null; }
    }

    private static JsonElement? Number(JsonElement root, string name) =>
        root.TryGetProperty(name, out var value) && value.ValueKind == JsonValueKind.Number ? value : null;

    private bool SameInstallation(JsonElement root)
    {
        static string? Text(JsonElement root, string name) =>
            root.TryGetProperty(name, out var value) && value.ValueKind == JsonValueKind.String ? value.GetString() : null;
        return Number(root, "format") is { } format && format.TryGetInt32(out var number) && number == 1
            && Text(root, "resources") is { } resources && Path.IsPathFullyQualified(resources)
            && Path.GetFullPath(resources).Equals(configuration.Resources, StringComparison.OrdinalIgnoreCase)
            && Text(root, "state") is { } state && Path.IsPathFullyQualified(state)
            && Path.GetFullPath(state).Equals(configuration.State, StringComparison.OrdinalIgnoreCase);
    }

    private Process Spawn(string marker)
    {
        var arguments = new List<string> { "run", "--marker", marker };
        if (configuration.Development || configuration.SyntheticFixture) arguments.Add("--dry-run-network");
        if (configuration.SyntheticFixture) arguments.Add("--synthetic-fixture");
        var start = configuration.EngineStart(arguments);
        start.RedirectStandardInput = true;
        return Process.Start(start) ?? throw new IOException("The engine process did not start.");
    }

    private async Task MonitorAsync(CancellationToken cancellation)
    {
        var restarts = new Queue<double>();
        var backoff = options.FirstBackoff;
        try
        {
            while (true)
            {
                RecoveryGuard.RequireLaunchable(configuration.State);
                var marker = Guid.NewGuid().ToString("N");
                port = null;
                var engine = Spawn(marker);
                lock (signalGate) { process = engine; stopSignal = null; }
                drains = Task.WhenAll(DrainAsync(engine.StandardOutput), DrainAsync(engine.StandardError));
                var outcome = await WatchAsync(engine, marker, cancellation);
                if (!await EndProcessAsync())
                {
                    Preserve();
                    return;
                }
                if (outcome == Outcome.Cancelled) return;
                if (outcome == Outcome.PreparationFailed)
                {
                    PreparationFailed = true;
                    Publish(EngineState.Attention, "Engine preparation failed. The preparation log contains details.");
                    return;
                }
                var now = AwakeSeconds();
                while (restarts.TryPeek(out var previous) && now - previous > options.RestartWindow.TotalSeconds) restarts.Dequeue();
                if (restarts.Count >= options.RestartLimit)
                {
                    GaveUp = true;
                    Publish(EngineState.Attention, "Automatic recovery reached its limit. The engine log contains details.");
                    return;
                }
                restarts.Enqueue(now);
                Publish(EngineState.Recovering);
                try { await Task.Delay(backoff, cancellation); }
                catch (OperationCanceledException) { return; }
                backoff = TimeSpan.FromTicks(Math.Min(backoff.Ticks * 2, options.MaximumBackoff.Ticks));
            }
        }
        catch (Exception error)
        {
            Publish(EngineState.Attention, error.Message);
            if (!await EndProcessAsync()) Preserve();
        }
        finally
        {
            if (process is null) ReleaseLease();
        }
    }

    private async Task<Outcome> WatchAsync(Process engine, string marker, CancellationToken cancellation)
    {
        // Silence counts from the last answer, the deadline from the preparation's last change, never from the
        // launch: an update's migration of a long history can outlast the deadline alone, and the engine bounds
        // each of its own steps. Until the first answer, silence alone applies.
        var lastAnswer = AwakeSeconds();
        var lastProgress = lastAnswer;
        EnginePreparation? previous = null;
        var wasReady = false;
        var failures = 0;
        string? lastFailure = null;
        string? workspace = null;
        // The acceptance or acknowledgement on its way to the engine. A new one waits for it, so a pipe the engine no
        // longer reads holds one write rather than one more every second.
        Task? writing = null;
        try
        {
            while (!engine.HasExited)
            {
                cancellation.ThrowIfCancellationRequested();
                try
                {
                    VerifyOwnedRecord(engine, marker);
                    using var client = new EngineClient(configuration.State, configuration.Release);
                    using var health = await client.RequestAsync(HttpMethod.Get, "/api/launcher-health", cancellation: cancellation);
                    var root = health.RootElement;
                    var identity = root.GetProperty("launcher");
                    if (root.GetProperty("status").GetString() != "ok"
                        || identity.GetProperty("product").GetString() != "roleband"
                        || identity.GetProperty("version").GetString() != configuration.Version
                        || identity.GetProperty("api_origin").GetString() != client.Origin.GetLeftPart(UriPartial.Authority))
                        throw new IOException("The authenticated engine identity does not match this app.");
                    preparation = EnginePreparation.Read(root.GetProperty("preparation"));
                    port = BrowserPortState.Read(root, marker, client.Origin.Port);
                    if (Volatile.Read(ref moveUntil) > 0 && Answered(port, marker)) Volatile.Write(ref moveUntil, 0);
                    if (port is not null)
                    {
                        if (workspace is not null && workspace != port.WorkspaceId)
                            throw new IOException("The engine's workspace changed during port adoption.");
                        workspace = port.WorkspaceId;
                        if (port.Ready && port.Phase is "published" or "committed")
                        {
                            writing = writing is { IsCompleted: false } ? writing
                                : SendAsync(engine, port.Command(port.Phase == "published" ? "accept-port" : "acknowledge-port"), CancellationToken.None);
                            try { await writing.WaitAsync(CommandWrite, cancellation); }
                            catch (TimeoutException) { throw new IOException("The engine did not read its input in time."); }
                        }
                        if (port.Conflict) lastProgress = AwakeSeconds();
                    }
                    // An authenticated answer, with the command it called for delivered, ends a row of failed reads.
                    failures = 0;
                    lastFailure = null;
                    if ((preparation is null || preparation.Ready) && (port is null || port.Ready && port.Phase is "committed" or "acknowledged"))
                    {
                        wasReady = true;
                        Publish(EngineState.Ready);
                    }
                    else if (preparation?.Failed == true)
                    {
                        return Outcome.PreparationFailed;
                    }
                    else
                    {
                        lastAnswer = AwakeSeconds();
                        if (preparation != previous) lastProgress = lastAnswer;
                        previous = preparation;
                        Publish(EngineState.Preparing);
                    }
                }
                // A slow or malformed answer, or a command the engine did not read in time, is one failed read,
                // counted against the restart budget; only the session's own cancellation ends the watch.
                catch (Exception error) when (error is IOException or HttpRequestException or JsonException
                    or KeyNotFoundException or InvalidOperationException or FormatException
                    || (error is OperationCanceledException && !cancellation.IsCancellationRequested))
                {
                    if (cancellation.IsCancellationRequested) return Outcome.Cancelled;
                    var failure = error.GetType().Name + ": " + error.Message;
                    if (failure != lastFailure) log.Append(failure);
                    lastFailure = failure;
                    failures++;
                    // A move restarts the engine's API on the new port, and a move the engine abandons restarts it on the
                    // old port again: its silence then is the move, not a failure.
                    var moving = AwakeSeconds() < Volatile.Read(ref moveUntil);
                    if ((wasReady && failures >= 3 && !moving) || (!wasReady && AwakeSeconds() - lastAnswer > options.SilentPreparation.TotalSeconds))
                        return Outcome.Unhealthy;
                }
                if (!wasReady && previous is not null && AwakeSeconds() - lastProgress > options.PreparationDeadline.TotalSeconds)
                    return Outcome.Unhealthy;
                await Task.Delay(TimeSpan.FromSeconds(1), cancellation);
            }
            return Outcome.Exited;
        }
        catch (OperationCanceledException) when (cancellation.IsCancellationRequested)
        {
            return Outcome.Cancelled;
        }
    }

    // Asks the current engine to stop, once, and waits for it. False leaves it running.
    private async Task<bool> EndProcessAsync()
    {
        Process? engine;
        Task signal;
        lock (signalGate)
        {
            engine = process;
            if (engine is null) return true;
            signal = stopSignal ??= engine.HasExited ? Task.CompletedTask : SignalAsync(engine);
        }
        // One timeout covers the request and the exit: an engine that stopped reading its input cannot take it.
        using (var timeout = new CancellationTokenSource(options.StopTimeout))
        {
            try { await signal.WaitAsync(timeout.Token); }
            catch (IOException) { }
            catch (OperationCanceledException) { return false; }
            try { await engine.WaitForExitAsync(timeout.Token); }
            catch (OperationCanceledException) { return false; }
        }
        if (drains is not null)
        {
            try { await drains.WaitAsync(DrainGrace); }
            catch (TimeoutException) { log.Append("The engine's output stayed open after it exited."); }
        }
        lock (signalGate)
        {
            process = null;
            stopSignal = null;
        }
        engine.Dispose();
        return true;
    }

    private Task SignalAsync(Process engine) => SendAsync(engine, "stop", CancellationToken.None);

    /// <summary>Writes one command line. A pipe the engine no longer reads holds the write until the engine reads or
    /// exits, and no cancellation ends it; the caller stops waiting at its own, and the write keeps the input lock
    /// until it ends, so no other command interleaves with it. The write runs on the pool: the engine's input is a
    /// synchronous pipe, whose "async" write can block the thread that starts it. <paramref name="begin"/>, given, is
    /// asked once the command holds the input lock, and a false answer drops the command unsent.</summary>
    private Task SendAsync(Process engine, string command, CancellationToken cancellation, Func<bool>? begin = null)
    {
        return Task.Run(Write, CancellationToken.None).WaitAsync(cancellation);

        async Task Write()
        {
            await input.WaitAsync();
            try
            {
                if (begin is not null && !begin()) return;
                await engine.StandardInput.WriteLineAsync(command);
                await engine.StandardInput.FlushAsync();
            }
            finally { input.Release(); }
        }
    }

    public async Task ChoosePortAsync(int choice)
    {
        var state = Snapshot.Port;
        if (!BrowserPort.Usable(choice) || state is not { Conflict: true }) throw new IOException("No valid port choice is pending.");
        Process engine;
        lock (signalGate) engine = process is { HasExited: false } running ? running : throw new IOException("The engine is not running.");
        using var timeout = new CancellationTokenSource(options.StopTimeout);
        try { await SendAsync(engine, state.Command("choose-port", choice), timeout.Token); }
        catch (OperationCanceledException) { throw new IOException("The engine did not take the port choice."); }
    }

    /// <summary>Asks the serving engine to move to <paramref name="choice"/>, keeping its current port until the new one is
    /// proven and accepted. Returns the move as the engine was asked it: the engine it asked, the request its refusal
    /// names, and when its grace began. A move is refused while an earlier one is still being handed over or unanswered
    /// within its grace.</summary>
    public async Task<PortMove> MovePortAsync(int choice)
    {
        if (Interlocked.Exchange(ref asking, 1) == 1) throw new IOException("A port move is already under way.");
        try { return await AskMoveAsync(choice); }
        finally { Volatile.Write(ref asking, 0); }
    }

    private async Task<PortMove> AskMoveAsync(int choice)
    {
        var current = Snapshot;
        if (!BrowserPort.Usable(choice) || current.State != EngineState.Ready || current.Port is not { Settled: true } state
            || state.Selected == choice)
            throw new IOException("The engine cannot move to that port now.");
        if (AwakeSeconds() < Volatile.Read(ref moveUntil)) throw new IOException("A port move is already under way.");
        Process engine;
        lock (signalGate) engine = process is { HasExited: false } running ? running : throw new IOException("The engine is not running.");
        var request = Guid.NewGuid().ToString("N");
        Volatile.Write(ref move, new AskedMove(state.Marker, request, choice));
        // 0 waiting for the input, 1 the write has begun, 2 given up. A move still waiting when its caller gives up is never
        // sent; one whose write has begun can still arrive after the timeout, so the grace starts with the write and stays
        // for it. Its start is set before the write is claimed, so a caller that finds the write begun reads when it began.
        var sending = 0;
        var since = 0.0;
        using var timeout = new CancellationTokenSource(options.StopTimeout);
        try
        {
            await SendAsync(engine, state.MoveCommand(choice, request), timeout.Token, () =>
            {
                var now = AwakeSeconds();
                Volatile.Write(ref since, now);
                if (Interlocked.CompareExchange(ref sending, 1, 0) != 0) return false;
                Volatile.Write(ref moveUntil, now + MoveGrace.TotalSeconds);
                return true;
            });
        }
        // A write already begun still reaches the engine, so its answer is awaited like any other.
        catch (OperationCanceledException) when (Interlocked.CompareExchange(ref sending, 2, 0) == 0)
        {
            throw new IOException("The engine did not take the port choice.");
        }
        catch (OperationCanceledException) { }
        return new PortMove(state.Marker, request, choice, Volatile.Read(ref since));
    }

    // A move is answered once the engine serves the new port, refuses it as busy, or refuses it as failed and serves its
    // port again: an engine returning from a move reports the refusal before its API has restarted on the old port.
    private bool Answered(BrowserPortState? state, string marker) => Volatile.Read(ref move) is not { } asked || asked.Marker != marker
        || state is not null && (state.Settled && state.Selected == asked.Port
            || state.Refused is { } refusal && refusal.Request == asked.Request && (refusal.Busy || state.Ready && state.Settled));

    private void VerifyOwnedRecord(Process engine, string marker)
    {
        using var record = JsonDocument.Parse(PrivateStorage.Read(Path.Combine(configuration.State, "launcher", "owned-engine.json")));
        var root = record.RootElement;
        if (root.GetProperty("pid").GetInt32() != engine.Id || root.GetProperty("marker").GetString() != marker
            || !Path.GetFullPath(root.GetProperty("resources").GetString()!).Equals(configuration.Resources, StringComparison.OrdinalIgnoreCase))
            throw new IOException("The engine process did not publish its owned identity.");
    }

    private async Task DrainAsync(StreamReader reader)
    {
        try
        {
            while (await reader.ReadLineAsync() is { } line) log.Append(line);
        }
        // A read still waiting after the grace ends when the process object closes its pipes.
        catch (Exception error) when (error is ObjectDisposedException or IOException) { }
    }

    private void ReleaseLease()
    {
        lease?.Dispose();
        lease = null;
    }

    /// <summary>Keeps the engine that did not confirm a stop, and lets it go, with the lease, once it exits.</summary>
    private void Preserve()
    {
        Publish(EngineState.Attention, Preserved);
        if (process is { } kept) _ = ReleaseWhenExitedAsync(kept);
    }

    private async Task ReleaseWhenExitedAsync(Process kept)
    {
        try
        {
            await kept.WaitForExitAsync();
            await operations.WaitAsync();
            try
            {
                if (process != kept) return;
                // The monitor that kept it may still be finishing; it never waits on this lock.
                if (monitor is not null) await monitor;
                await ReleaseKeptAsync();
                Publish(EngineState.Stopped);
            }
            finally { operations.Release(); }
        }
        // The session was disposed first: the lease goes with this app's process.
        catch (Exception error) when (error is ObjectDisposedException or InvalidOperationException) { }
    }

    /// <summary>Lets go of a kept engine that has exited. Called holding <see cref="operations"/>.</summary>
    private async Task ReleaseKeptAsync()
    {
        await EndProcessAsync();
        ReleaseLease();
        monitor = null;
        stopping?.Dispose();
        stopping = null;
    }

    public async Task StopAsync()
    {
        await operations.WaitAsync();
        try
        {
            var watched = monitor is { IsCompleted: false };
            if (process is { HasExited: false }) Publish(EngineState.Stopping);
            stopping?.Cancel();
            if (monitor is not null) await monitor;
            // A process an earlier stop could not end gets one more wait; one this stop
            // could not end stays preserved for the person to inspect.
            if (!watched && process is not null && !await EndProcessAsync()) Preserve();
            if (process is not null) return;
            ReleaseLease();
            monitor = null;
            stopping?.Dispose();
            stopping = null;
            Publish(EngineState.Stopped);
        }
        finally { operations.Release(); }
    }

    public async Task<Uri> BrowserUriAsync(BrowserRoute route = BrowserRoute.Radar)
    {
        using var client = Connect();
        return ScanPanel.Route(await client.BrowserUriAsync(), route);
    }

    /// <summary>An authenticated connection to the engine this session runs; the caller disposes it.</summary>
    public EngineClient Connect()
    {
        if (Snapshot.State != EngineState.Ready) throw new IOException("The engine is not ready.");
        return new EngineClient(configuration.State, configuration.Release);
    }

    public async ValueTask DisposeAsync()
    {
        await StopAsync();
        stopping?.Dispose();
        operations.Dispose();
    }

    /// <summary>Seconds of time the PC has been awake, the clock a move's grace runs on: sleep does not use it up.</summary>
    public static double AwakeSeconds()
    {
        if (!QueryUnbiasedInterruptTime(out var count)) throw new Win32Exception(Marshal.GetLastWin32Error());
        return count / 10_000_000.0;
    }

    [DllImport("kernel32.dll", SetLastError = true)]
    [return: MarshalAs(UnmanagedType.Bool)]
    private static extern bool QueryUnbiasedInterruptTime(out ulong count);
}
