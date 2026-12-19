using Microsoft.UI.Windowing;
using Microsoft.UI.Xaml;
using Microsoft.UI.Xaml.Automation;
using Microsoft.UI.Xaml.Controls;
using Microsoft.UI.Xaml.Input;
using RoleBand.EngineHost;
using Windows.Graphics;

namespace RoleBand.App;

/// <summary>What the Settings window shows at one moment.</summary>
internal sealed record SettingsState(
    SettingsProblem? Problem,
    string? Diagnostic,
    UpdateRow Update,
    LoginRow Login,
    bool LoginError,
    bool CanOpenRadar,
    bool Choosing,
    string? Error,
    bool ShowsWindow,
    PortCard? Port = null,
    string? OtherCopy = null);

/// <summary>The Settings window: resizable, opened from the flyout's gear, the menu, or Details. Closing it
/// never quits. It draws <see cref="SettingsState"/> and reports presses.</summary>
public sealed partial class SettingsWindow : Window
{
    private readonly NativeCopy copy;
    private bool rendering;
    // The problem last shown, so only a new one moves focus or is announced; and a press to focus once the window is
    // active, for a problem shown before it was.
    private string? renderedProblem;
    private Control? focusOnActivate;
    private BrowserPortState? port;
    private bool focusPortAfterReady;

    public event Action? Restart, Undo, OpenLogs, OpenHistory, CheckUpdates, UpdateNow, CancelUpdate, OpenStartupApps, OpenLicences;
    public event Action<bool>? AutomaticChanged, LoginChanged, WindowChanged;
    public event Action<BrowserRoute>? Open;
    public event Action<int>? PortSelected, PortMoveRequested;
    // The port card's editor is open; and the caption last shown, so a move that lands is read aloud once.
    private bool editingPort;
    private string? shownPortCaption, placedText;

