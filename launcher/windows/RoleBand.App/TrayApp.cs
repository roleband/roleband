using Microsoft.UI.Dispatching;
using Microsoft.UI.Xaml;
using RoleBand.EngineHost;
using System.Diagnostics;

namespace RoleBand.App;

/// <summary>
/// The app without a main window. The icon by the clock, its flyout and its menu are the everyday surfaces;
/// the Settings and setup windows open on demand. Closing a window never quits: Quit does, and stops the engine.
/// The engine's state and every rule live in the engine host (<see cref="Companion"/>, <see cref="SetupFlow"/>,
/// <see cref="AboutPanel"/>, <see cref="SettingsPanel"/>); this class only reads, acts and draws.
/// </summary>
internal sealed class TrayApp
{
    private readonly NativeCopy copy;
    private readonly FlyoutWindow flyout;
    private readonly DispatcherQueue dispatcher;
    private TrayIcon? tray;
    // Windows' sign-out, or an install that replaces the package, which this app answers by quitting.
    private SessionEnd? sessionEnd;
    private SettingsWindow? settings;
    private SetupWindow? setupWindow;
    private EngineSession? engine;
    private UpdateCoordinator? updates;
    // A source run's simulated update, which presses what its scenario follows once, when the app has started.
    private SimulatedUpdate? simulation;
    private bool simulationPressed;
    private EngineConfiguration? configuration;
    private string? launchFailure;
    private bool quitting;
    // Windows is ending the app, so nothing starts the engine or an update's install again, including a start already
    // waiting on the update journal. Kept apart from quitting, which must stay unset for the quit that follows.
    private readonly CancellationTokenSource sessionEnding = new();
    // Set as Quit closes the windows: a timer tick or an engine change already queued must not draw on a closed window,
    // which throws.
    private bool closed;
    private readonly DispatcherQueueTimer clock;
    // The engine's alerts, looked for on the clock; null until the engine's configuration is known.
    private Alerts? alerts;

    // The scan: read on the app's own schedule, quickly while a scan runs and the flyout is open.
    private ScanStatus? scanStatus;
    private ScanAction? requested;
    private bool controlBusy;
    private string? controlMessage;
    private int failures;
    private CancellationTokenSource? polling;
    private readonly SemaphoreSlim wake = new(0);
    private DateTimeOffset? lastScanAt;
    private bool radarWhenReady;

    // First open: the record lives in the account's state; the setup window only draws it.
    private string? statePath;
    private SetupRecord setup = SetupRecord.Finished;
    private readonly ILoginItem loginItem = new StartupLoginItem();
    private LoginState login = LoginState.Unavailable;
    private string? otherCopy;
    private bool loginBusy, loginError, openFailed;

    // Settings.
    // Where updates stand. It is only ever replaced whole, after any await, so a change made meanwhile is never lost.
    private UpdateState update = new();
    // The download under way, which Cancel and Quit stop.
    private CancellationTokenSource? downloading;
    private bool updateChoosing, settingsLoginError;
    private string? settingsError;
    private string? shownPortConflict;
    // The port move asked from Settings that the engine has not answered yet.
    private PortMove? portMove;
    private bool askingMove;
    private DateTimeOffset nextAutomaticCheck = DateTimeOffset.MinValue;

    // The update window: the person's switch and Laters, a release an automatic check found that waits to be shown, and
    // the window while it is open.
    private UpdateWindowRecord windowRecord = new();
    private string? foundRelease;
    private UpdateWindow? updateWindow;

    // A source run's simulated press waits for the engine as a person would, and leaves a failure on screen a moment.
    private static readonly TimeSpan SimulatedReadyPatience = TimeSpan.FromMinutes(2), SimulatedPoll = TimeSpan.FromMilliseconds(500),
                                     SimulatedLook = TimeSpan.FromSeconds(4);

