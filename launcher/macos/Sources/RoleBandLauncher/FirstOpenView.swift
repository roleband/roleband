import AppKit
import LauncherCore
import SwiftUI

struct SetupView: View {
    @ObservedObject var model: LauncherModel
    @ObservedObject private var notifications: LauncherNotifications
    let close: () -> Void
    init(model: LauncherModel, close: @escaping () -> Void) {
        self.model = model
        notifications = model.notifications
        self.close = close
    }
    @Environment(\.colorScheme) private var scheme
    @Environment(\.colorSchemeContrast) private var contrast
    private var palette: LaunchPalette { LaunchPalette(dark: scheme == .dark, increasedContrast: contrast == .increased) }
    private var steps: [SetupStep] { Self.steps }
    static let steps: [SetupStep] = [.welcome, .connection, .login, .done]

    private func stepName(_ step: SetupStep) -> String { Self.stepName(step) }
    static func stepName(_ step: SetupStep) -> String {
        switch step {
        case .welcome, .installation: "step-welcome"
        case .connection: "first-step-preparing"
        case .login: "step-login"
        case .done: "step-done"
        }
    }
    /// What VoiceOver reads for the step bar: where the person is and how far there is to go, in
    /// one phrase. Installation runs inside the first bar, so it counts as that step.
    static func progressLabel(_ step: SetupStep, copy: LauncherCopy) -> String {
        let shown = step == .installation ? .welcome : step
        let position = (steps.firstIndex(of: shown) ?? 0) + 1
        return copy.text("step-progress", ["current": String(position), "total": String(steps.count),
                                           "name": copy.text(stepName(shown))])
    }
    private var heading: String {
        switch model.step {
        case .welcome, .installation: "first-welcome-title"
        case .connection:
            if model.setupStopKey != nil && model.hostProblem == .portInUse { "host-port-title" }
            else if model.preparationFailed { "first-failed-title" }
            else if model.preparationReady && model.preparation?.modelComplete == true { "first-prepared-title" }
            else { "first-preparing-title" }
        case .login: "first-login-title"
        case .done: "first-done-title"
        }
    }
    private var subtitle: String {
        switch model.step {
        case .welcome, .installation: "first-welcome-body"
        case .connection:
            if let key = model.setupStopKey { key }
            else if model.preparation?.database == "failed" { "first-database-failed" }
            else if model.preparationFailed { "first-service-failed" }
            else if model.preparationReady && model.preparation?.reason == "offline" { "first-offline-body" }
            else if model.preparationReady && model.preparation?.modelComplete == true { "first-prepared-body" }
            else { "first-preparing-body" }
        case .login: "first-login-body"
        case .done: "first-done-body"
        }
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 0) {
            HStack(alignment: .top, spacing: 8) {
                ForEach(steps, id: \.rawValue) { step in
                    VStack(alignment: .leading, spacing: 7) {
                        Capsule().fill(step.rawValue <= model.step.rawValue ? palette.gold : palette.line).frame(height: 3)
                        Text(model.text(stepName(step)))
                            .font(.system(size: 11, weight: step == model.step ? .semibold : .regular))
                            .foregroundStyle(step == model.step ? palette.ink : palette.secondary)
                    }.frame(maxWidth: .infinity, alignment: .leading)
                }
            }.padding(.top, 38).padding(.horizontal, 32)
                .accessibilityElement(children: .ignore).accessibilityLabel(Self.progressLabel(model.step, copy: model.copy))
            ScrollView {
                VStack(alignment: .leading, spacing: 18) {
                    HStack(alignment: .top, spacing: 16) {
                        VStack(alignment: .leading, spacing: 6) {
                            Text(model.text(heading, model.helpValues)).font(.system(size: 22, weight: .bold))
                                .fixedSize(horizontal: false, vertical: true).accessibilityAddTraits(.isHeader)
                            Text(model.text(subtitle, model.setupStopKey == nil ? [:] : model.helpValues))
                                .font(.system(size: 13)).foregroundStyle(palette.secondary)
                                .fixedSize(horizontal: false, vertical: true)
                            // The footer offers the next free port beside this reason.
                            if let refusal = model.setupPortRefusal {
                                Text(model.text(refusal.key, refusal.values)).font(.system(size: 13)).foregroundStyle(palette.warning)
                                    .fixedSize(horizontal: false, vertical: true).accessibilityAddTraits(.updatesFrequently)
                                    .announces(model.text(refusal.key, refusal.values))
                            }
                        }
                        if model.step == .connection {
                            Spacer(minLength: 0)
                            // Beside the heading, where the list below keeps its room however tall it grows.
                            LightView(state: model.preparationLight, greets: model.preparationGreets).accessibilityHidden(true)
                        }
                    }
                    content
                }.padding(.horizontal, 32).padding(.top, 28).padding(.bottom, 20)
                    .frame(maxWidth: .infinity, alignment: .leading)
            }.id(model.step.id)
            Divider()
            footer.padding(.horizontal, 20).frame(height: 60)
        }.frame(width: 540, height: 452).foregroundStyle(palette.ink)
            .background(Color(nsColor: .windowBackgroundColor)).modifier(LauncherTheme())
    }

    @ViewBuilder private var content: some View {
        switch model.step {
        case .welcome, .installation:
            group {
                row("externaldrive", title: "first-prepare", caption: "first-prepare-caption") { EmptyView() }
                rowDivider
                row("person.crop.circle", title: "first-login-choice", caption: "first-login-caption") { EmptyView() }
                rowDivider
                row("arrow.up.right.square", title: "first-open", caption: "first-open-caption") { EmptyView() }
            }
        case .connection:
            group {
                preparationRow("externaldrive", title: "first-database", state: model.setupDatabaseState)
                rowDivider
                VStack(spacing: 0) {
                    row("arrow.down.circle", title: "first-model", caption: modelCaption) {
                        if let preparation = model.preparation, preparation.totalBytes > 0 && preparation.model == "downloading" {
                            Text(preparation.fraction.formatted(.percent.precision(.fractionLength(0)).locale(model.copy.locale)))
                                .font(.system(size: 11, weight: .semibold, design: .monospaced)).foregroundStyle(palette.cyan)
                                .accessibilityHidden(true)
                        } else { mark(model.preparation?.model ?? "waiting") }
                    }
                    if let progress = model.preparation, !progress.modelComplete, progress.totalBytes > 0 {
                        VStack(alignment: .leading, spacing: 4) {
                            ProgressView(value: progress.fraction).tint(palette.cyan).controlSize(.small)
                                .accessibilityLabel(model.text("first-model"))
                            Text(model.preparationBytes).font(.system(size: 11)).foregroundStyle(palette.secondary)
                        }.padding(.leading, 41).padding(.trailing, 10).padding(.bottom, 10)
                    }
                }
                rowDivider
                preparationRow("gearshape.2", title: "first-service", state: model.preparation?.service ?? "waiting")
            }
        case .login:
            VStack(alignment: .leading, spacing: 10) {
                group {
                    row("person.crop.circle", title: "first-login-toggle", caption: loginCaption) {
                        Toggle(model.text("first-login-toggle"), isOn: Binding(get: { model.setupLoginChoice },
                            set: { enabled in Task { await model.chooseSetupLogin(enabled) } }))
                            .labelsHidden().toggleStyle(InkSwitchStyle())
                            .disabled(model.loginBusy)
                    }
                    if model.loginState == .approval {
                        Button(model.text("login-settings")) { model.openLoginSettings() }
                            .buttonStyle(.link).font(.system(size: 12)).padding(.leading, 41).padding(.bottom, 10)
                    }
                    if model.loginError { Text(model.text("login-error")).font(.system(size: 11)).padding(10).announces(model.text("login-error")) }
                    rowDivider
                    row("bell", title: "notifications", caption: awaitsMacOS ? "notifications-waiting" : "first-notifications-caption") {
                        Toggle(model.text("notifications"), isOn: Binding(get: { notifications.isOn },
                            set: { notifications.choose($0) }))
                            .labelsHidden().toggleStyle(InkSwitchStyle())
                    }
                    rowDivider
                    row("arrow.triangle.2.circlepath", title: "update-automatic", caption: "first-updates-caption") {
                        Toggle(model.text("update-automatic"), isOn: Binding(get: { model.updates.automatic },
                            set: { model.updates.setAutomaticChecks($0) }))
                            .labelsHidden().toggleStyle(InkSwitchStyle())
                    }
                }
                Text(model.text("first-settings-note")).font(.system(size: 11)).foregroundStyle(palette.secondary)
                    .fixedSize(horizontal: false, vertical: true)
            }
        case .done:
            VStack(alignment: .leading, spacing: 12) {
                group {
                    HStack(spacing: 14) {
                        Image(nsImage: BrandGlyph.menuBar(.calm)).renderingMode(.template).foregroundStyle(palette.graphic)
                            .frame(width: 36, height: 30).accessibilityHidden(true)
                        Text(model.text("first-menu-hint")).font(.system(size: 13)).fixedSize(horizontal: false, vertical: true)
                        Spacer(minLength: 0)
                    }.padding(10)
                    // Continue asked macOS and led here, so its question is up beside this page.
                    if awaitsMacOS {
                        rowDivider
                        row("bell", title: "notifications", caption: "notifications-waiting") { EmptyView() }
                            .announces(model.text("notifications-waiting"))
                    }
                }
                if model.setupOpenFailed {
                    Label(model.text("setup-browser-error"), systemImage: "exclamationmark.triangle.fill")
                        .font(.system(size: 13)).foregroundStyle(palette.warning).fixedSize(horizontal: false, vertical: true)
                        .announces(model.text("setup-browser-error"))
                }
            }
        }
    }

    private var modelCaption: String {
        switch model.preparation?.model {
        case "ready": "first-model-ready"
        case "unused": "first-model-unused"
        case "verifying": "first-model-verifying"
        case "downloading": "first-model-downloading"
        case "failed": "first-model-failed"
        default: model.preparation?.reason == "offline" ? "first-model-offline" : "first-waiting"
        }
    }
    private var awaitsMacOS: Bool { notifications.isOn && notifications.waiting }
    private var loginCaption: String {
        switch model.loginState {
        case .approval: "first-login-approval"
        default: "first-login-caption"
        }
    }
    private func preparationRow(_ symbol: String, title: String, state: String) -> some View {
        row(symbol, title: title, caption: state == "ready" ? "first-part-ready" : state == "failed" ? "first-part-failed" :
            state == "waiting" ? "first-waiting" : title == "first-database" ? "first-database-creating" : "first-service-starting") {
            mark(state)
        }
    }
    @ViewBuilder private func mark(_ state: String) -> some View {
        if state == "ready" || state == "unused" {
            Image(systemName: "checkmark.circle.fill").foregroundStyle(palette.cyan).accessibilityHidden(true)
        } else if state == "failed" {
            Image(systemName: "exclamationmark.circle.fill").foregroundStyle(palette.warning).accessibilityHidden(true)
        } else if state == "waiting" {
            Image(systemName: model.preparation?.reason == "offline" ? "wifi.slash" : "circle.dashed").foregroundStyle(palette.graphic)
                .accessibilityHidden(true)
        } else { ProgressView().controlSize(.small).frame(width: 14).accessibilityHidden(true) }
    }
    private func group<Content: View>(@ViewBuilder _ content: () -> Content) -> some View {
        VStack(alignment: .leading, spacing: 0, content: content)
            .frame(maxWidth: .infinity).background(palette.card, in: RoundedRectangle(cornerRadius: 10))
            .overlay(RoundedRectangle(cornerRadius: 10).strokeBorder(palette.line, lineWidth: 0.7))
    }
    private var rowDivider: some View { Divider().padding(.leading, 41).padding(.trailing, 10) }
    private func row<Trailing: View>(_ symbol: String, title: String, caption: String,
                                    @ViewBuilder trailing: () -> Trailing) -> some View {
        HStack(spacing: 9) {
            Image(systemName: symbol).font(.system(size: 14)).foregroundStyle(palette.secondary).frame(width: 22).accessibilityHidden(true)
            VStack(alignment: .leading, spacing: 2) {
                Text(model.text(title)).font(.system(size: 13, weight: .medium)).fixedSize(horizontal: false, vertical: true)
                Text(model.text(caption)).font(.system(size: 11)).foregroundStyle(palette.secondary).fixedSize(horizontal: false, vertical: true)
            }
            .accessibilityElement(children: .combine)
            Spacer(minLength: 0)
            trailing().font(.system(size: 14))
        }.padding(.horizontal, 10).padding(.vertical, 8)
    }
    private var footer: some View {
        HStack(spacing: 8) {
            if model.step != .welcome && model.step != .done && model.step != .installation {
                Button(model.text("back")) { model.goBack() }.buttonStyle(LaunchButtonStyle(palette: palette)).disabled(model.loginBusy)
            }
            if model.step != .done {
                Button(model.text("later"), action: close).buttonStyle(.plain).font(.system(size: 12))
                    .help(model.text("first-later-help"))
            }
            Spacer(minLength: 0)
            if model.step == .connection && model.preparationFailed {
                // An engine refused before it started wrote no logs, so there is nothing to show.
                if let directory = model.engineLogDirectory, FileManager.default.fileExists(atPath: directory.path) {
                    Button(model.text("engine-logs")) { NSWorkspace.shared.activateFileViewerSelecting([directory]) }
                        .buttonStyle(LaunchButtonStyle(palette: palette))
                }
                if let suggestion = model.portSuggestion {
                    // Another program holds the port: moving is the way forward, as on the panel.
                    Button(model.text("retry")) { model.startEngine() }
                        .buttonStyle(LaunchButtonStyle(palette: palette)).disabled(model.controlBusy)
                    Button(model.text("port-use", ["port": String(suggestion)])) { model.usePort(suggestion) }
                        .buttonStyle(LaunchButtonStyle(palette: palette, primary: true)).disabled(model.controlBusy)
                } else {
                    Button(model.text("retry")) { model.startEngine() }
                        .buttonStyle(LaunchButtonStyle(palette: palette, primary: true)).disabled(model.controlBusy)
                }
            } else if model.step == .done {
                Button(model.text("skip")) { if model.finish() { close() } }
                    .buttonStyle(LaunchButtonStyle(palette: palette)).disabled(model.completingSetup)
                Button(model.text("first-open")) { Task { if await model.completeAndOpen() { close() } } }
                    .buttonStyle(LaunchButtonStyle(palette: palette, primary: true)).keyboardShortcut(.defaultAction)
                    .disabled(model.completingSetup || model.checking || model.controlBusy)
            } else {
                Button { Task { await model.advanceSetup() } } label: {
                    HStack(spacing: 7) {
                        if model.step == .connection && !model.preparationReady { ProgressView().controlSize(.small).accessibilityHidden(true) }
                        Text(model.text(model.step == .connection && !model.preparationReady ? "first-busy" : "continue"))
                    }
                }.buttonStyle(LaunchButtonStyle(palette: palette, primary: true)).keyboardShortcut(.defaultAction)
                    .disabled(model.loginBusy || (model.step == .connection && !model.preparationReady))
            }
        }
    }
}