    /// <param name="historyKept">Whether the history stays when the app is uninstalled: the GitHub copy's does, the Store
    /// copy's is deleted with its package.</param>
    /// <param name="preferredPort">This copy's default port, which the port card offers to go back to.</param>
    internal SettingsWindow(NativeCopy copy, string version, string history, bool historyKept, bool licences, int preferredPort)
    {
        InitializeComponent();
        this.copy = copy;
        Title = copy["windows-settings-title"];
        Native.Dress(this, AppMark);
        var scale = Native.ScaleOf(WinRT.Interop.WindowNative.GetWindowHandle(this));
        var size = new SizeInt32((int)(720 * scale), (int)(820 * scale));
        var work = DisplayArea.GetFromWindowId(AppWindow.Id, DisplayAreaFallback.Primary).WorkArea;
        size = new SizeInt32(Math.Min(size.Width, work.Width), Math.Min(size.Height, work.Height));
        AppWindow.MoveAndResize(new RectInt32(work.X + (work.Width - size.Width) / 2, work.Y + (work.Height - size.Height) / 2, size.Width, size.Height));

        Activated += (_, args) =>
        {
            if (args.WindowActivationState == WindowActivationState.Deactivated || focusOnActivate is not { } target) return;
            focusOnActivate = null;
            target.Focus(FocusState.Programmatic);
        };

        Heading.Text = copy["settings"];
        PortField.Header = copy["panel-port-field"];
        AutomationProperties.SetName(PortField, copy["panel-port-field"]);
        PortSave.Content = copy["panel-port-save"];
        PortField.TextChanged += (_, _) => { if (!rendering) ShowPortError(null); };
        PortSuggestion.Click += (_, _) => { if (port?.Suggested is { } suggested) PortSelected?.Invoke(suggested); };
        PortSave.Click += (_, _) =>
        {
            if (TypedPort(PortField, ShowPortError) is not { } choice) return;
            if (choice == port?.Blocked) ShowPortError(copy.Format("panel-port-busy", ("port", choice.ToString(copy.Culture))));
            else { ShowPortError(null); PortSelected?.Invoke(choice); }
        };
        PortTitle.Text = copy["panel-port"];
        PortChange.Content = copy["panel-port-change"];
        MoveField.Header = copy["panel-port-field"];
        AutomationProperties.SetName(MoveField, copy["panel-port-field"]);
        MoveNote.Text = copy["panel-port-note"];
        MoveSave.Content = copy["panel-port-save"];
        MoveCancel.Content = copy["panel-port-cancel"];
        PortDefault.Content = copy.Format("panel-port-default", ("port", preferredPort.ToString(copy.Culture)));
        // TextChanged arrives after the change that raised it, so the text this window placed is what tells its own change
        // from the person's: only theirs clears the error.
        MoveField.TextChanged += (_, _) =>
        {
            if (MoveField.Text == placedText) return;
            placedText = null;
            ShowMoveError(null);
        };
        PortChange.Click += (_, _) => EditPort(true, "");
        MoveCancel.Click += (_, _) => EditPort(false, null);
        MoveSave.Click += (_, _) =>
        {
            if (TypedPort(MoveField, ShowMoveError) is not { } choice) return;
            // The port it already opens at is no move: the editor just closes.
            if (choice == shownPort) EditPort(false, null);
            else { ShowMoveError(null); PortMoveRequested?.Invoke(choice); }
        };
        PortDefault.Click += (_, _) =>
        {
            EditPort(true, preferredPort.ToString(System.Globalization.CultureInfo.InvariantCulture));
            PortMoveRequested?.Invoke(preferredPort);
        };
        RestartButton.Content = copy["engine-restart"];
        UndoButton.Content = copy["update-undo"];
        ProblemLogsButton.Content = copy["windows-open-logs"];
        LastLines.Header = copy["windows-last-lines"];
        CheckButton.Content = copy["windows-check-updates"];
        AutomaticTitle.Text = AboutPanel.AutomaticLabel;
        AutomaticCaption.Text = copy["panel-check-automatically-caption"];
        AutomationProperties.SetName(AutomaticSwitch, AboutPanel.AutomaticLabel);
        WindowTitle.Text = copy["panel-update-window"];
        WindowCaption.Text = copy["panel-update-window-caption"];
        AutomationProperties.SetName(WindowSwitch, copy["panel-update-window"]);
        OnPcLabel.Text = copy["windows-on-pc"];
        LoginTitle.Text = copy["windows-login-toggle"];
        AutomationProperties.SetName(LoginSwitch, copy["windows-login-toggle"]);
        StartupAppsLink.Content = copy["windows-login-settings"];
        InBrowserLabel.Text = copy["panel-in-browser"];
        ScanTimesTitle.Text = copy["panel-scan-times"];
        ScanTimesCaption.Text = copy["scan-opens-schedule"];
        AutomationProperties.SetName(ScanTimesCard, copy["panel-scan-times"]);
        AutomationProperties.SetHelpText(ScanTimesCard, copy["scan-opens-schedule"]);
        AllSettingsTitle.Text = copy["panel-all-settings"];
        AllSettingsCaption.Text = copy["panel-opens-browser"];
        AutomationProperties.SetName(AllSettingsCard, copy["panel-all-settings"]);
        AutomationProperties.SetHelpText(AllSettingsCard, copy["panel-opens-browser"]);
        AboutLabel.Text = copy["panel-about"];
        HistoryTitle.Text = copy["windows-history"];
        HistoryCaption.Text = copy.Format(historyKept ? "windows-history-kept" : "windows-history-deleted", ("path", history));
        HistoryButton.Content = copy["windows-open-folder"];
        VersionText.Text = copy.Format("panel-version", ("version", version));
        LicencesLink.Content = copy["panel-licences"];
        LicencesLink.Visibility = licences ? Visibility.Visible : Visibility.Collapsed;
        LogsLink.Content = copy["windows-open-logs"];

        RestartButton.Click += (_, _) => Restart?.Invoke();
        UndoButton.Click += (_, _) => Undo?.Invoke();
        NewerButton.Click += (_, _) => UpdateNow?.Invoke();
        ProblemLogsButton.Click += (_, _) => OpenLogs?.Invoke();
        LogsLink.Click += (_, _) => OpenLogs?.Invoke();
        CheckButton.Click += (_, _) => CheckUpdates?.Invoke();
        UpdateButton.Click += (_, _) => UpdateNow?.Invoke();
        CancelUpdateButton.Content = copy["update-cancel"];
        CancelUpdateButton.Click += (_, _) => CancelUpdate?.Invoke();
        AutomaticSwitch.Toggled += (_, _) => { if (!rendering) AutomaticChanged?.Invoke(AutomaticSwitch.IsOn); };
        WindowSwitch.Toggled += (_, _) => { if (!rendering) WindowChanged?.Invoke(WindowSwitch.IsOn); };
        LoginSwitch.Toggled += (_, _) => { if (!rendering) LoginChanged?.Invoke(LoginSwitch.IsOn); };
        StartupAppsLink.Click += (_, _) => OpenStartupApps?.Invoke();
        ScanTimesCard.Click += (_, _) => Open?.Invoke(BrowserRoute.Schedule);
        AllSettingsCard.Click += (_, _) => Open?.Invoke(BrowserRoute.Settings);
        HistoryButton.Click += (_, _) => OpenHistory?.Invoke();
        LicencesLink.Click += (_, _) => OpenLicences?.Invoke();
    }