    public TrayApp(Exception? failure, bool atLogin)
    {
        copy = new NativeCopy(Native.Option("--language"));
        flyout = new FlyoutWindow(copy);
        dispatcher = flyout.DispatcherQueue;
        flyout.OpenRadar += async () => { flyout.Hide(); await OpenRadarAsync(BrowserRoute.Radar); };
        flyout.Open += async route => { flyout.Hide(); await OpenRadarAsync(route); };
        flyout.Restart += async () => await StartAsync();
        flyout.OpenSettings += () => { flyout.Hide(); OpenSettings(); };
        flyout.Scan += async action => await ScanAsync(action);
        flyout.Pause += async action => await PauseAsync(action);
        flyout.QuitRequested += async () => await QuitAsync();
        flyout.UpdateRequested += async () => await UpdateNowAsync();
        flyout.CancelUpdateRequested += CancelUpdate;
        flyout.Undo += async () => { flyout.Hide(); await UndoUpdateAsync(); };
        flyout.CheckUpdates += async () => { flyout.Hide(); OpenSettings(); await CheckUpdatesAsync(manual: true); };
        // A quit closes the flyout's window, so it never runs inside one of that window's messages: Windows' end and the
        // icon's menu ask for it, and the dispatcher runs it once the message is answered.
        try
        {
            sessionEnd = new SessionEnd(flyout.Handle, StopForSessionEnd);
            sessionEnd.Ending += () => dispatcher.TryEnqueue(async () => await QuitAsync());
        }
        catch (Exception error) { Debug.WriteLine(error); }
        try
        {
            tray = new TrayIcon(flyout.Handle, Menu);
            tray.Selected += Selected;
            tray.DoubleClicked += () => { flyout.Hide(); RunDefault(); };
            tray.Chosen += command => dispatcher.TryEnqueue(async () => await ChooseAsync(command));
            tray.Appeared += () => dispatcher.TryEnqueue(flyout.Dock);
            tray.Missing += () => dispatcher.TryEnqueue(() => { if (!flyout.Standalone) flyout.ShowStandalone(); });
        }
        catch (Exception error)
        {
            tray = null;
            Debug.WriteLine(error);
        }
        // The summary's clocks move while the flyout is open; nothing is read from the engine here.
        clock = dispatcher.CreateTimer();
        clock.Interval = TimeSpan.FromSeconds(1);
        clock.Tick += (_, _) =>
        {
            if (flyout.IsOpen) RenderFlyout();
            if (!closed) alerts?.ShowWaiting();
        };
        clock.Start();

        try
        {
            if (failure is not null) throw failure;
            var source = Native.Option("--source-root");
            var state = Native.Option("--state");
            var fixture = Native.Flag("--synthetic-fixture");
            if (source is not null && state is null) throw new IOException("Source trials require an explicit synthetic state directory.");
            configuration = source is null
                ? EngineConfiguration.Packaged(Path.Combine(AppContext.BaseDirectory, "Resources"), state, fixture)
                : EngineConfiguration.Source(source, state!, fixture);
            engine = new EngineSession(configuration);
            simulation = SimulatedUpdate.For(configuration, Native.Option("--simulate-update"));
            updates = simulation is null ? UpdateCoordinator.For(configuration) : new UpdateCoordinator(simulation, simulation);
            engine.Changed += snapshot => dispatcher.TryEnqueue(() => Render(snapshot));
            statePath = configuration.State;
            alerts = new Alerts(EngineAlerts.Folder(configuration.State));
            setup = SetupStore.Read(configuration.State);
            windowRecord = UpdateWindowStore.Read(configuration.State);
            Render(engine.Snapshot);
            // A simulated update is looked at in Settings, which opens with it.
            if (simulation is not null) OpenSettings();
            // Nothing runs before Continue on Welcome; after that the engine starts at every open.
            if (!SetupFlow.EngineHeld(setup)) _ = StartAsync();
            switch (Companion.AtLaunch(setup, atLogin))
            {
                case LaunchAction.Setup: _ = OpenSetupAsync(); break;
                case LaunchAction.RadarWhenReady: radarWhenReady = true; break;
            }
        }
        catch (Exception error)
        {
            launchFailure = error.Message;
            RenderFlyout();
            OpenSettings();
        }
        // Without the icon the flyout keeps a frame and stays open, and closing it quits; an icon that appears later, once
        // Explorer's taskbar takes it, docks the flyout again, and one lost for good after Explorer restarts frames it.
        if (tray is not { Shown: true }) flyout.ShowStandalone();
    }

    /// <summary>A second start of the app, redirected here: Start and the icon's default command do the same.</summary>
    public void Reactivated(bool atLogin)
    {
        if (!atLogin) RunDefault();
    }

    /// <summary>The app's whole state at this moment, which every surface is drawn from.</summary>
    private AppState State() => new(engine?.Snapshot, launchFailure, setup,
        updates is null ? update with { Facts = UpdateFacts.Unavailable } : update, DateTimeOffset.Now, scanStatus, requested, lastScanAt);

    private Surfaces Surfaces() => AppSurfaces.Of(copy, State());

    private IReadOnlyList<MenuEntry> Menu() => Surfaces().Menu;

    private void Selected(int x, int y)
    {
        if (engine is not null && !setup.Complete)
        {
            _ = OpenSetupAsync();
            return;
        }
        if (flyout.IsOpen || flyout.JustHid)
        {
            flyout.Hide();
            return;
        }
        // A request's outcome belongs to the moment it was made; a new look starts clean.
        if (!controlBusy) controlMessage = null;
        RenderFlyout();
        flyout.ShowNear(x, y);
        Wake();
    }

    private void RunDefault()
    {
        if (engine is null) { OpenSettings(); return; }
        switch (Surfaces().Default)
        {
            case DefaultCommand.Setup:
                _ = OpenSetupAsync();
                break;
            case DefaultCommand.Settings:
                OpenSettings();
                break;
            default:
                if (TrayModel.For(engine.Snapshot).CanOpenRadar) _ = OpenRadarAsync(BrowserRoute.Radar);
                else radarWhenReady = true;
                break;
        }
    }

