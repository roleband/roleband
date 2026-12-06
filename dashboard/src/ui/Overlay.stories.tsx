import { useState } from "react";
import type { Meta, StoryObj } from "@storybook/react-vite";
import { Overlay } from "./Overlay";
import { Button } from "./Button";

/* The floating-surface contract every other overlay is built on: focus trap,
 * Escape layer, scroll lock, scrim. A screen reaches for Dialog, Sheet,
 * Popover or Menu instead; this entry is here to show what they all inherit,
 * and to make the two layers visible side by side.
 */

const meta = {
  title: "Primitives/Overlay",
  component: Overlay,
  tags: ["autodocs"],
  args: { isOpen: true, onClose: () => {}, label: "An overlay", children: null },
} satisfies Meta<typeof Overlay>;

export default meta;

type Story = StoryObj<typeof meta>;

const panel = (
  <div style={{ display: "grid", gap: "var(--app-space-3)", padding: "var(--app-space-4)", color: "var(--app-text)", background: "var(--app-surface-raised)", borderRadius: "var(--app-radius-md)" }}>
    <p>Tab stays inside. Escape closes the top layer first.</p>
    <Button>A focusable thing</Button>
    <Button>Another one</Button>
  </div>
);

function Live({ modal, scrim, layer }: { modal?: boolean; scrim?: boolean; layer?: "dialog" | "cover" }) {
  const [open, setOpen] = useState(false);
  return (
    <>
      <Button variant="primary" onClick={() => setOpen(true)}>Open</Button>
      <Overlay isOpen={open} onClose={() => setOpen(false)} label="An overlay" modal={modal} scrim={scrim} layer={layer}>
        {panel}
      </Overlay>
    </>
  );
}

/** Modal with a scrim: the page behind is inert and does not scroll. */
export const Modal: Story = { render: () => <Live modal scrim /> };

/** Not modal and no scrim: the page behind stays live. */
export const NonModal: Story = { render: () => <Live modal={false} scrim={false} /> };

/** `cover` IS a screen laid over the one it came from, ranked below the
 *  toast host so a report about it is still readable. */
export const Cover: Story = { render: () => <Live modal scrim layer="cover" /> };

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

export const TwoLayers: Story = { render: () => <Stacked /> };
