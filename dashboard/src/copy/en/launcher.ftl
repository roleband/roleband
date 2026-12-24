# kind=sentence
launcher-upgrade = Update your source folder with git pull, then try again.
# kind=sentence
launcher-missing = Run deploy/install.sh once in your source folder, then try again.
# kind=sentence
launcher-invalid = Couldn't verify this installation. Try again.
# kind=button
launcher-retry = Try again
# kind=button
launcher-open = Open RoleBand
# kind=button
launcher-settings = Settings
# kind=button
launcher-setup = Set up RoleBand…
# kind=button
launcher-quit = Quit
# kind=label
launcher-menu-edit = Edit
# kind=button
launcher-menu-cut = Cut
# kind=button
launcher-menu-copy = Copy
# kind=button
launcher-menu-paste = Paste
# kind=button
launcher-menu-select-all = Select all
# kind=label
launcher-menu-window = Window
# kind=button
launcher-menu-minimize = Minimize
# kind=button
launcher-menu-close = Close
# kind=status
launcher-not-scanned = Not scanned yet
# kind=label
launcher-last-scan = Last scan
# kind=label
launcher-coverage = Oldest scan
# kind=label
launcher-checked = Last checked
# kind=button
launcher-continue = Continue
# kind=button
launcher-back = Back
# kind=button
launcher-login-settings = Open login items
# kind=button
launcher-skip = Not now
# kind=status
launcher-preview = Installation preview

# kind=button
launcher-later = Set up later
# kind=button
launcher-install-reveal = Show in Finder
# kind=label
launcher-step-welcome = Welcome
# kind=label
launcher-step-login = At login
# kind=label
launcher-step-done = Ready
# kind=aria note="The setup step bar as a screen reader hears it: Step 2 of 4: Get ready"
launcher-step-progress = Step { $current } of { $total }: { $name }
# kind=error
launcher-login-error = Couldn't change the login setting. Try again.

# kind=heading
launcher-installer-title = Install RoleBand
# kind=sentence
launcher-installer-open = Open the installed copy to begin setup.
# kind=heading
launcher-installer-copy = Move to Applications
# kind=heading
launcher-installer-first-open = Allow the first open
# kind=sentence
launcher-installer-privacy = Open System Settings › Privacy & Security, then scroll to Security.
# kind=button
launcher-installer-security = Open security settings
# kind=link
launcher-installer-help = Apple's first-open guide
# kind=aria
launcher-installer-language = Language

# kind=button
launcher-scan-now = Scan now
# kind=button
launcher-scan-stop = Stop scan
# kind=status
launcher-scan-sending = Sending request…
# kind=status
launcher-scan-already-running = A scan is already running
# kind=status
launcher-scan-stop-requested = Stop requested
# kind=status
launcher-scan-not-running = No scan to stop
# kind=status
launcher-scan-state-changed = The scan state changed. Review the current status.
# kind=status
launcher-scan-refused = Your scan request was declined. Open Radar for details.
# kind=status
launcher-scan-unconfirmed = Couldn't confirm your request. Open Radar to check its status.

# kind=button
launcher-pause-menu = Pause scans
# kind=button
launcher-pause-hour = For 1 hour
# kind=button
launcher-pause-three-hours = For 3 hours
# kind=button
launcher-pause-tomorrow = Until tomorrow
# kind=button
launcher-pause-resume = Resume scans
# kind=label
launcher-pause-until = Paused until
# kind=sentence
launcher-pause-off = Scheduled scanning is off.
# kind=status
launcher-pause-loading = Checking schedule…
# kind=status
launcher-pause-unavailable = Couldn't read the schedule. Try again.
# kind=status
launcher-pause-confirmed = Scheduled scans paused
# kind=status
launcher-pause-resumed = Pause removed
# kind=status
launcher-pause-state-changed = The schedule changed. Review it and try again.
# kind=status
launcher-pause-refused = Your schedule change was declined. Open settings for details.
# kind=status
launcher-pause-unconfirmed = Couldn't confirm the schedule change. Open settings to check it.

