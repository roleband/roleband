/** How often the wait looks again, and how long it waits at most: a stylesheet
 *  that never arrives must not keep a screen from being drawn. */
const LOOK_AGAIN_MS = 16;
const AT_MOST_MS = 2_000;

/** A stylesheet has loaded and the page is not drawn with it yet. */
function anyHeldBack(): boolean {
  const inEffect = new Set<StyleSheet>(document.styleSheets);
  return Array.from(document.querySelectorAll<HTMLLinkElement>('link[rel="stylesheet"]'))
    .some(({ sheet }) => sheet !== null && !inEffect.has(sheet));
}

/** Settles once every stylesheet that has loaded is in effect. A chunk's import
 *  waits for its stylesheets to load, which in WebKit is not enough: it holds
 *  back every loaded sheet while any other is still loading, as the ones of the
 *  screens fetched ahead are, and what is drawn meanwhile is drawn without
 *  them, at another size. */
export async function stylesInEffect(): Promise<void> {
  const until = performance.now() + AT_MOST_MS;
  while (anyHeldBack() && performance.now() < until) {
    await new Promise((resolve) => setTimeout(resolve, LOOK_AGAIN_MS));
  }
}