    internal void Render(SettingsState state)
    {
        rendering = true;
        try
        {
            var problem = state.Problem;
            var oldPort = port;
            var portFocused = Content.XamlRoot is { } portRoot
                && FocusManager.GetFocusedElement(portRoot) is Control focus
                && (focus == PortSuggestion || focus == PortField || focus == PortSave);
            port = problem?.Port;
            PortControls.Visibility = port is null ? Visibility.Collapsed : Visibility.Visible;
            PortSuggestion.Visibility = port?.Suggested is null ? Visibility.Collapsed : Visibility.Visible;
            PortSuggestion.Content = port?.Suggested is { } suggested ? copy.Format("port-use", ("port", suggested.ToString(copy.Culture))) : "";
            if (oldPort?.Marker != port?.Marker || oldPort?.Blocked != port?.Blocked)
            {
                PortField.Text = port?.Suggested?.ToString(System.Globalization.CultureInfo.InvariantCulture) ?? "";
                ShowPortError(null);
            }
            if (oldPort is not null && port is null && portFocused) focusPortAfterReady = true;
            if (focusPortAfterReady && state.CanOpenRadar)
            {
                focusPortAfterReady = false;
                DispatcherQueue.TryEnqueue(Microsoft.UI.Dispatching.DispatcherQueuePriority.Low,
                    () => { if (!AllSettingsCard.Focus(FocusState.Programmatic)) focusOnActivate = AllSettingsCard; });
            }
            var wasOpen = ProblemBar.IsOpen;
            // A press that hides its own button would leave focus to walk the buttons as each one hides, read aloud one
            // by one: in the banner it rests on the banner, which says what the press started; in the updates card, on
            // the button that takes the pressed one's place.
            var pressed = Content.XamlRoot is { } root ? FocusManager.GetFocusedElement(root) as Button : null;
            // An undo under way is news, not a fault; a failed update or a refused Undo waits on Undo; anything else is an error.
            // The bar announces itself as it opens, with the words it has then: they are set first.
            ProblemBar.Severity = problem?.Notice == true ? InfoBarSeverity.Informational
                : problem?.Undo == true ? InfoBarSeverity.Warning : InfoBarSeverity.Error;
            var (title, message) = problem?.Words(copy) ?? ("", null);
            ProblemBar.Title = title;
            ProblemBar.Message = message ?? "";
            ProblemBar.IsOpen = problem is not null;
            // Hiding the focused button moves focus at once, so the banner takes it before any button hides.
            var hides = pressed == RestartButton && problem?.Restart != true || pressed == UndoButton && problem?.Undo != true
                || pressed == NewerButton && problem?.Newer is null || pressed == ProblemLogsButton && problem?.Busy == true;
            if (hides && problem is not null) ProblemBar.Focus(FocusState.Programmatic);
            ProblemProgress.Visibility = problem?.Busy == true ? Visibility.Visible : Visibility.Collapsed;
            ProblemProgress.IsIndeterminate = problem?.Percent is null;
            ProblemProgress.Value = problem?.Percent ?? 0;
            RestartButton.Visibility = problem?.Restart == true ? Visibility.Visible : Visibility.Collapsed;
            UndoButton.Visibility = problem?.Undo == true ? Visibility.Visible : Visibility.Collapsed;
            // While an undo is already returning to a version, the same press asks Windows again.
            UndoButton.Content = copy[problem?.Version is not null ? "retry" : "update-undo"];
            NewerButton.Visibility = problem?.Newer is null ? Visibility.Collapsed : Visibility.Visible;
            NewerButton.Content = problem?.Newer is { } newer ? copy.Format("windows-update-to", ("version", newer)) : "";
            ProblemLogsButton.Visibility = problem?.Busy == true ? Visibility.Collapsed : Visibility.Visible;
            var shown = problem is null ? null : $"{problem.TitleKey}|{problem.BodyKey}|{problem.Version}|{port?.Blocked}|{port?.Suggested}";
            if (shown != renderedProblem)
            {
                renderedProblem = shown;
                // A bar already open that now says something else does not announce itself: as a live region named by its
                // words, it is read when it changes.
                AutomationProperties.SetName(ProblemBar, problem is null ? "" : $"{ProblemBar.Title}. {ProblemBar.Message}");
                if (wasOpen && problem is not null) Native.Announce(ProblemBar);
                // A failure moves focus to the press that fixes it; a notice of work under way does not take it.
                Control? fix = problem is { Notice: false }
                    ? problem.Port is not null ? problem.Port.Suggested is not null ? PortSuggestion : PortField
                        : problem.Undo ? UndoButton : problem.Newer is not null ? NewerButton : problem.Restart ? RestartButton : null
                    : null;
                // Only the suggestion changed for the same conflict: focus stays where the person is choosing a port.
                var sameConflict = oldPort is not null && port is not null && oldPort.Marker == port.Marker && oldPort.Blocked == port.Blocked;
                if (fix is not null && !(sameConflict && portFocused))
                    DispatcherQueue.TryEnqueue(Microsoft.UI.Dispatching.DispatcherQueuePriority.Low, () =>
                    {
                        if (!fix.Focus(FocusState.Programmatic)) focusOnActivate = fix;
                    });
            }
            LastLines.Visibility = ProblemBar.IsOpen && !string.IsNullOrWhiteSpace(state.Diagnostic) ? Visibility.Visible : Visibility.Collapsed;
            LastLinesText.Text = state.Diagnostic ?? "";

            var update = state.Update;
            var announce = UpdateTitle.Text != update.Title;
            UpdateTitle.Text = update.Title;
            if (announce) Native.Announce(UpdateTitle);
            UpdateCaption.Text = update.Caption is null ? VersionText.Text : $"{VersionText.Text} · {update.Caption}";
            OtherCopyText.Text = state.OtherCopy ?? "";
            OtherCopyText.Visibility = state.OtherCopy is null ? Visibility.Collapsed : Visibility.Visible;
            UpdateBusy.IsActive = update.Busy;
            UpdateBusy.Visibility = update.Busy ? Visibility.Visible : Visibility.Collapsed;
            UpdateButton.Content = update.Action ?? "";
            var help = update.HelpKey is { } helpKey ? copy[helpKey] : null;
            ToolTipService.SetToolTip(UpdateButton, help);
            AutomationProperties.SetHelpText(UpdateButton, help ?? "");
            var available = update.Kind != UpdateRowKind.Unavailable;
            CheckButton.IsEnabled = update.CanCheck;
            // Update and Cancel replace each other as a download starts and stops. The card's buttons are shown first, so
            // a press that hides its own button hands focus to the one now in its place before it hides.
            (Button Button, bool Visible)[] card = [(CancelUpdateButton, update.Cancel), (UpdateButton, update.Action is not null), (CheckButton, available)];
            foreach (var (button, visible) in card) if (visible) button.Visibility = Visibility.Visible;
            if (card.Any(item => item.Button == pressed && !item.Visible))
            {
                Control? next = card.Where(item => item.Visible && item.Button.IsEnabled).Select(item => item.Button).FirstOrDefault();
                (next ?? (AutomaticSwitch.IsEnabled ? AutomaticSwitch : null))?.Focus(FocusState.Programmatic);
            }
            foreach (var (button, visible) in card) if (!visible) button.Visibility = Visibility.Collapsed;
            AutomaticRow.Visibility = available ? Visibility.Visible : Visibility.Collapsed;
            AutomaticDivider.Visibility = available ? Visibility.Visible : Visibility.Collapsed;
            AutomaticSwitch.IsOn = update.Automatic;
            AutomaticSwitch.IsEnabled = update.AutomaticEnabled && !state.Choosing;
            WindowRow.Visibility = available ? Visibility.Visible : Visibility.Collapsed;
            WindowDivider.Visibility = available ? Visibility.Visible : Visibility.Collapsed;
            WindowSwitch.IsOn = state.ShowsWindow;

            var login = state.Login;
            OnPcLabel.Visibility = login.Visible || state.Port is not null ? Visibility.Visible : Visibility.Collapsed;
            RenderPort(state.Port);
            LoginCard.Visibility = login.Visible ? Visibility.Visible : Visibility.Collapsed;
            LoginSwitch.IsOn = login.On;
            LoginSwitch.IsEnabled = login.Enabled;
            LoginCaption.Text = copy[state.LoginError ? "login-error" : login.CaptionKey];
            StartupAppsLink.Visibility = login.Settings ? Visibility.Visible : Visibility.Collapsed;

            ScanTimesCard.IsEnabled = state.CanOpenRadar;
            AllSettingsCard.IsEnabled = state.CanOpenRadar;
            var error = state.Error is not null && ErrorText.Text != state.Error;
            ErrorText.Text = state.Error ?? "";
            ErrorText.Visibility = state.Error is null ? Visibility.Collapsed : Visibility.Visible;
            if (error) Native.Announce(ErrorText);
        }
        finally { rendering = false; }
    }