# kind=button
launcher-engine-start = Start
# kind=button
launcher-engine-stop = Stop
# kind=button
launcher-engine-diagnostics = Diagnostics
# kind=status
launcher-engine-running = Your background service is running, but isn't answering.
    Try again.
# kind=status
launcher-engine-stopped = The background service is stopped.
# kind=status
launcher-engine-unknown = Couldn't confirm the background service. Try again.
# kind=status
launcher-engine-unmatched = The background service doesn't match this installation. Review your installation and try again.
# kind=status
launcher-engine-requested = Start requested.
    Waiting for a response.
# kind=status
launcher-engine-state-changed = The background service status changed. Check it and try again.
# kind=status
launcher-engine-refused = Couldn't start scanning.
    Review diagnostics and try again.
# kind=status
launcher-engine-unconfirmed = Couldn't confirm the start request. Review diagnostics and try again.

# kind=button
launcher-engine-logs = Show logs

# kind=button
launcher-engine-restart = Restart
# kind=status
launcher-attached-notice = Connected to your install from source
# kind=tooltip
launcher-attached-help = Scans run on the engine you installed from source.
    Start, stop and update it there.
    Quitting this app leaves it scanning.
# kind=heading
launcher-attached-stopped-title = Scanning has stopped
# kind=sentence
launcher-attached-stopped-body = Your install from source isn't running.
    Start it there, and scans pick up here.
# kind=status
launcher-host-starting = Starting scans…
# kind=status
launcher-host-recovering = Restarting scans…
# kind=sentence
launcher-host-recovering-body = Scanning stopped unexpectedly.
    Trying again automatically.
# kind=status
launcher-host-attention = Needs attention
# kind=sentence
launcher-host-attention-body = Scanning couldn't keep running.
    Review the logs, then try Restart.
# kind=sentence
launcher-host-in-use-body = Another program has your data open, so scanning stopped.
    Scanning starts again by itself once that program stops.
# kind=status
launcher-host-port-title = Port { $port } is in use
# kind=sentence
launcher-host-port-body = Another program is using it. Scanning starts once that program stops.
# kind=sentence
launcher-host-port-holder-body = { $program } is using it. Scanning starts once { $program } stops.
# kind=sentence
launcher-host-port-move-body = Another program is using it. Use port { $free } to scan now, or wait until that program stops.
# kind=sentence
launcher-host-port-holder-move-body = { $program } is using it. Use port { $free } to scan now, or wait until { $program } stops.
# kind=button
launcher-port-use = Use port { $port }
# kind=status
launcher-host-stopped = Scanning has stopped
# kind=status
launcher-host-quit-note = Quitting stops scanning
# kind=error
launcher-host-stop-failed = Couldn't stop scanning.
    Try again.
# kind=sentence
launcher-move-body = This copy can't set itself up or update from where it is.
    Drag it into Applications, then open it from there.
# kind=tooltip
launcher-move-finder-help = Opens this copy and the Applications folder
# kind=heading
launcher-elsewhere-title = Your data belongs to an earlier setup
# kind=sentence
launcher-elsewhere-body = An earlier setup on this computer, made in Terminal, keeps your data in your home folder.
    To keep it safe, this app won't open or change it.
# kind=heading
launcher-elsewhere-keep = Keep using your earlier setup
# kind=sentence
launcher-elsewhere-keep-body = Run its setup in Terminal again, and its scans show here.
# kind=heading
launcher-elsewhere-fresh = Start fresh with this app
# kind=sentence
launcher-elsewhere-fresh-body = Move the .roleband folder elsewhere, then open the app again.
    Nothing is deleted.
# kind=tooltip
launcher-elsewhere-finder-help = Opens the folder that holds the database
# kind=heading
launcher-in-use-title = Another program is using your data
# kind=sentence
launcher-in-use-body = A program from outside this app, such as a command run in Terminal, has your data open.
    To keep it safe, this app waits until that program stops, then starts by itself.