    private async Task ChooseAsync(MenuCommand command)
    {
        switch (command)
        {
            case MenuCommand.OpenRadar: await OpenRadarAsync(BrowserRoute.Radar); break;
            case MenuCommand.ScanNow: await ScanAsync(ScanAction.Start); break;
            case MenuCommand.StopScan: await ScanAsync(ScanAction.Stop); break;
            case MenuCommand.Settings: OpenSettings(); break;
            case MenuCommand.Restart: await StartAsync(); break;
            case MenuCommand.FinishSetup: await OpenSetupAsync(); break;
            case MenuCommand.Quit: await QuitAsync(); break;
            case MenuCommand.Update: await UpdateNowAsync(); break;
            case MenuCommand.Undo: await UndoUpdateAsync(); break;
            default:
                if (Companion.Pause(command) is { } pause) await PauseAsync(pause);
                break;
        }
    }

    private void Render(EngineSnapshot snapshot)
    {
        if (closed) return;
        if (snapshot.State == EngineState.Ready)
        {
            if (polling is null)
            {
                polling = new CancellationTokenSource();
                _ = PollAsync(polling.Token);
            }
        }
        else
        {
            polling?.Cancel();
            polling = null;
            scanStatus = null;
            failures = 0;
        }
        (int Port, PortMoveOutcome Outcome, int? Suggested)? answered = null;
        if (portMove is { } asked && PortSetting.Outcome(snapshot, asked, Seconds(), out var suggested) is var outcome
            && outcome != PortMoveOutcome.Waiting)
        {
            portMove = null;
            answered = (asked.Port, outcome, suggested);
        }
        RenderFlyout();
        RenderSetup();
        RenderSettings();
        // After the card is drawn without the move, so the controls the answer focuses are enabled again.
        if (answered is { } done) settings?.ShowMoveOutcome(done.Outcome, done.Port, done.Suggested);
        var conflict = snapshot.Port is { Conflict: true } blocked ? $"{blocked.Marker}:{blocked.Blocked}" : null;
        if (conflict != shownPortConflict)
        {
            shownPortConflict = conflict;
            if (conflict is not null) OpenSettings();
        }
        if (radarWhenReady && setup.Complete && Companion.WhenSettled(snapshot) is { } settled)
        {
            radarWhenReady = false;
            if (settled == DefaultCommand.OpenRadar) _ = OpenRadarAsync(BrowserRoute.Radar);
            else OpenSettings();
        }
        // Automatic checks go through the engine's own rules: none without the choice, at most one a day.
        if (snapshot.State == EngineState.Ready && DateTimeOffset.Now >= nextAutomaticCheck)
        {
            nextAutomaticCheck = DateTimeOffset.Now + AboutPanel.AutomaticInterval;
            _ = CheckUpdatesAsync(manual: false);
        }
    }

    private void RenderFlyout()
    {
        if (closed) return;
        if (scanStatus?.Presentation.LastScanAt is { } last) lastScanAt = last;
        var view = Surfaces().Flyout;
        tray?.Show(view.Badge, view.Tooltip);
        flyout.Render(view, controlMessage is null ? null : copy[controlMessage]);
        RenderUpdateWindow();
    }

    /// <summary>Opens a found release's window once nothing holds it back, keeps an open one current, and closes it once it
    /// has nothing to show or its switch is turned off.</summary>
    private void RenderUpdateWindow()
    {
        if (closed) return;
        var state = State();
        if (updateWindow is { } open)
        {
            if (UpdateWindowRules.Stale(copy, state, windowRecord)) open.Close();
            else if (UpdateWindowRules.View(copy, state) is { } current) open.Render(current);
            return;
        }
        if (foundRelease is not { } found) return;
        var decision = UpdateWindowRules.Decide(state, windowRecord, found, setupWindow is not null);
        if (decision == UpdateWindowDecision.Hold) return;
        foundRelease = null;
        if (decision == UpdateWindowDecision.Open && UpdateWindowRules.View(copy, state) is { } view) ShowUpdateWindow(view);
    }

    private void ShowUpdateWindow(UpdateWindowView view)
    {
        // The window is a notice: one Windows cannot build or refuses to show must not take the tray and the engine with it.
        UpdateWindow window;
        try { window = new UpdateWindow(copy); }
        catch (Exception error)
        {
            Debug.WriteLine(error);
            return;
        }
        window.Later += () =>
        {
            // Later sets aside the version the window acts on, which a failed older update may name.
            if (UpdateWindowRules.View(copy, State()) is { } shown) SaveWindowRecord(windowRecord.Later(shown.Version, DateTimeOffset.Now));
            window.Close();
        };
        window.Update += async () => await UpdateNowAsync();
        window.Cancel += CancelUpdate;
        window.Notes += () =>
        {
            if (UpdateWindowRules.View(copy, State())?.Page is { } page) Launch(page);
        };
        window.Closed += (_, _) =>
        {
            if (updateWindow == window) updateWindow = null;
        };
        updateWindow = window;
        try
        {
            window.Render(view);
            window.Present();
        }
        catch (Exception error)
        {
            Debug.WriteLine(error);
            updateWindow = null;
            try { window.Close(); }
            catch (Exception closing) { Debug.WriteLine(closing); }
        }
    }