    private int? shownPort;
    private bool offersPreferred;

    private void RenderPort(PortCard? card)
    {
        PortSection.Visibility = card is null ? Visibility.Collapsed : Visibility.Visible;
        offersPreferred = card?.OffersPreferred ?? false;
        if (card is null)
        {
            if (editingPort) EditPort(false, null);
            shownPort = null;
            return;
        }
        var caption = copy.Format("windows-port-caption", ("port", card.Port.ToString(copy.Culture)));
        PortCaption.Text = caption;
        // The caption changes when a move lands; it is read once then, not every time the window draws.
        if (shownPortCaption is not null && shownPortCaption != caption) Native.Announce(PortCaption);
        shownPortCaption = caption;
        shownPort = card.Port;
        PortBusy.IsActive = card.Moving;
        PortBusy.Visibility = card.Moving ? Visibility.Visible : Visibility.Collapsed;
        PortChange.IsEnabled = card.CanChange;
        PortChange.Visibility = editingPort ? Visibility.Collapsed : Visibility.Visible;
        PortDefault.Visibility = offersPreferred && !editingPort ? Visibility.Visible : Visibility.Collapsed;
        // A move can be asked only of a ready engine serving its port with no move under way; a press at any other time
        // could only fail.
        MoveField.IsEnabled = MoveSave.IsEnabled = card.CanChange;
    }