# kind=heading
launcher-in-use-restart = Restart this computer
# kind=sentence
launcher-in-use-restart-body = A restart stops the other program, and nothing is deleted.
    Then open this app again.
# kind=heading
launcher-in-use-stop = Stop the other program
# kind=sentence
launcher-in-use-stop-body = If you started it in Terminal, stop it there.
    This app then starts by itself.
# kind=heading
launcher-update-stopped-title = An update couldn't finish
# kind=sentence
launcher-update-stopped-body = Your data and the backup made before the update are kept.
    To keep them safe, nothing starts until the update finishes or is undone.
# kind=sentence
launcher-update-stopped-retry-body = Try again to finish it. If it stops again, the update log says why.
# kind=sentence
launcher-update-stopped-unreadable-body = It started from another copy of the app, or its progress can't be read, so this copy can't finish it. The update log says what happened.
# kind=tooltip
launcher-update-stopped-finder-help = Shows the update log in Finder
# kind=button
launcher-update-undo = Undo the update
# kind=status
launcher-windows-update-undoing = Returning to { $version }
# kind=sentence
launcher-windows-update-undoing-body = It closes and opens again on { $version }, with your data as it was before the update.
# kind=heading
launcher-windows-update-undo-failed = Couldn't return to { $version }
# kind=sentence
launcher-windows-update-undo-failed-body = Your data hasn't changed. Try again; the details below say what went wrong.
# kind=sentence
launcher-windows-update-undo-gone-body = { $version } is no longer available to download, so this update can't be undone. Your data hasn't changed; check for a newer version.
# kind=status
launcher-windows-update-finishing = Finishing the update to { $version }
# kind=heading
launcher-windows-update-unfinished = { $version } couldn't finish
# kind=sentence
launcher-windows-update-unfinished-caption = Undo it above, or check for a newer version.
# kind=status
launcher-windows-update-installing = Installing { $version }
# kind=sentence
launcher-windows-update-installing-body = It opens again on { $version } when Windows is done.
# kind=heading
launcher-windows-update-install-failed = Couldn't install { $version }
# kind=heading
launcher-windows-setup-title = RoleBand Setup
# kind=heading
launcher-windows-setup-heading = Install RoleBand { $version }
# kind=sentence
launcher-windows-setup-body = Setup will download and install RoleBand on your PC. Administrator permission is required.
# kind=button
launcher-windows-setup-install = Install
# kind=status
launcher-windows-setup-approving = Waiting for permission…
# kind=status
launcher-windows-setup-downloading = Downloading RoleBand…
# kind=status
launcher-windows-setup-installing = Installing RoleBand…
# kind=heading
launcher-windows-setup-installed = RoleBand is already installed
# kind=sentence
launcher-windows-setup-installed-body = Version { $version } is installed on this PC.
# kind=heading
launcher-windows-setup-not-approved = Installation canceled
# kind=sentence
launcher-windows-setup-not-approved-body = Administrator permission is required to install RoleBand.
# kind=heading
launcher-windows-setup-needs-windows-11 = This version of Windows isn't supported
# kind=sentence
launcher-windows-setup-needs-windows-11-body = RoleBand requires Windows 11.
# kind=heading
launcher-windows-setup-store-only = Installation blocked
# kind=sentence
launcher-windows-setup-store-only-body = This PC only allows apps from the Microsoft Store. Contact your administrator.
# kind=heading
launcher-windows-setup-other-account = Run Setup from your own account
# kind=sentence
launcher-windows-setup-other-account-body = Setup is running as a different user. Close it and open it again without “Run as administrator”.
# kind=heading
launcher-windows-setup-download-failed = Download failed
# kind=sentence
launcher-windows-setup-download-failed-body = Check your internet connection and try again.
# kind=heading
launcher-windows-setup-failed = Installation failed
# kind=sentence
launcher-windows-setup-not-genuine-body = The downloaded file couldn't be verified. Nothing was installed.
# kind=heading
launcher-windows-setup-no-release = This copy of Setup can't install RoleBand
# kind=sentence
launcher-windows-setup-no-release-body = It was built without release information.