    private void SaveWindowRecord(UpdateWindowRecord record)
    {
        windowRecord = record;
        if (statePath is null) return;
        try { UpdateWindowStore.Write(statePath, record); }
        catch (Exception error) { Debug.WriteLine(error); }
    }

    // Settings.

    private void OpenSettings()
    {
        flyout.Hide();
        if (settings is null)
        {
            var history = statePath ?? "";
            var licence = configuration is null ? null : Path.Combine(configuration.Resources, "LICENSE");
            var window = new SettingsWindow(copy, AboutPanel.Version(configuration?.Version ?? "", Native.PackageVersion()), history,
                                            configuration is not { Store: true }, licence is not null && File.Exists(licence),
                                            BrowserPort.Preferred(configuration is { Store: true }));
            window.Restart += async () => await StartAsync();
            window.PortSelected += async port =>
            {
                try
                {
                    if (engine is null) throw new IOException("The engine is not available.");
                    window.ShowPortError(null);
                    await engine.ChoosePortAsync(port);
                }
                catch (Exception error) when (error is IOException or InvalidOperationException)
                {
                    Debug.WriteLine(error);
                    // A window closed while the choice was on its way has no controls left to show it in.
                    if (settings == window)
                        window.ShowPortError(copy.Format("panel-port-failed", ("port", port.ToString(copy.Culture))));
                }
            };
            window.PortMoveRequested += async port =>
            {
                // The card stays enabled until the move is handed over; a press meanwhile is the same request again.
                if (askingMove || portMove is not null) return;
                askingMove = true;
                try
                {
                    if (engine is null) throw new IOException("The engine is not available.");
                    portMove = await engine.MovePortAsync(port);
                    RenderSettings();
                }
                catch (Exception error) when (error is IOException or InvalidOperationException)
                {
                    Debug.WriteLine(error);
                    if (settings == window) window.ShowMoveOutcome(PortMoveOutcome.Failed, port, null);
                }
                finally { askingMove = false; }
            };
            window.Undo += async () => await UndoUpdateAsync();
            window.OpenLogs += () => OpenFolder(statePath is null ? null : Path.Combine(statePath, "logs"));
            window.OpenHistory += () => OpenFolder(statePath);
            window.OpenLicences += () => { if (licence is not null) Launch(licence); };
            window.OpenStartupApps += () => Launch("ms-settings:startupapps");
            window.CheckUpdates += async () => await CheckUpdatesAsync(manual: true);
            window.UpdateNow += async () => await UpdateNowAsync();
            window.CancelUpdate += CancelUpdate;
            window.AutomaticChanged += async automatic => await ChooseAutomaticAsync(automatic);
            window.WindowChanged += shows =>
            {
                SaveWindowRecord(windowRecord with { Shows = shows });
                RenderSettings();
                RenderUpdateWindow();
            };
            window.LoginChanged += async enabled => await SetLoginAsync(enabled);
            window.Open += async route => await OpenRadarAsync(route);
            window.Closed += (_, _) => settings = null;
            settings = window;
            _ = RefreshSettingsAsync();
        }
        RenderSettings();
        settings.Activate();
    }

    private async Task RefreshSettingsAsync()
    {
        login = await loginItem.ReadAsync();
        await ReadUpdateAsync();
        otherCopy = await ReadOtherCopyAsync();
        RenderSettings();
    }

    /// <summary>Whether Windows has the other channel's copy installed, asked each time Settings refreshes since either
    /// can be installed or removed while this one runs. A question Windows does not answer shows nothing.</summary>
    private async Task<string?> ReadOtherCopyAsync()
    {
        if (configuration is null || OtherCopy.Of(configuration.Resources) is not { } other) return null;
        try { return await Task.Run(() => OtherCopy.Notice(copy, other, OtherCopy.InstalledForUser)); }
        catch (Exception error) when (error is System.Runtime.InteropServices.COMException or UnauthorizedAccessException)
        {
            Debug.WriteLine(error);
            return null;
        }
    }

    private void RenderSettings()
    {
        if (closed || settings is null) return;
        var snapshot = engine?.Snapshot;
        var surfaces = Surfaces();
        settings.Render(new SettingsState(
            surfaces.Problem,
            update.UndoFailure ?? snapshot?.Diagnostic ?? launchFailure,
            surfaces.Updates,
            AboutPanel.Login(login, loginBusy),
            settingsLoginError,
            snapshot is not null && TrayModel.For(snapshot).CanOpenRadar,
            updateChoosing,
            settingsError is null ? null : copy[settingsError],
            windowRecord.Shows,
            snapshot is null ? null : PortSetting.Card(snapshot, portMove, BrowserPort.Preferred(configuration is { Store: true })),
            otherCopy));
    }

    // The clock the engine session's move grace runs on. A move's Since is when the session's grace for it began, so the
    // card gives up on an unanswered move when that grace ends.
    private static double Seconds() => EngineSession.AwakeSeconds();