    /// <summary>The port typed in <paramref name="field"/>, or none, with the reason given to <paramref name="show"/>:
    /// not a number in the policy's range, or a port browsers refuse to open.</summary>
    private int? TypedPort(TextBox field, Action<string?> show)
    {
        if (!int.TryParse(field.Text, System.Globalization.NumberStyles.None, System.Globalization.CultureInfo.InvariantCulture, out var choice)
            || choice < BrowserPort.Minimum || choice > BrowserPort.Maximum)
        {
            show(copy["panel-port-invalid"]);
            return null;
        }
        if (!BrowserPort.Usable(choice))
        {
            show(copy.Format("panel-port-blocked", ("port", choice.ToString(copy.Culture))));
            return null;
        }
        return choice;
    }

    /// <summary>Opens the port editor with <paramref name="text"/> in its field, or closes it and returns focus to Change.</summary>
    private void EditPort(bool open, string? text)
    {
        var inside = Content.XamlRoot is { } root && FocusManager.GetFocusedElement(root) is Control focus
            && (focus == MoveField || focus == MoveSave || focus == MoveCancel || focus == PortDefault);
        editingPort = open;
        PortEditor.Visibility = open ? Visibility.Visible : Visibility.Collapsed;
        PortChange.Visibility = open ? Visibility.Collapsed : Visibility.Visible;
        // A ready engine may not redraw the card for a long while, so closing the editor restores the link itself.
        PortDefault.Visibility = offersPreferred && !open ? Visibility.Visible : Visibility.Collapsed;
        if (text is not null) MoveField.Text = placedText = text;
        ShowMoveError(null);
        if (open) MoveField.Focus(FocusState.Programmatic);
        else if (inside) PortChange.Focus(FocusState.Programmatic);
    }

    /// <summary>The engine's answer to the move this window asked for.</summary>
    internal void ShowMoveOutcome(PortMoveOutcome outcome, int port, int? suggested)
    {
        var shown = port.ToString(copy.Culture);
        switch (outcome)
        {
            case PortMoveOutcome.Moved:
                EditPort(false, null);
                break;
            case PortMoveOutcome.Busy:
                if (!editingPort) EditPort(true, null);
                // A free port found after it waits in the field, so Use this port takes it.
                if (suggested is { } free) MoveField.Text = placedText = free.ToString(System.Globalization.CultureInfo.InvariantCulture);
                ShowMoveError(copy.Format("panel-port-busy", ("port", shown)));
                MoveField.Focus(FocusState.Programmatic);
                break;
            case PortMoveOutcome.Failed:
                if (!editingPort) EditPort(true, null);
                ShowMoveError(copy.Format("panel-port-failed", ("port", shown)));
                break;
        }
    }

    private void ShowMoveError(string? message)
    {
        MoveError.Text = message ?? "";
        MoveError.Visibility = message is null ? Visibility.Collapsed : Visibility.Visible;
        if (message is not null) Native.Announce(MoveError);
    }

    internal void ShowPortError(string? message)
    {
        PortError.Text = message ?? "";
        PortError.Visibility = message is null ? Visibility.Collapsed : Visibility.Visible;
        if (message is not null) Native.Announce(PortError);
    }
}
