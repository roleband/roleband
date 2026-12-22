import { useState, type ReactNode } from "react";
import type { Meta, StoryObj } from "@storybook/react-vite";
import { screen } from "storybook/test";
import { BEHIND_COVER, Overlay } from "./Overlay";
import { Button } from "./Button";

/* The floating-surface contract every other overlay is built on: focus trap,
 * Escape layer, scroll lock, scrim. A screen reaches for Dialog, Sheet,
 * Popover or Menu instead; this entry is here to show what they all inherit,
 * and to make the two layers visible side by side.
 *
 * Every story arrives open: its overlay is opened once the story has mounted.
 */

const meta = {
  title: "Primitives/Overlay",
  component: Overlay,
  tags: ["autodocs"],
  args: { isOpen: true, onClose: () => {}, label: "An overlay", children: null, modal: true, scrim: true, layer: "dialog" },
  play: ({ canvas, userEvent }) => userEvent.click(canvas.getByRole("button")),
} satisfies Meta<typeof Overlay>;

export default meta;

type Story = StoryObj<typeof meta>;

function Panel({ children }: { children: ReactNode }) {
  return (
    <div style={{ display: "grid", gap: "var(--app-space-3)", padding: "var(--app-space-4)", color: "var(--app-text)", background: "var(--app-surface-raised)", borderRadius: "var(--app-radius-md)" }}>
      <p>{children}</p>
      <Button>A focusable thing</Button>
      <Button>Another one</Button>
    </div>
  );
}

/* The opener stands in for the page: a modal cover inerts every element marked
   `BEHIND_COVER`, so without the mark the story would show a cover over a
   background that is still reachable by Tab and still in the accessibility
   tree. The mark costs the other layers nothing, which only `cover` reads. */
function Live({ modal, scrim, layer, label = "An overlay", closeOnEscape, closeOnScrim }: { modal?: boolean; scrim?: boolean; layer?: "dialog" | "cover"; label?: string; closeOnEscape?: boolean; closeOnScrim?: boolean }) {
  const [open, setOpen] = useState(false);
  return (
    <>
      <div {...{ [BEHIND_COVER]: "" }}>
        <Button variant="primary" onClick={() => setOpen(true)}>Open</Button>
      </div>
      <Overlay isOpen={open} onClose={() => setOpen(false)} label={label} modal={modal} scrim={scrim} layer={layer} closeOnEscape={closeOnEscape} closeOnScrim={closeOnScrim}>
        <Panel>
          {modal === false
            ? "Tab can leave the panel: the page behind stays live. Escape closes it."
            : "Tab stays inside. Escape closes the top layer first."}
        </Panel>
      </Overlay>
    </>
  );
}

/* Every story below opens its own overlay, so the args on the Docs page would
   have nothing to act on; `Playground` is the one that reads them. */

/** Every prop on a control, for trying a combination. */
export const Playground: Story = {
  render: (args) => <Live modal={args.modal} scrim={args.scrim} layer={args.layer} label={args.label} closeOnEscape={args.closeOnEscape} closeOnScrim={args.closeOnScrim} />,
};

/** Modal with a scrim: the page behind is inert and does not scroll. */
export const Modal: Story = { render: () => <Live modal scrim /> };

/** Not modal and no scrim: the page behind stays live. */
export const NonModal: Story = { render: () => <Live modal={false} scrim={false} /> };

/** `cover` IS a screen laid over the one it came from, ranked below the toast
 *  host so a report about it is still readable. It fills the window
 *  (`ui-overlay-full`) with nothing dimmed behind it, and no press outside
 *  closes it: there is no outside. `patterns/Cover` passes the same. */
function CoverScreen() {
  const [open, setOpen] = useState(false);
  return (
    <>
      <div {...{ [BEHIND_COVER]: "" }}>
        <Button variant="primary" onClick={() => setOpen(true)}>Open</Button>
      </div>
      <Overlay isOpen={open} onClose={() => setOpen(false)} label="A cover" layer="cover" scrim={false} closeOnScrim={false} className="ui-overlay-full">
        <div style={{ boxSizing: "border-box", height: "100%", padding: "var(--app-space-4)", color: "var(--app-text)", background: "var(--app-canvas)" }}>
          <Button onClick={() => setOpen(false)}>Back</Button>
          <p>A screen of its own. Back or Escape returns to the one beneath.</p>
        </div>
      </Overlay>
    </>
  );
}

export const Cover: Story = { render: () => <CoverScreen /> };

/** Two of them, which is what the Escape layer exists for: Escape closes the
 *  top one and leaves the one beneath. */
function Stacked() {
  const [first, setFirst] = useState(false);
  const [second, setSecond] = useState(false);
  return (
    <>
      <Button variant="primary" onClick={() => setFirst(true)}>Open the first</Button>
      <Overlay isOpen={first} onClose={() => setFirst(false)} label="The first" modal scrim>
        <div style={{ display: "grid", gap: "var(--app-space-3)", padding: "var(--app-space-4)", color: "var(--app-text)", background: "var(--app-surface-raised)", borderRadius: "var(--app-radius-md)" }}>
          <p>The first layer.</p>
          <Button onClick={() => setSecond(true)}>Open the second</Button>
        </div>
      </Overlay>
      <Overlay isOpen={second} onClose={() => setSecond(false)} label="The second" modal scrim>
        <div style={{ padding: "var(--app-space-4)", color: "var(--app-text)", background: "var(--app-surface-raised)", borderRadius: "var(--app-radius-md)" }}>
          <p>The second. Escape closes this one only.</p>
        </div>
      </Overlay>
    </>
  );
}

export const TwoLayers: Story = {
  render: () => <Stacked />,
  play: async ({ canvas, userEvent }) => {
    await userEvent.click(canvas.getByRole("button", { name: "Open the first" }));
    // An overlay is drawn at the end of the page, outside the story's own box.
    await userEvent.click(screen.getByRole("button", { name: "Open the second" }));
  },
};