# kind=button
launcher-notes-title = What's new
# kind=label
launcher-notes-installed = Installed version
# kind=button
launcher-notes-launcher-behind = Review launcher update
# kind=sentence
launcher-notes-rebuild = Rebuild the launcher from your updated source folder, or download the matching app.
# kind=sentence
launcher-notes-empty = No release notes are available for this version.
# kind=status
launcher-notes-failed = Couldn't load the release notes. Try again.
# kind=status
launcher-notes-loading = Loading release notes…
# kind=button
launcher-notes-done = Done

# kind=label
launcher-update-offered = Available version
# kind=status
launcher-update-checked = Release check completed.
# kind=status
launcher-update-failed = Couldn't check for updates. Try again.
# kind=status
launcher-update-rate-limited = Please try again later.
# kind=button
launcher-update-how = How to update
# kind=button
launcher-update-later = Later
# kind=button
launcher-update-release-page = View release
# kind=sentence
launcher-update-engine-instructions = Run git pull in your source folder, then ./setup.sh if prompted.
# kind=sentence
launcher-update-launcher-instructions = Quit the launcher, then replace it in Applications with the matching download, or rebuild it from your updated source folder.

# kind=label
launcher-update-automatic = Check for updates automatically

# kind=button
launcher-update-check-now = Check now
# kind=status
launcher-update-idle = Not checked yet


# kind=heading
launcher-guide-title = Install the app
# kind=label
launcher-guide-copy = Copy
# kind=label
launcher-guide-open = Open
# kind=label
launcher-guide-approve = Allow first open
# kind=label
launcher-guide-setup = Set up
# kind=sentence
launcher-guide-manual = You confirm each step. This guide can't check your computer.
# kind=sentence
launcher-guide-requirements = You need a Mac with Apple silicon and macOS 14 or later. The app can't open on a Mac with an Intel processor.
# kind=sentence
launcher-guide-copy-body = In the installer window, drag the app onto Applications. Wait for the copy to finish. Everything it needs comes inside it.
# kind=button
launcher-guide-copied = I copied it
# kind=heading
launcher-guide-open-title = Open the installed app
# kind=sentence
launcher-guide-open-body = Open Applications in Finder, then open the app you copied there.
# kind=sentence
launcher-guide-warning-body = If Apple says it couldn't verify the app, choose Done. The next step shows how to allow this first open.
# kind=button
launcher-guide-blocked = I'm seeing this
# kind=button
launcher-guide-opened = My app opened
# kind=sentence
launcher-guide-example = Example from macOS in English. The app name, language and appearance may differ.
# kind=aria
launcher-guide-warning-alt = Example macOS warning with Done below Move to Trash
# kind=aria
launcher-guide-security-alt = Privacy and Security showing the app-specific Open Anyway button in the Security section
# kind=sentence
launcher-guide-approve-body = Open Privacy & Security and scroll to Security. Find the entry with the app's name.
# kind=sentence
launcher-guide-confirm = If you trust this download, click Open Anyway for this app, then complete macOS's confirmation.
# kind=label
launcher-guide-missing = No approval button?
# kind=sentence
launcher-guide-missing-body = Try to open the installed app again and dismiss its warning with Done. Return to Privacy & Security. You may need to reopen that page.
# kind=label
launcher-guide-different = A different warning?
# kind=sentence
launcher-guide-different-body = If macOS says the app is damaged or will harm your Mac, stop here and check Apple's guidance.
# kind=sentence
launcher-guide-settings-fallback = If the button doesn't open Settings, go to System Settings › Privacy & Security › Security. Your browser may ask before it opens Settings.
# kind=button
launcher-guide-allowed = I allowed it
# kind=heading
launcher-guide-setup-title = Continue in RoleBand
# kind=sentence
launcher-guide-setup-body = Return to Applications and open the app. When Welcome appears, continue setup there.
# kind=button
launcher-guide-welcome = Setup is open
# kind=sentence
launcher-guide-finished = Continue in the app. You can close this guide.
# kind=sentence
launcher-guide-static = All steps are shown below because JavaScript is off.
# kind=heading
launcher-guide-start = Start here
# kind=sentence
launcher-guide-start-body = Open this guide before you open the app.
# kind=sentence
launcher-guide-drag-caption = Then drag the app into Applications.
# kind=label
launcher-guide-app = RoleBand
# kind=aria
launcher-guide-progress = Installation steps

