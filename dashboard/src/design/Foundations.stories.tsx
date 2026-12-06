import { useSyncExternalStore } from "react";
import type { Meta, StoryObj } from "@storybook/react-vite";
import tokensSheet from "./tokens.css?raw";

/* The design system as the browser actually resolves it.
 *
 * Every name here is read out of `tokens.css` at render and every value out of
 * the live document, so this page cannot drift from the sheet: a token added to
 * `:root` appears without anyone editing this file, and one that is renamed
 * disappears. That is the whole point of it. A hand-written swatch sheet is a
 * second definition of the palette, and the second definition is always the one
 * that is wrong.
 *
 * Switch the theme in the toolbar to see both palettes; the values below are
 * the ones in force.
 */

/** Every custom property the sheet declares on `:root`, in source order. */
function tokenNames(): string[] {
  const root = tokensSheet.slice(tokensSheet.indexOf(":root"), tokensSheet.indexOf("}", tokensSheet.indexOf(":root")));
  return [...new Set([...root.matchAll(/^\s+(--app-[\w-]+)\s*:/gm)].map((m) => m[1]))];
}

const NAMES = tokenNames();

/** The value the document resolves the token to right now. */
const valueOf = (name: string) => getComputedStyle(document.documentElement).getPropertyValue(name).trim();

/* The theme attribute changes outside React (the toolbar decorator writes it),
 * so the page would keep painting the old palette's values beside the new
 * swatches. An observer on the attribute is what makes the table honest. */
function useResolvedTheme(): string {
  return useSyncExternalStore(
    (listener) => {
      const observer = new MutationObserver(listener);
      observer.observe(document.documentElement, { attributes: true, attributeFilter: ["data-theme"] });
      return () => observer.disconnect();
    },
    () => document.documentElement.getAttribute("data-theme") ?? "dark",
    () => "dark",
  );
}

const isColour = (value: string) => value !== "" && CSS.supports("color", value);
const isLength = (value: string) => /^-?[\d.]+(px|rem|em)$/.test(value);

const grid = (min: string) => ({
  display: "grid",
  gridTemplateColumns: `repeat(auto-fill, minmax(${min}, 1fr))`,
  gap: "var(--app-space-3)",
});
const caption = { font: "var(--app-type-mono)", fontSize: "var(--app-type-micro)", color: "var(--app-text-faint)" } as const;
const name = { fontFamily: "var(--app-font-mono)", fontSize: "var(--app-type-micro)", color: "var(--app-text-muted)" } as const;

function Section({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <section style={{ marginBottom: "var(--app-space-6)" }}>
      <h2 style={{ font: "inherit", fontSize: "var(--app-type-body)", color: "var(--app-text)", marginBottom: "var(--app-space-3)" }}>
        {title}
      </h2>
      {children}
    </section>
  );
}

function Swatch({ token }: { token: string }) {
  return (
    <div>
      <div
        style={{
          background: `var(${token})`,
          border: "1px solid var(--app-border)",
          borderRadius: "var(--app-radius-sm)",
          height: "var(--app-space-6)",
        }}
      />
      <div style={{ ...name, marginTop: "var(--app-space-1)" }}>{token.replace("--app-", "")}</div>
      <div style={caption}>{valueOf(token)}</div>
    </div>
  );
}

function Rows({ tokens, render }: { tokens: string[]; render: (token: string) => React.ReactNode }) {
  return (
    <div style={{ display: "grid", gap: "var(--app-space-2)" }}>
      {tokens.map((token) => (
        <div key={token} style={{ display: "grid", gridTemplateColumns: "220px 90px 1fr", gap: "var(--app-space-3)", alignItems: "center" }}>
          <span style={name}>{token.replace("--app-", "")}</span>
          <span style={caption}>{valueOf(token)}</span>
          {render(token)}
        </div>
      ))}
    </div>
  );
}

function Foundations() {
  const theme = useResolvedTheme();
  // The theme decides every value below; reading it here is what re-renders them.
  void theme;

  const colours = NAMES.filter((n) => isColour(valueOf(n)));
  /* A type token's own recipe parts are not steps on the scale: `-track` is an
     em measure, so it passes `isLength` and would be drawn as a 0.14em sample. */
  const type = NAMES.filter((n) => n.startsWith("--app-type-") && !/-(track|weight)$/.test(n) && isLength(valueOf(n)));
  const weights = NAMES.filter((n) => /weight/.test(n));
  const space = NAMES.filter((n) => n.startsWith("--app-space-"));
  const radius = NAMES.filter((n) => n.startsWith("--app-radius"));
  /* Control heights and the horizontal insets that go with them are different
     measures: drawing a `-pad` as a height would state a size the token does
     not carry. */
  const control = NAMES.filter((n) => /^--app-control-[a-z]+$/.test(n));
  const controlPads = NAMES.filter((n) => /^--app-control-[a-z]+-pad$/.test(n));
  const motion = NAMES.filter((n) => /duration|ease/.test(n));
  const classified = new Set([...colours, ...type, ...weights, ...space, ...radius, ...control, ...controlPads, ...motion]);
  const rest = NAMES.filter((n) => !classified.has(n));

  return (
    <div style={{ color: "var(--app-text)", maxWidth: "1100px" }}>
      <Section title={`Colour — ${colours.length} tokens, ${theme}`}>
        <div style={grid("150px")}>
          {colours.map((token) => <Swatch key={token} token={token} />)}
        </div>
      </Section>

      <Section title="Type scale">
        <Rows
          tokens={type}
          render={(token) => <span style={{ fontSize: `var(${token})` }}>The quick brown fox jumps</span>}
        />
      </Section>

      <Section title="Weights">
        <Rows
          tokens={weights}
          render={(token) => <span style={{ fontWeight: `var(${token})` as React.CSSProperties["fontWeight"] }}>The quick brown fox jumps</span>}
        />
      </Section>

      <Section title="Spacing">
        <Rows
          tokens={space}
          render={(token) => <span style={{ display: "block", width: `var(${token})`, height: "var(--app-space-3)", background: "var(--app-action)" }} />}
        />
      </Section>

      <Section title="Radius and control heights">
        <Rows
          tokens={[...radius, ...control]}
          render={(token) => (
            <span
              style={{
                display: "block",
                width: "var(--app-space-6)",
                height: /control/.test(token) ? `var(${token})` : "var(--app-space-6)",
                borderRadius: /radius/.test(token) ? `var(${token})` : undefined,
                background: "var(--app-surface-raised)",
                border: "1px solid var(--app-border-strong)",
              }}
            />
          )}
        />
      </Section>
      <Section title="Control insets">
        <Rows
          tokens={controlPads}
          render={(token) => (
            <span
              style={{
                display: "inline-block",
                paddingInline: `var(${token})`,
                background: "var(--app-surface-raised)",
                border: "1px solid var(--app-border-strong)",
              }}
            >
              <span style={{ display: "block", width: "1px", height: "var(--app-control-sm)", background: "var(--app-brand)" }} />
            </span>
          )}
        />
      </Section>

      <Section title="Motion">
        <Rows tokens={motion} render={() => null} />
      </Section>

      <Section title="Everything else">
        <Rows tokens={rest} render={() => null} />
      </Section>
    </div>
  );
}

const meta = {
  title: "Foundations/Tokens",
  component: Foundations,
  parameters: { layout: "padded", a11y: { test: "todo" } },
} satisfies Meta<typeof Foundations>;

export default meta;

type Story = StoryObj<typeof meta>;

/** Every `:root` token of `design/tokens.css`, resolved by the live document. */
export const Tokens: Story = {};