    private async Task SetLoginAsync(bool enabled)
    {
        loginBusy = true;
        settingsLoginError = false;
        RenderSettings();
        try { login = await loginItem.SetAsync(enabled); }
        catch (Exception error)
        {
            settingsLoginError = true;
            login = await loginItem.ReadAsync();
            Debug.WriteLine(error);
        }
        loginBusy = false;
        RenderSettings();
    }

    private async Task CheckUpdatesAsync(bool manual)
    {
        if (updates is null || update.Checking || update.Run is { InProgress: true }) return;
        // A check asked for by hand starts a new look: the last update's result or failure gives way to what it finds.
        if (manual) update = update with { Run = null };
        if (!manual)
        {
            // Without the choice, an automatic check would only be refused; read the kept state instead.
            try
            {
                if (update.Facts is null)
                {
                    var kept = await updates.StatusAsync();
                    update = update with { Facts = kept };
                }
            }
            catch (Exception error) { Debug.WriteLine(error); return; }
            if (update.Facts is not { Available: true, Automatic: true }) { RenderSettings(); return; }
        }
        update = update with { Checking = manual };
        RenderSettings();
        try
        {
            var (facts, status) = await updates.CheckNowAsync(manual);
            update = update with { Facts = facts, LastResult = status is "up-to-date" or "offered" or "failed" or "rate-limited" ? status : update.LastResult };
            if (UpdateWindowRules.Found(manual, status, facts) is { } found) foundRelease = found;
        }
        catch (Exception error)
        {
            if (manual) update = update with { LastResult = "failed" };
            Debug.WriteLine(error);
        }
        update = update with { Checking = false };
        RenderSettings();
        RenderUpdateWindow();
    }

    private async Task ChooseAutomaticAsync(bool automatic)
    {
        if (updates is null) return;
        updateChoosing = true;
        RenderSettings();
        try
        {
            await updates.ConsentAsync(automatic, AboutPanel.ConsentText(), AboutPanel.ConsentLanguage);
            var facts = await updates.StatusAsync();
            update = update with { Facts = facts };
        }
        catch (Exception error) { Debug.WriteLine(error); }
        updateChoosing = false;
        RenderSettings();
        if (automatic && update.Facts is { Automatic: true }) await CheckUpdatesAsync(manual: false);
    }

    /// <summary>Update, the only press an update needs: download and verify the offered version, then let Windows replace
    /// this version with it and open it again. A download or a switch that fails leaves this version running. A press
    /// from a surface drawn before the state changed does nothing unless the offer can still be installed.</summary>
    private async Task UpdateNowAsync()
    {
        if (engine is null || updates is null || State().Update.Installable is not { } version) return;
        using var cancel = new CancellationTokenSource();
        downloading = cancel;
        update = update with { Run = new UpdateRun(UpdateStep.Downloading, version) };
        RenderUpdate();
        var progress = new Progress<(long Received, long Total)>(counted =>
        {
            // A report can land after the attempt it came from has paused; the bytes it counts are still here.
            if (update.Run is not { Step: UpdateStep.Downloading or UpdateStep.Paused } run || run.Version != version) return;
            update = update with { Run = run with { Received = counted.Received, Total = counted.Total } };
            RenderUpdate();
        });
        string? package = null;
        try
        {
            for (var attempt = 0; ; attempt++)
            {
                var reply = await updates.DownloadAsync(progress, cancel.Token);
                (var run, package) = UpdateRun.Downloaded(reply, version, update.Run);
                update = update with { Run = run };
                if (run.Step != UpdateStep.Paused) break;
                // A lost connection waits for the network, then resumes from the bytes already here.
                RenderUpdate();
                await Reconnection.WaitAsync(Reconnection.Delay(attempt), cancel.Token);
                if (update.Run is { } paused) update = update with { Run = paused with { Step = UpdateStep.Downloading } };
                RenderUpdate();
            }
        }
        catch (OperationCanceledException) when (cancel.IsCancellationRequested)
        {
            // Cancel leaves the offer as it was; the bytes downloaded stay for the next Update.
            (update, package) = (update with { Run = null }, null);
        }
        catch (Exception error)
        {
            Debug.WriteLine(error);
            (update, package) = (update with { Run = UpdateRun.Broken(version, update.Run) }, null);
        }
        finally { downloading = null; }
        if (quitting || sessionEnding.IsCancellationRequested) return;
        RenderUpdate();
        if (package is null) return;
        try
        {
            // Windows installs while this version stays open, then closes it and opens the new one.
            await updates.ApplyAsync(engine, package, new Progress<int>(percent =>
            {
                if (update.Run is { Step: UpdateStep.Installing } run) update = update with { Run = run with { Percent = percent } };
                RenderUpdate();
            }), sessionEnding.Token);
        }
        catch (OperationCanceledException) when (sessionEnding.IsCancellationRequested)
        {
            // Windows is ending the session: the engine is stopped and nothing was recorded, so the next start carries on.
            return;
        }
        catch (Exception error)
        {
            Debug.WriteLine(error);
            update = update with { Run = new UpdateRun(UpdateStep.InstallFailed, version, Reason: error.Message) };
            RenderUpdate();
            // The switch stopped the engine first; nothing was installed, so this version carries on.
            await StartAsync();
            return;
        }
        // Still open: the start asks Windows what it did, and carries on only if it installed nothing.
        await AwaitCloseAsync(async () =>
        {
            update = update with { Run = null };
            await StartAsync();
        });
    }

