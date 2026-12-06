import { Fragment, useEffect, useSyncExternalStore, type ReactNode } from "react";
import { MemoryRouter } from "react-router-dom";
import { definePreview } from "@storybook/react-vite";
import addonA11y from "@storybook/addon-a11y";
import addonDocs from "@storybook/addon-docs";
import { ToastProvider } from "../src/ui/Toast";
import { LOCALES, activate } from "../src/copy/activate";
import { activeKey, subscribe } from "../src/copy/runtime";

/* What `src/main.tsx` gives every screen: the typeface and the token sheets.
 * Without them a story paints in the browser's default font with every
 * `var(--app-...)` unresolved, which looks like a broken component. */
import "@fontsource-variable/ibm-plex-sans";
import "@fontsource/ibm-plex-mono/400.css";
import "@fontsource/ibm-plex-mono/500.css";
import "@fontsource/ibm-plex-mono/600.css";
import "@fontsource/ibm-plex-mono/700.css";
import "../src/design/tokens.css";
import "../src/design/overlays.css";
import "../src/design/surfaces.css";
import "../src/design/dataviz.css";
import "../src/shell.css";

/* The theme is an attribute on the document element, where `tokens.css` scopes
 * its palettes; it is not a React context, so a story cannot reach it by
 * rendering. The toolbar switch writes the attribute instead, which is most of
 * why a story is worth opening: a value that reads right in one theme and
 * wrong in the other shows up side by side here. */
const THEMES = { dark: "Dark", light: "Light" } as const;

/* The language list is the app's own, so a locale added to the catalog appears
 * in the toolbar without anyone editing this file. The two pseudo-locales are
 * the reason the switch is here at all: `en-XA` is every message at its longest
 * (accented and padded), which is the cheapest way to see what a translation
 * does to a control's box, and `keys` replaces each message with the id it came
 * from, which answers "where does this word live?" without a search. */
const LANGUAGES = LOCALES.map((l) => ({ value: l.code, title: l.name }));

/** Messages are plain functions read at render, so switching the language
 *  changes nothing until something re-renders: this subscribes to the copy
 *  runtime and keys the tree on the active language so the story is redrawn
 *  once the table lands. */
function InLanguage({ code, children }: { code: string; children: ReactNode }) {
  const active = useSyncExternalStore(subscribe, activeKey, activeKey);
  useEffect(() => {
    void activate(code);
  }, [code]);
  return <Fragment key={active}>{children}</Fragment>;
}

/* The widths the app's own shell changes its mind at (`design/breakpoints.test.ts`),
 * named for the decision rather than for a device: this app targets desktop
 * screens, so "tablet" and "phone" would be answering a question nobody asks. */
const VIEWPORTS = {
  wide: { name: "Wide (1440)", styles: { width: "1440px", height: "900px" } },
  railGone: { name: "Rail query off (1359)", styles: { width: "1359px", height: "900px" } },
  gutter: { name: "Gutter step (1120)", styles: { width: "1120px", height: "900px" } },
  docked: { name: "Rail docks to the foot (859)", styles: { width: "859px", height: "900px" } },
  cardInset: { name: "Card inset (640)", styles: { width: "640px", height: "900px" } },
};

export default definePreview({
  /* Naming an addon in `main.ts` gives it its panel; this is the half that
     runs in the preview. Without it the Accessibility panel waits forever for
     a scan nothing started, and a Docs page throws for want of a renderer. */
  addons: [addonA11y(), addonDocs()],
  initialGlobals: { theme: "dark", language: "en" },
  globalTypes: {
    theme: {
      description: "The theme the person chose",
      toolbar: {
        title: "Theme",
        icon: "contrast",
        items: Object.entries(THEMES).map(([value, title]) => ({ value, title })),
        dynamicTitle: true,
      },
    },
    language: {
      description: "The language the copy catalog is read in",
      toolbar: { title: "Language", icon: "globe", items: LANGUAGES, dynamicTitle: true },
    },
  },
  decorators: [
    (Story, { globals }) => {
      document.documentElement.setAttribute("data-theme", globals.theme === "light" ? "light" : "dark");
      return <Story />;
    },
    /* The context a primitive may ask for. A router, because `RouterLink` and
       anything holding one renders nothing without it, and `MemoryRouter` keeps
       a story's navigation inside the story. A toast host, because the way back
       from an action is a toast and a component that raises one must be able to
       here. Both are cheap enough to give every story rather than ask each one
       to remember. */
    (Story, { globals }) => (
      <MemoryRouter>
        <ToastProvider>
          <InLanguage code={typeof globals.language === "string" ? globals.language : "en"}>
            <Story />
          </InLanguage>
        </ToastProvider>
      </MemoryRouter>
    ),
  ],
  parameters: {
    controls: { matchers: { color: /(background|color)$/i, date: /Date$/i } },
    viewport: { options: VIEWPORTS },
  },
});
