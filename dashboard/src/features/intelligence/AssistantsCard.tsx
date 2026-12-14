// Card 2: assistant apps, which reach RoleBand through the `roleband` command.
// Cloud-connected, and it says so.
//
// The card is the one consent (docs/decisions/0017): one switch lets apps
// connect, and from then on they get everything. Most people turn it on, set
// up one app and never come back, so the card holds only that. The switch's
// frame holds the apps it governs. Once it is on, a gear beside it sets what
// all apps get, and a gear on each app's card narrows that for the app
// (docs/decisions/0033); the card's last line names what each holds back, and
// only that. Until the switch is on, Connect waits and the gears are absent,
// their places kept so nothing moves when they appear.
//
// Each card is one row: the app, what the engine knows of it
// (`AgentAppState`: what the app's own settings say, and its most recent
// call), and two buttons that each do one thing. The connection button shows
// the command (Connect, Update, or Connected for a reconnect), or Allow while
// the app's new credential waits for the person (docs/decisions/0048); the
// gear sets what the app gets, and holds Revoke for the app's credential.
import { errorText } from "../../api/errorText";
import { useCallback, useEffect, useRef, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { ageLabel } from "../../format";
import { list } from "../../copy/format";
import { type AgentAccessChoices, type AgentAccessState, type AppAccessChoices, CLI_GUIDE_URL, api } from "../../api";
import {
  AssistantMark, Button, CardMessage, Dialog, ExternalLink, Icon, RouterLink, Switch, type AssistantApp,
} from "../../ui";
import {
  AgentAccessDialog,
  AppAccessDialog,
  CATEGORIES,
  GROUPS,
  appHeldBack,
  categoryChoice,
  groupChoice,
  groupLocked,
} from "./AgentAccessDialog";
import { OriginBadge } from "./OriginBadge";
import { ACTIVITY_ROUTE } from "../../routing/paths";
import { ASSISTANT_APP_PARAM, LANDINGS, useLanding } from "../../routing/landing";
import {
  aiAssistantsCardAllowAssistantAppsToConnect,
  aiAssistantsCardAllowAssistantAppsToConnect2,
  aiAccessDialogAppTitle,
  aiAccessDialogTitle,
  aiAssistantsCardAllApps,
  aiAssistantsCardAllow,
  aiAssistantsCardAnthropic,
  aiAssistantsCardAppState,
  aiAssistantsCardAssistantApps,
  aiAssistantsCardAssistantApps2,
  aiAssistantsCardAnyAppThatCanRunCommands,
  aiAssistantsCardAppClaudeCode,
  aiAssistantsCardAppCodexApp,
  aiAssistantsCardAppOtherApp,
  aiAssistantsCardChangesOff,
  aiAssistantsCardClipboardAccessWasBlockedSelect,
  aiAssistantsCardConnect,
  aiAssistantsCardConnectAnotherApp,
  aiAssistantsCardConnectClaudeCode,
  aiAssistantsCardConnected,
  aiAssistantsCardCredentialState,
  aiAssistantsCardConnectTheCodexApp,
  aiAssistantsCardCopy,
  aiAssistantsCardActivity,
  aiAssistantsCardDone,
  aiAssistantsCardLetTheAppRunCommands,
  aiAssistantsCardCommandGuide,
  aiAssistantsCardLocalOnly,
  aiAssistantsCardNotShared,
  aiAssistantsCardOffNothingLeavesThisComputer,
  aiAssistantsCardOpenai,
  aiAssistantsCardOtherUsed,
  aiAssistantsCardReadOnly,
  aiAssistantsCardReconnect,
  aiAssistantsCardRunThisOnceInA,
  aiAssistantsCardUpdate,
  aiAssistantsCardUpToTheApp,
  aiAssistantsCardWhatAppsDo,
} from "../../copy/gen/ai";

type App = "claude-code" | "codex" | "other";

/** The hosts `roleband connect` sets up, each with the command the engine
 *  serves for it, plus the open door: any app that can run a command can call
 *  `roleband`, so a third tile asks it to start with `roleband capabilities`.
 *  `mark` names the app's own mark; its absence means the tile wears a UI glyph
 *  instead: marks and glyphs stay split by domain, and "any app" is not a
 *  product. */
const APPS: Record<
  App,
  { name: string; service: string; mark?: AssistantApp; connect: string }
> = {
  "claude-code": {
    get name() { return aiAssistantsCardAppClaudeCode(); },
    get service() { return aiAssistantsCardAnthropic(); },
    mark: "claude-code",
    get connect() { return aiAssistantsCardConnectClaudeCode(); },
  },
  codex: {
    get name() { return aiAssistantsCardAppCodexApp(); },
    get service() { return aiAssistantsCardOpenai(); },
    mark: "codex",
    get connect() { return aiAssistantsCardConnectTheCodexApp(); },
  },
  other: {
    get name() { return aiAssistantsCardAppOtherApp(); },
    get service() { return aiAssistantsCardAnyAppThatCanRunCommands(); },
    get connect() { return aiAssistantsCardConnectAnotherApp(); },
  },
};

type AppState = AgentAccessState["apps"][number];

/** What one tile shows: its second line, whether it is connected, and the
 *  step its connection button offers when it needs one. A connected host that has called says when,
 *  the stronger fact; a host whose files need a step names it, whatever its
 *  calls say, since the step is what the person can act on. The open door
 *  has no files to read: it shows only its last call. */
function tileView(app: App, state: AppState | undefined, now: number): {
  line: string;
  done: boolean;
  step: "connect" | "update" | "allow" | null;
} {
  const service = APPS[app].service;
  // A credential that does not work outranks what the files say: the app's
  // calls are refused until the person allows it, or connects it again.
  const credential = state?.credential ?? null;
  if (credential && (credential.state === "pending" || credential.waiting)) {
    return { line: aiAssistantsCardCredentialState({ state: "pending", service }), done: false, step: "allow" };
  }
  if (credential?.state === "revoked") {
    return { line: aiAssistantsCardCredentialState({ state: "revoked", service }), done: false, step: "connect" };
  }
  const age = state?.last_call_at
    ? ageLabel(Math.max(0, now - Date.parse(state.last_call_at)) / 3_600_000)
    : null;
  if (app === "other") {
    return age
      ? { line: aiAssistantsCardOtherUsed({ age }), done: true, step: null }
      : { line: service, done: false, step: "connect" };
  }
  const connection = state?.connection ?? null;
  if (connection === "outdated") {
    return { line: aiAssistantsCardAppState({ state: "outdated", service, age: "" }), done: true, step: "update" };
  }
  if (connection === "rule_missing") {
    return { line: aiAssistantsCardAppState({ state: "rule-missing", service, age: "" }), done: false, step: "connect" };
  }
  // Connect never changes the app's sandbox mode, so it is offered no button.
  if (connection === "read_only") {
    return { line: aiAssistantsCardAppState({ state: "read-only", service, age: "" }), done: false, step: null };
  }
  const used = age ? aiAssistantsCardAppState({ state: "used", service, age }) : null;
  if (connection === "connected") {
    return { line: used ?? aiAssistantsCardAppState({ state: "connected", service, age: "" }), done: true, step: null };
  }
  // A call made before the skill was removed, or without one: the call is a
  // fact worth keeping, but the app is not set up, so Connect stays offered.
  return { line: used ?? service, done: false, step: "connect" };
}

/** What the open door's app is asked to run first. */
const FIRST_COMMAND = /* not copy */ "roleband capabilities";

const names = (rows: readonly { name: () => string }[]) => list(rows.map((row) => row.name()));

/** What all apps are kept from, one sentence per kind of choice, and nothing
 *  when they get everything. */
function heldBack(state: AgentAccessState): string[] {
  const notShared = CATEGORIES.filter((c) => categoryChoice(state, c.id) === "not_shared");
  const localOnly = CATEGORIES.filter((c) => categoryChoice(state, c.id) === "local_only");
  const off = GROUPS.filter((g) => groupChoice(state, g.id) === "off");
  const lines: string[] = [];
  if (notShared.length) lines.push(aiAssistantsCardNotShared({ list: names(notShared) }));
  if (localOnly.length) lines.push(aiAssistantsCardLocalOnly({ list: names(localOnly) }));
  if (off.length === GROUPS.length) lines.push(aiAssistantsCardReadOnly());
  else if (off.length) lines.push(aiAssistantsCardChangesOff({ list: names(off) }));
  return lines;
}

/** What one app is kept from beyond what all apps are, which its own line
 *  names without repeating the line for all apps. */
function appLines(state: AgentAccessState, app: App): string[] {
  const held = appHeldBack(state, state.apps.find((item) => item.app === app));
  const lines: string[] = [];
  if (held.categories.length) lines.push(aiAssistantsCardNotShared({ list: names(held.categories) }));
  const allOff = GROUPS.every((g) => groupLocked(state, g.id) || held.groups.some((h) => h.id === g.id));
  if (held.groups.length && allOff) lines.push(aiAssistantsCardReadOnly());
  else if (held.groups.length) lines.push(aiAssistantsCardChangesOff({ list: names(held.groups) }));
  return lines;
}

/** The card's last line: one line per owner of a choice, all apps first, each
 *  led by its owner's name, and nothing for an owner that holds nothing back. */
function footLines(state: AgentAccessState): { owner: string; key: string; text: string }[] {
  const owners = [
    { key: "all", owner: aiAssistantsCardAllApps(), lines: heldBack(state) },
    ...(Object.keys(APPS) as App[]).map((app) => ({ key: app, owner: APPS[app].name, lines: appLines(state, app) })),
  ];
  return owners.filter((one) => one.lines.length).map(({ key, owner, lines }) => ({ key, owner, text: lines.join(" ") }));
}

function AppMark({ app }: { app: App }) {
  return APPS[app].mark ? (
    <AssistantMark app={APPS[app].mark!} display={APPS[app].name} size={22} />
  ) : (
    <Icon name="grid" size={20} />
  );
}

export function AssistantsCard() {
  const [state, setState] = useState<AgentAccessState | null>(null);
  const [setup, setSetup] = useState<App | null>(null);
  // Which gear's dialog is open: the one for all apps, or one app's.
  const [editing, setEditing] = useState<App | "all" | null>(null);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // Read once per load: "5m ago" is the age the engine answered with.
  const [now, setNow] = useState(() => Date.now());
  const loaded = useCallback((next: AgentAccessState) => {
    setState(next);
    setNow(Date.now());
  }, []);
  // Counts the requests started. A read answers only if nothing started after
  // it: a later read saw newer files, and a save started or finished after it
  // answers with the access as saved, which the read may predate.
  const requests = useRef(0);
  const read = useCallback(() => {
    const ticket = ++requests.current;
    return api.agentAccess().then((next) => {
      if (requests.current === ticket) loaded(next);
    });
  }, [loaded]);

  useEffect(() => {
    read().catch((e) => setError(errorText(e)));
  }, [read]);

  // The person runs the command while the dialog is open, so its close is when
  // the tiles may have changed. A failed read keeps the tiles as they were, and
  // the next close reads again.
  const closeSetup = () => {
    setSetup(null);
    read().catch(() => undefined);
  };

  const save = async (write: () => Promise<AgentAccessState>) => {
    requests.current += 1;
    setSaving(true);
    setError(null);
    try {
      const next = await write();
      requests.current += 1;
      loaded(next);
    } catch (e) {
      setError(errorText(e));
    } finally {
      setSaving(false);
    }
  };

  const allowed = state?.enabled ?? false;
  // Changes ride on the connection: turning it on allows them, and each kind
  // the person switched off stays off, since the save leaves the groups out.
  const connect = (next: boolean) => save(() => api.setAgentAccess({ enabled: next, allow_writes: next }));
  const customize = (choices: AgentAccessChoices) => save(() => api.patchAgentAccess(choices));
  const customizeApp = (app: App) => (choices: AppAccessChoices) => save(() => api.patchAppAccess(app, choices));
  // Refused only when the app's access changed since the card read it, so the
  // card reads it again and the error stands beside what is true now.
  const credentialSave = (write: () => Promise<AgentAccessState>) =>
    save(() => write().catch(async (e: unknown) => {
      await read().catch(() => undefined);
      throw e;
    }));
  const allowApp = (app: Exclude<App, "other">) => credentialSave(() => api.allowAppCredential(app));
  const revokeApp = (app: Exclude<App, "other">) => credentialSave(() => api.revokeAppCredential(app));

  // A link to connect lands on the switch while it is off, then on the app it
  // names, or else the first app still to connect; a link to choose what apps
  // may do, on the gear.
  const card = useRef<HTMLElement>(null);
  const [search] = useSearchParams();
  const named = search.get(ASSISTANT_APP_PARAM);
  const toggle = () => card.current?.querySelector<HTMLElement>(".intel-access-gate input");
  const appButton = () =>
    (named && card.current?.querySelector<HTMLElement>(`[data-app="${CSS.escape(named)}"] .intel-connect`))
    || card.current?.querySelector<HTMLElement>(".intel-connect:not(.is-connected)");
  useLanding(LANDINGS.assistantApps, card, () => (allowed ? appButton() ?? toggle() : toggle()), state != null);
  useLanding(LANDINGS.assistantAccess, card, () =>
    allowed ? card.current?.querySelector<HTMLElement>(".intel-access-gate .intel-gear") : toggle(),
  state != null);

  const lines = state ? footLines(state) : [];
  const waiting = allowed ? undefined : aiAssistantsCardAllowAssistantAppsToConnect2();
  // The gear's place is kept while the switch is off, so turning it on moves nothing.
  const gear = (label: string, open: () => void) =>
    allowed ? (
      <Button className="ui-btn-strong ui-btn-square intel-gear" aria-label={label} title={label} onClick={open}>
        <Icon name="gear" size={18} />
      </Button>
    ) : (
      <span className="intel-gear-slot" aria-hidden="true" />
    );

  return (
    <section ref={card} className="intel-card" aria-label={aiAssistantsCardAssistantApps2()}>
      <div className="intel-head">
        <div className="intel-head-title">
          <h2>{aiAssistantsCardAssistantApps()}</h2>
          <OriginBadge origin="cloud" />
        </div>
        <span className="intel-aside">
          {aiAssistantsCardOffNothingLeavesThisComputer({ choice: allowed ? "yes" : "no" })}
        </span>
      </div>

      <div className="intel-access-group">
        <div className="intel-access-gate">
          <Switch
            checked={allowed}
            disabled={saving || state == null}
            onChange={connect}
            label={aiAssistantsCardAllowAssistantAppsToConnect()}
          />
          <div className="intel-access-gate-copy">
            <b className="intel-grant-name">{aiAssistantsCardAllowAssistantAppsToConnect()}</b>
            {/* Once on, the person knows what apps read; the sentence that
                stays is the one no setting changes. */}
            {!allowed && <span className="intel-access-gate-note">{aiAssistantsCardWhatAppsDo()}</span>}
            <span className="intel-access-gate-note">{aiAssistantsCardUpToTheApp()}</span>
          </div>
          {gear(aiAccessDialogTitle(), () => setEditing("all"))}
        </div>

        <div className="intel-tiles">
          {(Object.keys(APPS) as App[]).map((app) => {
            const view = tileView(app, state?.apps.find((item) => item.app === app), now);
            const connected = view.done && view.step == null;
            return (
              <div key={app} className={`intel-tile${allowed ? "" : " is-waiting"}`} data-app={app}>
                <span className="intel-tile-mark">
                  <AppMark app={app} />
                </span>
                <span>
                  <span className="intel-tile-name">{APPS[app].name}</span>
                  <span className="intel-tile-state">{view.line}</span>
                </span>
                <span className="intel-tile-acts">
                  {view.step == null && !view.done ? (
                    // No button that cannot help; its place is kept, so the gears stay in one column.
                    <span className="intel-connect-slot" aria-hidden="true" />
                  ) : (
                    <Button
                      className={`intel-connect${connected ? " is-connected" : " ui-btn-strong"}`}
                      disabled={!allowed || (view.step === "allow" && saving)}
                      title={waiting ?? (connected ? aiAssistantsCardReconnect() : undefined)}
                      onClick={() => (view.step === "allow" && app !== "other" ? allowApp(app) : setSetup(app))}
                    >
                      {connected && <Icon name="check" size={16} />}
                      {view.step === "update"
                        ? aiAssistantsCardUpdate()
                        : view.step === "allow"
                          ? aiAssistantsCardAllow()
                          : connected
                            ? aiAssistantsCardConnected()
                            : aiAssistantsCardConnect()}
                    </Button>
                  )}
                  {gear(aiAccessDialogAppTitle({ app: APPS[app].name }), () => setEditing(app))}
                </span>
              </div>
            );
          })}
        </div>
      </div>

      <div className="intel-access-foot">
        <span className="intel-access-held">
          {lines.map((line) => (
            <span key={line.key}>
              <b>{line.owner}</b>
              {/* not copy */ " · "}
              {line.text}
            </span>
          ))}
        </span>
        <RouterLink variant="link" to={ACTIVITY_ROUTE}>
          {aiAssistantsCardActivity()}
        </RouterLink>
      </div>

      {error && editing == null && (
        <CardMessage role="alert">
          {error}
        </CardMessage>
      )}

      {state && setup && (
        <SetupDialog app={setup} state={state} onClose={closeSetup} />
      )}
      {state && editing === "all" && (
        <AgentAccessDialog
          state={state}
          saving={saving}
          error={error}
          onChange={customize}
          onClose={() => setEditing(null)}
        />
      )}
      {state && editing != null && editing !== "all" && (
        <AppAccessDialog
          app={editing}
          name={APPS[editing].name}
          mark={<AppMark app={editing} />}
          state={state}
          saving={saving}
          error={error}
          onChange={customizeApp(editing)}
          onRevoke={editing === "other" ? undefined : () => revokeApp(editing)}
          onClose={() => setEditing(null)}
        />
      )}
    </section>
  );
}

function SetupDialog({
  app,
  state,
  onClose,
}: {
  app: App;
  state: AgentAccessState;
  onClose: () => void;
}) {
  const [copied, setCopied] = useState(false);
  const [copyError, setCopyError] = useState<string | null>(null);
  // A named host's command comes from the engine, which serves one for every
  // host `roleband connect` sets up.
  const value =
    app === "other"
      ? FIRST_COMMAND
      : (state.connect.find((item) => item.host === app)?.command ?? "");

  const copy = async () => {
    try {
      await navigator.clipboard.writeText(value);
      setCopied(true);
      setCopyError(null);
    } catch {
      setCopyError(
        aiAssistantsCardClipboardAccessWasBlockedSelect(),
      );
    }
  };

  return (
    <Dialog
      isOpen
      onClose={onClose}
      label={APPS[app].connect}
      width={520}
      className="app-overlay"
    >
      <div className="ledger-form">
        <h3>{APPS[app].connect}</h3>
        <p className="intel-dialog-note">
          {app === "other"
            ? aiAssistantsCardLetTheAppRunCommands()
            : aiAssistantsCardRunThisOnceInA()}
        </p>
        <pre className="intel-snippet">{value}</pre>
        <p className="intel-dialog-note">
          <ExternalLink href={CLI_GUIDE_URL}>{aiAssistantsCardCommandGuide()}</ExternalLink>
        </p>
        {copyError && (
          <p className="intel-dialog-note" role="alert">
            {copyError}
          </p>
        )}
        <div className="ledger-form-actions">
          <Button className="ui-btn-strong" onClick={onClose}>
            {aiAssistantsCardDone()}
          </Button>
          <Button variant="primary" onClick={copy}>
            <Icon name="copy" size={16} />
            {aiAssistantsCardCopy({ choice: (copied) ? "yes" : "no" })}
          </Button>
        </div>
      </div>
    </Dialog>
  );
}
