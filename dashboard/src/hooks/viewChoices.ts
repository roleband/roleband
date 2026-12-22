import { useEffect, useSyncExternalStore } from "react";
import { shellApi } from "../api/shell";
import { browserChoices, forgetBrowserKeys } from "./viewChoicesInBrowser";
import { forgetViewChoicesRead, heldViewChoices, readViewChoices } from "./viewChoicesRead";

/* How the person arranged what the screens show: the Workspace's blocks, the
 * Pipeline's columns, crossings dismissed, a posting's folded section, each
 * screen's filters. Kept in the database with their settings, one choice per
 * name, so a cleared browser or another one shows the same screens
 * (docs/decisions/0027-view-choices-in-local-database.md).
 *
 * Read once per page load, before the first render when the answer is quick
 * (main.tsx), and held here for every screen: a screen reads its choice at
 * once, as it read browser storage before. A change shows at once and is saved
 * in the background. Saves of one choice go one at a time, and while one is on
 * its way only the latest change waits behind it, so a burst of changes is two
 * saves and the database keeps the last. What a value means is each screen's
 * own business: a screen decodes what it reads, as it did from the browser. */

type Choices = Record<string, unknown>;
type State = "reading" | "answered" | "failed";

let choices: Choices = {};
let state: State | null = null;
/** Moves on with each reset, so a read or a save begun before one lands
 *  nowhere after it. */
let generation = 0;
/** Choices made on this page before the read answered: they outrank it. */
const madeHere = new Set<string>();
/** A change that builds on what was saved, made before that was read. */
interface Waiting { change: (saved: unknown) => unknown; settle: (saved: boolean) => void }
/** Such changes by choice, in order: shown on this page, and made to the
 *  saved value once a read answers. */
const waiting = new Map<string, Waiting[]>();
const listeners = new Set<() => void>();
const publish = (next: Choices) => {
  choices = next;
  listeners.forEach((listener) => listener());
};

function adopt(read: Choices): void {
  const mine = Object.fromEntries([...madeHere].filter((name) => name in choices).map((name) => [name, choices[name]]));
  state = "answered";
  publish({ ...read, ...mine });
  // What a browser still holds is as much the person's as what the database
  // does: a waiting change is made to it where the database has none.
  const held = [...browserChoices()];
  const kept: Choices = Object.assign({}, ...held.map((one) => one.choices));
  const made = new Map<string, Promise<boolean>>();
  for (const [name, changes] of [...waiting]) {
    const saved = name in choices ? choices[name] : kept[name];
    made.set(name, setViewChoice(name, changes.reduce((value, { change }) => change(value), saved)));
  }
  moveFromBrowser(held, made);
}

/** Starts the read when nothing has asked yet; `again` asks once more after
 *  a failure, which only a screen opening does, never every render. */
function ensureRead(again = false): void {
  if (state === "reading" || state === "answered" || (state === "failed" && !again)) return;
  const held = heldViewChoices();
  if (held) return adopt(held);
  state = "reading";
  const mine = generation;
  void readViewChoices().then((read) => {
    if (mine !== generation) return;
    if (read) adopt(read);
    else {
      state = "failed";
      publish(choices);
      // Said as not saved, and kept: a later read that answers still makes them.
      for (const changes of waiting.values()) changes.forEach(({ settle }) => settle(false));
    }
  });
}

/** Every choice as last made; empty until the read answers. */
export function viewChoicesNow(): Choices {
  ensureRead();
  return choices;
}

/** One choice as last made, or undefined when the person has not made it
 *  (or the read has not answered yet): the screen then shows its default. */
export function viewChoice(name: string): unknown {
  ensureRead();
  return choices[name];
}

const queued = new Map<string, { value: unknown; settled: ((saved: boolean) => void)[] }>();
const sending = new Set<string>();

async function send(name: string): Promise<void> {
  const mine = generation;
  sending.add(name);
  for (let next = queued.get(name); next; next = queued.get(name)) {
    queued.delete(name);
    const { value } = next;
    const saved = await Promise.resolve().then(() => shellApi.saveViewChoice(name, value)).then(() => true, () => false);
    next.settled.forEach((settle) => settle(saved));
    // After a reset the saves queued are the new page's, sent by its own loop.
    if (mine !== generation) return;
  }
  sending.delete(name);
}