    private void CancelUpdate() => downloading?.Cancel();

    private void RenderUpdate()
    {
        RenderFlyout();
        RenderSettings();
    }

    /// <summary>Undo, from a failed update. A press from a surface drawn before the state changed does nothing unless the
    /// update can still be undone.</summary>
    private async Task UndoUpdateAsync()
    {
        if (engine is null || updates is null || sessionEnding.IsCancellationRequested || !State().CanUndo) return;
        // The press is answered at once, before anything is asked, and a second press meanwhile does nothing. Windows
        // takes a while to put the previous package back, then closes this version and opens that one, whose start
        // restores the database.
        update = update with
        {
            Returning = true, ReturningTo = update.Facts?.Last?.From ?? update.ReturningTo, ReturnPercent = null, UndoFailure = null,
            UndoGone = false,
        };
        settingsError = null;
        RenderUpdate();
        try
        {
            try
            {
                var facts = await updates.StatusAsync();
                update = update with { Facts = facts, ReturningTo = facts.Last?.From ?? update.ReturningTo };
            }
            catch (Exception error) { Debug.WriteLine(error); }
            RenderUpdate();
            await updates.ReturnToPreviousAsync(engine, new Progress<int>(percent =>
            {
                update = update with { ReturnPercent = percent };
                RenderUpdate();
            }), sessionEnding.Token);
        }
        catch (OperationCanceledException) when (sessionEnding.IsCancellationRequested)
        {
            return;
        }
        catch (Exception error)
        {
            // Refused or failed: the banner says so with Try again, and the reason shows below it.
            update = update with { Returning = false, UndoFailure = error.Message, UndoGone = error is UpdateRefused { Kind: "missing" } };
            // Whether the update is still failed, and open to a newer release, is the journal's to say.
            await ReadUpdateAsync();
            if (update.ReturningTo is null) settingsError = "engine-refused";
            Debug.WriteLine(error);
            RenderUpdate();
            return;
        }
        // Still open: the Undo is no longer on its way, and is offered again.
        await AwaitCloseAsync(() =>
        {
            update = update with { Returning = false };
            RenderUpdate();
            return Task.CompletedTask;
        });
    }

    /// <summary>Windows closes this version once it has put another in its place, and opens that one. Should this version
    /// still be open after <see cref="UpdateCoordinator.CloseGrace"/>, <paramref name="stillOpen"/> decides what it does
    /// next, so no state waits for a close that is not coming.</summary>
    private async Task AwaitCloseAsync(Func<Task> stillOpen)
    {
        await Task.Delay(UpdateCoordinator.CloseGrace);
        if (!quitting && !closed) await stillOpen();
    }

    // First open.

    private void SaveSetup(SetupRecord record)
    {
        var held = SetupFlow.EngineHeld(setup);
        setup = record;
        try { if (statePath is not null) SetupStore.Write(statePath, record); }
        catch (Exception error) { Debug.WriteLine(error); }
        if (held && !SetupFlow.EngineHeld(record)) _ = StartAsync();
        RenderSetup();
        RenderFlyout();
    }

    private async Task OpenSetupAsync()
    {
        if (engine is null) return;
        flyout.Hide();
        if (setupWindow is null)
        {
            var window = new SetupWindow(copy);
            window.Primary += async () => await SetupPrimaryAsync();
            window.Secondary += async () => await SetupSecondaryAsync();
            window.Back += () => SaveSetup(setup with { Step = SetupFlow.Previous(setup.Step) });
            window.Later += () => setupWindow?.Close();
            window.LoginChanged += async enabled => await ChooseLoginAsync(enabled);
            window.OpenLoginSettings += () => Launch("ms-settings:startupapps");
            window.OpenTaskbarSettings += () => Launch("ms-settings:taskbar");
            window.Closed += (_, _) =>
            {
                setupWindow = null;
                if (engine is not null) SaveSetup(SetupFlow.Close(setup, engine.Snapshot));
                // A release found while setup was open waited for it.
                RenderUpdateWindow();
            };
            setupWindow = window;
        }
        SaveSetup(SetupFlow.Resume(setup));
        setupWindow.Activate();
        login = await loginItem.ReadAsync();
        RenderSetup();
    }

    private void RenderSetup()
    {
        if (closed || setupWindow is null || engine is null) return;
        setupWindow.Render(SetupFlow.Page(setup, engine.Snapshot, login, loginBusy),
            SetupFlow.SwitchOn(setup, login), loginError, openFailed);
    }

    private async Task SetupPrimaryAsync()
    {
        if (engine is null) return;
        if (setup.Step == SetupStep.Preparing && engine.Snapshot.State == EngineState.Attention)
        {
            await StartAsync();
            return;
        }
        if (setup.Step is SetupStep.Login or SetupStep.Done)
        {
            await LeaveSetupAsync(openRadar: true);
            return;
        }
        loginBusy = true;
        RenderSetup();
        var (record, state, failed) = await SetupFlow.ContinueAsync(setup, engine.Snapshot, login, loginItem);
        loginBusy = false;
        login = state;
        loginError = failed;
        SaveSetup(record);
    }

