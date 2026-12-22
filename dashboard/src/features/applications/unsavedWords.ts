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
  /** A save of them is on its way. */
  saving: boolean;
}

const kept = new Map<string, Kept>();
const watchers = new Set<() => void>();

const put = (field: string, next: Kept | null) => {
  if (next) kept.set(field, next);
  else if (!kept.delete(field)) return;
  for (const changed of [...watchers]) changed();
};
const watch = (changed: () => void) => {
  watchers.add(changed);
  return () => void watchers.delete(changed);
};
/** By value: words typed and taken back are the words that were sent. */
const same = (a: unknown, b: unknown) => a === b || JSON.stringify(a) === JSON.stringify(b);

/** Keeps `words` as what the field holds; null drops them. */
function type<T>(field: string, words: T | null) {
  const now = kept.get(field);
  put(field, words == null ? null : { words, typing: now?.typing ?? Symbol(field), saving: now?.saving ?? false });
}

async function send<T>(field: string, write: (words: T) => Promise<boolean>, landed?: () => void): Promise<void> {
  const sent = kept.get(field);
  // One save at a time: a second Enter, or the field drawn again meanwhile,
  // sends nothing.
  if (!sent || sent.saving) return;
  put(field, { ...sent, saving: true });
  let saved = false;
  try {
    saved = await write(sent.words as T);
  } finally {
    const now = kept.get(field);
    if (now?.typing === sent.typing) {
      if (saved && same(now.words, sent.words)) {
        landed?.();
        put(field, null);
      } else put(field, { ...now, saving: false });
    }
  }
}

/** Drops what a field holds, for a caller that does not draw it. */
export const dropUnsavedWords = (field: string) => put(field, null);
/** Drops every field's words; each test starts with none, as a page load does. */
export const forgetUnsavedWords = () => {
  kept.clear();
};

export interface UnsavedWords<T> {
  /** What is typed; null when nothing is. An edit opened and left as it was
   *  has nothing typed: whoever draws it shows the saved words. */
  words: T | null;
  /** Their save is on its way. */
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
  const now = useSyncExternalStore(watch, () => kept.get(field));
  return {
    words: (now?.words as T | undefined) ?? null,
    saving: now?.saving ?? false,
    type: useCallback((words: T | null) => type(field, words), [field]),
    send: useCallback((write: (words: T) => Promise<boolean>, landed?: () => void) => send(field, write, landed), [field]),
  };
}
