import type { Meta, StoryObj } from "@storybook/react-vite";
import iconSource from "./Icon.tsx?raw";
import { Icon, type IconName } from "./Icon";

/* The icon set, read out of the module's own map rather than listed again
 * here: a catalogue that has to be edited beside the code it describes is a
 * catalogue that goes stale, and this one answers the question it exists for
 * ("is there an icon for this already?") only while it is complete.
 *
 * The map's own block, not the whole file: every other object of two-space
 * `name: Value` pairs in `Icon.tsx` would otherwise read as an icon and render
 * as nothing. `src/test/stories.test.tsx` renders this story, so a parse that
 * picks up a name the map does not have fails there. */
const ICONS_BLOCK = (() => {
  const start = iconSource.indexOf("const ICONS = {");
  if (start < 0) return "";
  // The map's closing brace: the first one at the start of a line, whatever
  // follows it (`satisfies Record<…>` today).
  const end = iconSource.slice(start).search(/\n\}/);
  return end < 0 ? "" : iconSource.slice(start, start + end);
})();

/* The key, bare or quoted, whatever its value is: a `"arrow-up": ArrowUp` or a
   name whose value is a call would be dropped by a pattern that also described
   the value, and a dropped icon is invisible here. The floor is the tripwire for
   the parse itself: an empty or truncated match leaves a story that renders
   nothing and claims the catalogue is complete, which no assertion elsewhere
   can see, and this throw fails the render gate instead. */
const NAMES = [...ICONS_BLOCK.matchAll(/^\s{2}(?:(\w+)|"([^"]+)"):/gm)].map((m) => (m[1] ?? m[2]) as IconName).sort();

if (NAMES.length < 50) throw new Error(`the icon catalogue parsed ${NAMES.length} names out of Icon.tsx; the map holds far more`);

const meta = {
  title: "Primitives/Icon",
  component: Icon,
  tags: ["autodocs"],
  args: { name: "search", size: 16 },
} satisfies Meta<typeof Icon>;

export default meta;

type Story = StoryObj<typeof meta>;

export const One: Story = {};

/** Every icon the app has, with its name. */
export const Catalogue: Story = {
  render: (args) => (
    <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fill, minmax(140px, 1fr))", gap: "var(--app-space-3)", color: "var(--app-text)" }}>
      {NAMES.map((name) => (
        <span key={name} style={{ display: "flex", alignItems: "center", gap: "var(--app-space-2)" }}>
          <Icon {...args} name={name} />
          <span style={{ fontFamily: "var(--app-font-mono)", fontSize: "var(--app-type-micro)", color: "var(--app-text-muted)" }}>{name}</span>
        </span>
      ))}
    </div>
  ),
};

/** The sizes icons are asked for, against a line of text at each one: an icon
 *  that sits a pixel low beside its label shows up here, not on a screen. */
export const Sizes: Story = {
  render: (args) => (
    <div style={{ display: "grid", gap: "var(--app-space-2)", color: "var(--app-text)" }}>
      {[12, 14, 16, 20, 24].map((size) => (
        <span key={size} style={{ display: "flex", alignItems: "center", gap: "var(--app-space-2)" }}>
          <Icon {...args} size={size} />
          <span>Icon at {size}px beside its label</span>
        </span>
      ))}
    </div>
  ),
};