    private async Task SetupSecondaryAsync()
    {
        if (setup.Step == SetupStep.Preparing)
        {
            OpenFolder(statePath is null ? null : Path.Combine(statePath, "logs"));
            return;
        }
        await LeaveSetupAsync(openRadar: false);
    }

    /// <summary>Open Radar or Not now on the last page: the start-with-Windows choice registers first, and a refusal
    /// keeps the page. Completion comes before the browser, so a browser that does not open leaves setup complete and
    /// offers another try.</summary>
    private async Task LeaveSetupAsync(bool openRadar)
    {
        if (engine is null) return;
        loginBusy = true;
        openFailed = false;
        RenderSetup();
        var (record, state, failed) = await SetupFlow.ContinueAsync(setup with { Step = SetupStep.Login }, engine.Snapshot, login, loginItem);
        loginBusy = false;
        login = state;
        loginError = failed;
        if (failed) { SaveSetup(setup); return; }
        var (finished, complete) = SetupFlow.Finish(record, engine.Snapshot);
        SaveSetup(finished);
        if (!complete) return;
        if (!openRadar) { setupWindow?.Close(); return; }
        try
        {
            Launch((await engine.BrowserUriAsync(BrowserRoute.Radar)).AbsoluteUri);
            setupWindow?.Close();
        }
        catch (Exception error)
        {
            openFailed = true;
            Debug.WriteLine(error);
            RenderSetup();
        }
    }

    private async Task ChooseLoginAsync(bool enabled)
    {
        loginBusy = true;
        RenderSetup();
        var (record, state, failed) = await SetupFlow.ChooseLoginAsync(setup, enabled, loginItem);
        loginBusy = false;
        login = state;
        loginError = failed;
        SaveSetup(record);
    }

    // The engine and the scan.

    private async Task StartAsync()
    {
        if (engine is null || updates is null || sessionEnding.IsCancellationRequested) return;
        // Settles an update the previous run began before anything opens the database.
        try
        {
            // Read first, so a version that is the update's new one says it is finishing the update while it prepares.
            // Opened while its own update is still applying: only Windows knows whether it is installing it, or has. Once
            // it has, the new version settles the update, and this one keeps its engine closed. A failed read settles
            // nothing.
            if (!await updates.MaySettleAsync(Native.PackageName(), facts => { update = update with { Facts = facts }; RenderUpdate(); },
                    run => { update = update with { Run = run }; RenderUpdate(); }, sessionEnding.Token))
                return;
            var phase = await updates.StartAsync(engine, sessionEnding.Token);
            // How the update ended, or the undo under way, comes from its journal, as every later open reads it.
            if (phase is "failed" or "recovering" or "complete" or "recovered" or "preparing") await ReadUpdateAsync();
            if (phase is "failed" or "recovering")
            {
                // Opened with the Undo unfinished: Windows may have refused the previous version, so it is offered again.
                update = update with { FoundFailed = true, ReturningTo = phase == "recovering" ? update.Facts?.Last?.From : update.ReturningTo };
                OpenSettings();
            }
            RenderUpdate();
            await PressSimulationAsync();
        }
        catch (OperationCanceledException) when (sessionEnding.IsCancellationRequested)
        {
        }
        catch (Exception error)
        {
            controlMessage = "engine-refused";
            settingsError = "engine-refused";
            Debug.WriteLine(error);
            // A Radar asked for at launch would wait for an engine that is not coming; Settings says why instead.
            if (radarWhenReady) { radarWhenReady = false; OpenSettings(); }
            RenderFlyout();
            RenderSettings();
        }
    }

    /// <summary>Reads where updates stand; a failed read keeps what was known.</summary>
    private async Task ReadUpdateAsync()
    {
        if (updates is null) return;
        try
        {
            var facts = await updates.StatusAsync();
            update = update with { Facts = facts };
        }
        catch (Exception error) { Debug.WriteLine(error); }
    }

    /// <summary>A source run's simulated update presses what its scenario follows, once, as a person would: Update with the
    /// radar running, Undo once the failure has been on screen.</summary>
    private async Task PressSimulationAsync()
    {
        if (engine is null || simulation?.Press is not { } press || simulationPressed) return;
        simulationPressed = true;
        if (press == "undo")
        {
            await Task.Delay(SimulatedLook);
            _ = UndoUpdateAsync();
            return;
        }
        var giveUp = DateTimeOffset.Now + SimulatedReadyPatience;
        while (engine.Snapshot.State != EngineState.Ready && DateTimeOffset.Now < giveUp) await Task.Delay(SimulatedPoll);
        _ = UpdateNowAsync();
    }