# kind=label
launcher-guide-settings-label = Settings didn't open?

# kind=error
launcher-setup-browser-error = Couldn't open your browser. Try again.

# kind=status
launcher-setup-pending = Setup isn't finished
# kind=sentence
launcher-setup-pending-held = Scans start once you continue setup.
# kind=button
launcher-setup-finish = Finish setup

# kind=label
launcher-first-step-preparing = Get ready

# kind=heading
launcher-first-welcome-title = Let's get your radar running

# kind=sentence
launcher-first-welcome-body = This computer does the scanning, and your radar opens in the browser.
    Setup takes a few minutes, once.

# kind=heading
launcher-first-prepare = Prepare this computer

# kind=sentence
launcher-first-prepare-caption = A local database and the ranking model.

# kind=heading
launcher-first-login-choice = Choose whether it opens at login

# kind=sentence
launcher-first-login-caption = Scans keep running after you restart.

# kind=button
launcher-first-open = Open Radar

# kind=sentence
launcher-first-open-caption = In your browser, where you choose what to look for.

# kind=heading
launcher-first-preparing-title = Getting ready

# kind=sentence
launcher-first-preparing-body = This happens once, and carries on if you close this window.

# kind=heading
launcher-first-failed-title = Setup stopped

# kind=sentence
launcher-first-database-failed = The database couldn't be created, so nothing else could start.

# kind=sentence
launcher-first-service-failed = The background service couldn't start.
    Review the logs and try again.

# kind=sentence
launcher-first-offline-body = The model is waiting for a connection.
    Radar can open while it waits.

# kind=heading
launcher-first-prepared-title = This computer is ready

# kind=sentence
launcher-first-prepared-body = Everything scanning needs is on this computer.

# kind=heading
launcher-first-login-title = Keep scanning after a restart

# kind=sentence
launcher-first-login-body = Open at login starts the app quietly when you sign in.
    No browser window opens.

# kind=button
launcher-first-login-toggle = Open at login

# kind=sentence
launcher-first-login-approval = macOS needs your approval in Login Items.

# kind=sentence
launcher-first-updates-caption = Checks for a new version once a day.

# kind=sentence
launcher-first-notifications-caption = New top picks and scan problems. macOS asks you to allow them.

# kind=sentence
launcher-first-settings-note = You can revisit these choices from the menu bar.

# kind=heading
launcher-first-done-title = Your radar is ready

# kind=sentence
launcher-first-done-body = Your radar opens in the browser, where you tell it what to look for.

# kind=sentence
launcher-first-menu-hint = The radar in the menu bar shows each scan as it runs and opens Radar any time.

# kind=heading
launcher-first-database = Database

# kind=status
launcher-first-database-creating = Creating your database…

# kind=heading
launcher-first-model = Ranking model

# kind=heading
launcher-first-service = Background service

# kind=status
launcher-first-service-starting = Starting…

# kind=status
launcher-first-part-ready = Ready

# kind=status
launcher-first-part-failed = Couldn't finish

# kind=status
launcher-first-waiting = Waiting

# kind=status
launcher-first-model-ready = Downloaded and checked

# kind=status
launcher-first-model-unused = Not needed for your current settings

# kind=status
launcher-first-model-verifying = Checking the download…

# kind=status
launcher-first-model-downloading = Downloading in the background…

