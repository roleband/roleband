/**
 * Whether a key belongs to an input method's composition (Chinese, Japanese,
 * Korean): the Enter that picks a candidate ends the composition and is not
 * the person pressing Enter. WebKit, which the Mac app runs on, sends that
 * Enter with `isComposing` false and `keyCode` 229, so both are read.
 */
export function composing(event: KeyboardEvent): boolean {
  return event.isComposing || event.keyCode === 229;
}
