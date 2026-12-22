import { useCallback, useSyncExternalStore } from "react";

/* Words typed and not saved yet, kept by the role and the field they were
 * typed in, not by the component that draws the field. The Workspace leaves
 * the page whenever the person looks at the Posting tab, opens another role
 * or goes back, and a save can land or fail after it has gone: the words wait
 * here for the field to come back. In memory on purpose, as the notes page
 * keeps its own (NotesEditor): they last until they are saved, dropped by
 * Cancel or Escape, or the app's page closes. */

interface Kept {
  words: unknown;
  /** One typing of these words, from the first until they are saved or
   *  dropped: a save that lands on a later one leaves it alone. */
  typing: symbol;
}

const kept = new Map<string, Kept>();
/** The fields with a save on its way. Apart from the words, which Cancel drops
 *  while the save it cannot call back is still out. */
const saving = new Set<string>();
/** By field: a long history draws a field for each of its comments, and a key
 *  typed in one is nothing to the others. */
const watchers = new Map<string, Set<() => void>>();

const tell = (field: string) => {
  for (const changed of [...(watchers.get(field) ?? [])]) changed();
};
const put = (field: string, next: Kept | null) => {
  if (next) kept.set(field, next);
  else if (!kept.delete(field)) return;
  tell(field);
};
const watch = (field: string, changed: () => void) => {
  const mine = watchers.get(field) ?? new Set();
  watchers.set(field, mine.add(changed));
  return () => {
    mine.delete(changed);
    if (mine.size === 0 && watchers.get(field) === mine) watchers.delete(field);
  };
};
/** By value: words typed and taken back are the words that were sent. */
const same = (a: unknown, b: unknown) => a === b || JSON.stringify(a) === JSON.stringify(b);

/** Keeps `words` as what the field holds; null drops them. */
function type<T>(field: string, words: T | null) {
  const now = kept.get(field);
  put(field, words == null ? null : { words, typing: now?.typing ?? Symbol(field) });
}

async function send<T>(field: string, write: (words: T) => Promise<boolean>, landed?: () => void): Promise<void> {
  const sent = kept.get(field);
  // One save at a time: a second Enter, the field drawn again meanwhile, or
  // an edit cancelled and written again sends nothing.
  if (!sent || saving.has(field)) return;
  saving.add(field);
  tell(field);
  let saved = false;
  try {
    saved = await write(sent.words as T);
  } finally {
    saving.delete(field);
    const now = kept.get(field);
    if (saved && now?.typing === sent.typing && same(now.words, sent.words)) {
      landed?.();
      kept.delete(field);
    }
    tell(field);
  }
}

/** Drops what a field holds, for a caller that does not draw it. */
export const dropUnsavedWords = (field: string) => put(field, null);
/** Drops every field's words; each test starts with none, as a page load does. */
export const forgetUnsavedWords = () => {
  kept.clear();
  saving.clear();
};

export interface UnsavedWords<T> {
  /** What is typed; null when nothing is. An edit opened and left as it was
   *  has nothing typed: whoever draws it shows the saved words. */
  words: T | null;
  /** A save of this field is on its way, of these words or of ones since dropped. */
  saving: boolean;
  type: (words: T | null) => void;
  /** Saves what is typed, unless a save of it is on its way; `write` answers
   *  whether it was kept. Once it was, with nothing typed since, `landed`
   *  runs and the words are dropped: an add line is empty, an edit closed.
   *  Words typed meanwhile stay, and so do words that were not kept. */
  send: (write: (words: T) => Promise<boolean>, landed?: () => void) => Promise<void>;
}

/** The unsaved words of one field, named by what it writes and its role
 *  (`comment:101`), the same wherever and whenever the field is drawn. */
export function useUnsavedWords<T>(field: string): UnsavedWords<T> {
  const watching = useCallback((changed: () => void) => watch(field, changed), [field]);
  const now = useSyncExternalStore(watching, () => kept.get(field));
  const out = useSyncExternalStore(watching, () => saving.has(field));
  return {
    words: (now?.words as T | undefined) ?? null,
    saving: out,
    type: useCallback((words: T | null) => type(field, words), [field]),
    send: useCallback((write: (words: T) => Promise<boolean>, landed?: () => void) => send(field, write, landed), [field]),
  };
}