# kind=status
launcher-first-model-failed = Couldn't finish the download.
    Trying again automatically.

# kind=status
launcher-first-model-offline = Waiting for a connection.
    Resumes automatically.


# kind=tooltip
launcher-first-later-help = Getting ready carries on.
    The rest picks up here from the menu bar.

# kind=status
launcher-first-busy = Getting ready…

# kind=sentence
launcher-windows-welcome-body = This PC does the scanning, and your Radar opens in the browser.
    Setup takes a few minutes, once.
# kind=heading
launcher-windows-prepare = Prepare this PC
# kind=heading
launcher-windows-prepared-title = This PC is ready
# kind=sentence
launcher-windows-prepared-body = Everything scanning needs is on this PC.
# kind=sentence
launcher-windows-login-approval = Turned off in Startup apps, in Windows Settings.
# kind=sentence
launcher-windows-login-managed = Your organization manages this setting.
# kind=button
launcher-windows-login-settings = Open startup apps
# kind=sentence
launcher-windows-settings-note = You can change these any time in Settings.
# kind=sentence
launcher-windows-tray-hint = The radar in the notification area shows each scan as it runs and opens your Radar any time.
# kind=tooltip
launcher-windows-later-help = Getting ready carries on.
    The rest picks up here from the notification area.
# kind=label
launcher-windows-on-pc = On this PC
# kind=sentence
launcher-windows-port-caption = Radar opens on port { $port }.
# kind=status
launcher-windows-updates-unavailable = This copy doesn't update itself
# kind=status
launcher-windows-updates-store = The Microsoft Store keeps this copy up to date
# kind=sentence
launcher-windows-other-copy-github = The GitHub copy is also installed. Each copy keeps its own history, and the roleband command works in the one opened last.
# kind=sentence
launcher-windows-other-copy-store = The Microsoft Store copy is also installed. Each copy keeps its own history, and the roleband command works in the one opened last.
# kind=status
launcher-windows-roles-so-far = { $count } roles found so far
# kind=status
launcher-windows-reading = Reading { $companies }
# kind=status
launcher-windows-and-more = { $names } and { $count } more
# kind=status
launcher-windows-last-scan-today = Last scan today at { $time }
# kind=status
launcher-windows-last-scan-on = Last scan { $date } at { $time }
# kind=sentence
launcher-windows-paused-body = Scheduled scans wait. Scan now still works.
# kind=button
launcher-windows-details = Details
# kind=button
launcher-windows-restart-scanning = Restart scanning
# kind=button
launcher-windows-quit = Quit RoleBand
# kind=heading
launcher-windows-settings-title = RoleBand settings
# kind=button
launcher-windows-open-logs = Open logs folder
# kind=label
launcher-windows-last-lines = The engine's last lines
# kind=button
launcher-windows-check-updates = Check for updates
# kind=button
launcher-windows-update-to = Update to { $version }
# kind=label
launcher-windows-login-toggle = Start with Windows
# kind=label
launcher-windows-history = Your scan history
# kind=status
launcher-windows-history-kept = { $path } · kept if you uninstall
# kind=status
launcher-windows-history-deleted = { $path } · deleted if you uninstall
# kind=button
launcher-windows-open-folder = Open folder
# kind=status
launcher-windows-step = Step { $step } of { $total }
# kind=heading
launcher-windows-login-choice = Choose whether it starts with Windows
# kind=sentence
launcher-windows-login-body = Scanning can start quietly when you sign in to Windows.
    No browser window opens.
# kind=heading
launcher-windows-tray-title = Keep the radar by the clock
# kind=sentence
launcher-windows-tray-body = Windows hides new icons behind ^. Turn the radar on under Other system tray icons to see each scan as it runs.
# kind=button
launcher-windows-taskbar-settings = Open taskbar settings