/** Makes a choice: shown at once, then saved. Answers false when the save
 *  failed; the choice still holds on this page until it is reloaded. */
export function setViewChoice(name: string, value: unknown): Promise<boolean> {
  ensureRead();
  madeHere.add(name);
  // The value takes the place of the changes still waiting, so they are saved
  // when it is.
  const replaced = waiting.get(name) ?? [];
  waiting.delete(name);
  publish({ ...choices, [name]: value });
  return new Promise<boolean>((settle) => {
    const next = queued.get(name);
    if (next) {
      next.value = value;
      next.settled.push(settle);
      return;
    }
    queued.set(name, { value, settled: [settle] });
    if (!sending.has(name)) void send(name);
  }).then((saved) => {
    replaced.forEach(({ settle }) => settle(saved));
    return saved;
  });
}

/** Changes a choice built on what was saved: a list added to, an order moved
 *  in. Shown at once. Where the saved choices are not in hand, the page holds
 *  defaults, and a value built on them would replace what the person saved: the
 *  change waits instead, and is made to the saved value when a read answers.
 *  Answers false when it was not saved; it still holds on this page. */
export function changeViewChoice(name: string, change: (saved: unknown) => unknown): Promise<boolean> {
  ensureRead(true);
  if (read() || madeHere.has(name)) return setViewChoice(name, change(choices[name]));
  publish({ ...choices, [name]: change(choices[name]) });
  return new Promise((settle) => {
    waiting.set(name, [...(waiting.get(name) ?? []), { change, settle }]);
  });
}

function onViewChoices(listener: () => void): () => void {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

const snapshot = () => choices;
const answered = () => state === "answered" || state === "failed";
const read = () => state === "answered";

/** Whether the saved choices are in hand. A write that builds on what was
 *  saved (a list it adds to, an order it changes) asks first: before the read
 *  answers, and after one that failed, the page holds defaults, and a value
 *  built from them would replace what the person saved. */
export function viewChoicesRead(): boolean {
  ensureRead();
  return read();
}

/** The same, kept current: an effect that waited for the read runs again
 *  when it answers. */
export function useViewChoicesRead(): boolean {
  ensureRead();
  return useSyncExternalStore(onViewChoices, read);
}

/** Every choice, kept current: a late read or a change made elsewhere on the
 *  page draws again. */
export function useViewChoices(): Choices {
  ensureRead();
  return useSyncExternalStore(onViewChoices, snapshot);
}

/** One yes-or-no choice, kept current, or `fallback` until the person makes
 *  it. Draws again only when that choice changes, so the app shell can read
 *  one without drawing again on every other screen's choice. */
export function useViewChoiceFlag(name: string, fallback: boolean): boolean {
  ensureRead();
  return useSyncExternalStore(onViewChoices, () => {
    const value = choices[name];
    return typeof value === "boolean" ? value : fallback;
  });
}

/** Whether the read has answered, so a screen whose first frame would show
 *  a default and then jump can wait for it. A failed read counts: the screen
 *  shows its defaults. */
export function useViewChoicesAnswered(): boolean {
  useEffect(() => ensureRead(true), []);
  return useSyncExternalStore(onViewChoices, answered);
}

/** Moves the choices a browser kept before they moved here: each into the
 *  database when the database holds none, then out of the browser once it is
 *  saved there. `made` holds the saves of changes already made to one of them.
 *  A save that fails leaves the browser's copy for the next visit to move. */
function moveFromBrowser(held: ReturnType<typeof browserChoices>, made: ReadonlyMap<string, Promise<boolean>>): void {
  for (const { keys, choices: kept } of held) {
    const saves = Object.entries(kept).map(([name, value]) =>
      made.get(name) ?? (name in choices ? true : setViewChoice(name, value)));
    void Promise.all(saves).then(
      (saved) => saved.every(Boolean) && forgetBrowserKeys(keys),
    );
  }
}

/** Forgets every choice and save, as on a fresh page; `seed` stands in for
 *  the database's answer. For tests. */
export function forgetViewChoices(seed?: Choices): void {
  generation += 1;
  choices = seed ?? {};
  state = seed ? "answered" : null;
  madeHere.clear();
  waiting.clear();
  queued.clear();
  sending.clear();
  forgetViewChoicesRead();
}
