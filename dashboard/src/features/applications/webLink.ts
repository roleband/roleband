/** The rule the engine holds a meeting link to (`_web_link` in
 *  `tracker/agents/pursuits.py`): empty, or a web address with its scheme, its
 *  two slashes and a host, on one line. A bare host is refused rather than
 *  given a scheme, as `meet.google.com/x` could be a path as well as a site.
 *  `new URL` reads `https:host` as `https://host` where the engine finds no
 *  host, so the slashes are asked for in the text itself. A control character
 *  would end a line of the calendar file the link is written into.
 *  `pipelineRules.test.ts` keeps the two sides equal. */
export function isWebLink(text: string): boolean {
  const link = text.trim();
  if (!link) return true;
  if (hasControl(link) || !/^https?:\/\//i.test(link)) return false;
  try {
    return new URL(link).host !== "";
  } catch {
    return false;
  }
}

/** Whether `text` holds a control character: a line break, a tab, or another
 *  below the space, or DEL. */
function hasControl(text: string): boolean {
  return [...text].some((ch) => ch.charCodeAt(0) < 32 || ch.charCodeAt(0) === 127);
}