# kind=label
launcher-panel-scan = Scan
# kind=label
launcher-panel-settings = Settings
# kind=label
launcher-panel-about = About
# kind=tooltip
launcher-panel-open-radar-help = Opens your roles in the browser
# kind=tooltip
launcher-panel-open-radar-waiting = Available once the background service answers
# kind=aria
launcher-panel-about-offer = About, update available

# kind=heading
launcher-panel-on-mac = On this computer
# kind=heading
launcher-panel-in-browser = In your browser
# kind=label
launcher-panel-scan-times = Scan times
# kind=label
launcher-panel-all-settings = All settings
# kind=tooltip
launcher-panel-opens-browser = Opens in your browser

# kind=sentence
launcher-panel-login-approval = Waiting for your approval in System Settings.

# kind=label
launcher-notifications = Notifications

# kind=sentence
launcher-notifications-caption = New top picks and scan problems.

# kind=sentence
launcher-notifications-refused = Notifications are off for this app in System Settings.

# kind=sentence
launcher-notifications-waiting = macOS is waiting for your answer. Look at the top right of the screen, or click the clock.

# kind=button
launcher-notifications-settings = Open notification settings

# kind=label
launcher-panel-port = Port
# kind=sentence
launcher-panel-port-caption = Radar opens at 127.0.0.1:{ $port }.
# kind=button
launcher-panel-port-change = Change
# kind=aria
launcher-panel-port-field = Port number
# kind=button
launcher-panel-port-save = Use this port
# kind=button
launcher-panel-port-cancel = Cancel
# kind=sentence
launcher-panel-port-note = Your data moves with it. Theme, language and saved filters start fresh.
# kind=sentence
launcher-panel-port-invalid = Choose a number from 1024 to 65535.
# kind=sentence
launcher-panel-port-busy = Port { $port } is in use. Choose another.
# kind=sentence
launcher-panel-port-blocked = Browsers don't open port { $port }. Choose another.
# kind=sentence
launcher-panel-port-failed = Couldn't move to port { $port }. Try again.
# kind=link
launcher-panel-port-default = Back to port { $port }

# kind=status
launcher-panel-version = Version { $version }
# kind=heading
launcher-panel-updates = Updates
# kind=label
launcher-panel-check-automatically = Check automatically
# kind=sentence
launcher-panel-check-automatically-caption = Looks for a new version once a day.
# kind=label
launcher-panel-update-window = Update window
# kind=sentence
launcher-panel-update-window-caption = Opens when a new version is ready.
# kind=heading
launcher-panel-open-source = Open source
# kind=label
launcher-panel-star = Star on GitHub
# kind=sentence
launcher-panel-star-caption = The easiest way to say thanks.
# kind=label
launcher-panel-feedback = Share feedback
# kind=sentence
launcher-panel-feedback-caption = Report a problem or suggest an idea.
# kind=status
launcher-panel-checked = Checked { $time }
# kind=status
launcher-panel-status-up-to-date = Up to date
# kind=status
launcher-panel-status-checking = Checking for updates
# kind=status
launcher-panel-status-failed = Couldn't check