    /// <summary>Reads the status quickly while a scan runs and the flyout is open, slowly otherwise; opening the
    /// flyout reads it at once.</summary>
    private async Task PollAsync(CancellationToken stop)
    {
        while (!stop.IsCancellationRequested)
        {
            await RefreshAsync(stop);
            var active = scanStatus?.Presentation.Activity is EngineActivity.Scanning or EngineActivity.Updating
                || scanStatus?.Presentation.Queued is not null;
            try { await wake.WaitAsync(ScanPanel.PollDelay(flyout.IsOpen, active, failures), stop); }
            catch (OperationCanceledException) { return; }
        }
    }

    private async Task RefreshAsync(CancellationToken stop = default)
    {
        if (engine?.Snapshot.State != EngineState.Ready) return;
        try
        {
            using var client = engine.Connect();
            var status = await ScanStatus.ReadAsync(client, stop);
            if (stop.IsCancellationRequested) return;
            scanStatus = status;
            failures = 0;
        }
        catch (Exception error) when (!stop.IsCancellationRequested)
        {
            failures++;
            scanStatus = null;
            Debug.WriteLine(error);
        }
        RenderFlyout();
    }

    private async Task ScanAsync(ScanAction action)
    {
        if (engine is null || controlBusy) return;
        controlBusy = true;
        requested = action;
        controlMessage = null;
        RenderFlyout();
        try
        {
            using var client = engine.Connect();
            controlMessage = await ScanControl.PerformAsync(client, action);
        }
        catch (ControlStateChangedException) { controlMessage = "scan-state-changed"; }
        catch (EngineConflictException) { controlMessage = "scan-refused"; }
        catch (Exception error) { controlMessage = "scan-unconfirmed"; Debug.WriteLine(error); }
        // The request stays on the button until the engine's own state is read back.
        await RefreshAsync();
        controlBusy = false;
        requested = null;
        RenderFlyout();
        Wake();
    }

    private async Task PauseAsync(PauseAction action)
    {
        if (engine is null || controlBusy) return;
        controlBusy = true;
        controlMessage = "scan-sending";
        RenderFlyout();
        try
        {
            using var client = engine.Connect();
            await ScanControl.PauseAsync(client, action, ScanControl.LocalTimezone(), () => DateTimeOffset.UtcNow);
            controlMessage = action == PauseAction.Resume ? "pause-resumed" : "pause-confirmed";
        }
        catch (ControlStateChangedException) { controlMessage = "pause-state-changed"; }
        catch (EngineConflictException) { controlMessage = "pause-refused"; }
        catch (Exception error) { controlMessage = "pause-unconfirmed"; Debug.WriteLine(error); }
        await RefreshAsync();
        controlBusy = false;
        RenderFlyout();
    }

    private void Wake()
    {
        if (wake.CurrentCount == 0) wake.Release();
    }

    private async Task OpenRadarAsync(BrowserRoute route)
    {
        try
        {
            if (engine is not null) Launch((await engine.BrowserUriAsync(route)).AbsoluteUri);
        }
        catch (Exception error)
        {
            controlMessage = "setup-browser-error";
            settingsError = "setup-browser-error";
            Debug.WriteLine(error);
            RenderFlyout();
            RenderSettings();
        }
    }

    private void OpenFolder(string? folder)
    {
        if (folder is null) return;
        // Logs appear with the engine's first run; until then the state folder is the nearest real place.
        Launch(Directory.Exists(folder) ? folder : statePath ?? folder);
    }

    private static void Launch(string target)
    {
        try { Process.Start(new ProcessStartInfo(target) { UseShellExecute = true }); }
        catch (Exception error) { Debug.WriteLine(error); }
    }

    /// <summary>The engine's stop when Windows ends the app, which <see cref="SessionEnd"/> waits for before it answers
    /// Windows; the quit that follows finds the engine stopped.</summary>
    private Task StopForSessionEnd()
    {
        sessionEnding.Cancel();
        var stop = engine?.StopAsync() ?? Task.CompletedTask;
        try { downloading?.Cancel(); }
        catch (ObjectDisposedException) { }
        return stop;
    }

    /// <summary>Quit stops the engine; the app stays if the engine did not stop, with the reason in Settings. When Windows
    /// ends the app, even during a Quit already under way, <see cref="SessionEnd"/> bounds the wait and the app closes.</summary>
    private async Task QuitAsync()
    {
        if (quitting) return;
        quitting = true;
        downloading?.Cancel();
        try
        {
            if (engine is not null)
            {
                var stop = engine.StopAsync();
                await (sessionEnd is null ? stop : sessionEnd.AwaitStopAsync(stop));
            }
        }
        catch (Exception error) { Debug.WriteLine(error); }
        var engineStillRunning = engine?.OwnsEngine == true;
        if (!(sessionEnd?.Closes(engineStillRunning) ?? !engineStillRunning))
        {
            quitting = false;
            settingsError = "host-stop-failed";
            OpenSettings();
            return;
        }
        polling?.Cancel();
        closed = true;
        clock.Stop();
        setupWindow?.Close();
        settings?.Close();
        updateWindow?.Close();
        tray?.Dispose();
        tray = null;
        sessionEnd?.Dispose();
        sessionEnd = null;
        flyout.CloseForQuit();
        Application.Current.Exit();
    }
}