# kind=status
launcher-update-ready = Version { $version } is ready
# kind=sentence
launcher-update-window-body = This update includes improvements and bug fixes.
# kind=sentence
launcher-update-window-body-important = This update includes important improvements and fixes, and is recommended for all users.
# kind=button
launcher-update-install = Update
# kind=button
launcher-update-read-first = Read first
# kind=status
launcher-update-released = Released { $date }
# kind=heading
launcher-update-before-you-update = Before you update
# kind=status
launcher-update-downloading = Downloading { $version }
# kind=status
launcher-update-verifying = Checking { $version }
# kind=status
launcher-update-restarting = Restarting to update
# kind=status
launcher-update-progress = { $received } of { $total }
# kind=button same-as=launcher-panel-port-cancel
launcher-update-cancel = Cancel
# kind=status
launcher-update-paused = Download paused
# kind=sentence
launcher-update-paused-caption = Resumes once you're online.
# kind=status
launcher-update-download-failed = Couldn't download { $version }
# kind=sentence
launcher-update-download-failed-caption = The server didn't answer.
# kind=status
launcher-update-check-failed = { $version } failed its check
# kind=sentence
launcher-update-nothing-installed = Nothing was installed.
# kind=tooltip
launcher-update-check-failed-help = The download wasn't the signed release, so it was deleted.
# kind=status
launcher-update-signer-changed = { $version } is signed differently
# kind=sentence
launcher-update-signer-changed-caption = Download it from its release page to install it.
# kind=tooltip
launcher-update-signer-changed-help = This version is signed with a new certificate, so it can't replace your copy by itself. Your radar stays as it is.
# kind=status
launcher-update-no-space = Not enough space
# kind=sentence
launcher-update-no-space-caption = Needs { $size } free.
# kind=tooltip
launcher-update-no-space-help = Room for the download and a backup of your radar, made before it updates.
# kind=status
launcher-update-restart-failed = Couldn't restart
# kind=status
launcher-update-updated = Updated to { $version }
# kind=status
launcher-update-rolled-back = Back on { $version }
# kind=sentence
launcher-update-rolled-back-caption = { $version } didn't start. Nothing was lost.
# kind=aria
launcher-update-dismiss = Dismiss
# kind=link
launcher-panel-licences = Licences
# kind=heading
launcher-scan-title-scanning = Scanning companies
# kind=heading
launcher-scan-title-stopping = Stopping the scan
# kind=heading
launcher-scan-title-requesting = Starting a scan
# kind=heading
launcher-scan-title-idle = Scan complete
# kind=heading
launcher-scan-title-stopped = Scan stopped
# kind=heading
launcher-scan-title-adding = Adding the last roles
# kind=heading
launcher-scan-title-finishing = Finishing up
# kind=status
launcher-scan-today-at = Today at { $time }
# kind=aria
launcher-scan-progress = Scan { $percent } percent done
# kind=label
launcher-scan-roles-found = Roles found
# kind=label
launcher-scan-postings = Postings
# kind=label
launcher-scan-still-scanning = still scanning
# kind=label
launcher-scan-recorded = recorded
# kind=label
launcher-scan-finished = finished
# kind=label
launcher-scan-to-add = to add
# kind=label
launcher-scan-companies-read = companies
# kind=label
launcher-scan-new-roles = new roles
# kind=tooltip
launcher-scan-new-roles-open = Opens these new roles in your browser
# kind=sentence
launcher-scan-kept = Roles found so far stay on your radar.
# kind=status
launcher-scan-next = Next scan at { $time }
# kind=status
launcher-scan-next-soon = Next scan soon
# kind=status
launcher-scan-paused-until = Paused until { $time }
# kind=status
launcher-scan-schedule-off = Scheduled scanning is off
# kind=tooltip
launcher-scan-schedule-off-help = Turned off by the engine setting { $setting }. You can still scan now.
# kind=link
launcher-scan-edit-schedule = Edit schedule
# kind=button
launcher-scan-resume = Resume
# kind=tooltip
launcher-scan-resume-help = Scheduled scans start again
# kind=tooltip
launcher-scan-opens-schedule = Opens Schedule in your browser
# kind=button
launcher-scan-pause = Pause
# kind=button
launcher-scan-paused = Paused
# kind=tooltip
launcher-pause-help = Pausing affects scheduled scans. A scan already running continues.
# kind=sentence
launcher-scan-summary-live = Scanning now: { $companies }. Roles found so far: { $pending }. From finished companies: { $recorded }.
# kind=sentence
launcher-scan-summary-last = Last scan. Companies scanned: { $companies }. New roles: { $roles }. Postings recorded: { $postings }.
# kind=sentence
launcher-scan-summary-stopped = Scan stopped. Companies scanned: { $companies }. New roles: { $roles }. Postings recorded: { $postings }.
# kind=sentence
launcher-scan-summary-read = Companies scanned: { $companies }. Roles recorded: { $recorded }. Still to add: { $pending }.
