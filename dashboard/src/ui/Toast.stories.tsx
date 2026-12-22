import type { Meta, StoryObj } from "@storybook/react-vite";
import { ToastProvider, useToast } from "./Toast";
import { Button } from "./Button";

/* The report that something happened, and the way back from it. The host is
 * already around every story (`.storybook/preview.tsx`), so these press
 * buttons rather than render a toast directly: a toast nobody raised is not
 * the thing worth looking at.
 */

const meta = {
  title: "Primitives/Toast",
  component: ToastProvider,
  tags: ["autodocs"],
  args: { children: null },
} satisfies Meta<typeof ToastProvider>;

export default meta;

type Story = StoryObj<typeof meta>;

function Raisers() {
  const { toast } = useToast();
  return (
    <div style={{ display: "flex", gap: "var(--app-space-2)", flexWrap: "wrap" }}>
      <Button variant="primary" onClick={() => toast({ text: "Saved to your Pipeline." })}>
        A report
      </Button>
      <Button onClick={() => toast({ text: "Dismissed Staff Engineer at Northwind.", action: { label: "Undo", onClick: () => {} } })}>
        With the way back
      </Button>
      <Button variant="danger" onClick={() => toast({ text: "Couldn't reach the board. Nothing was changed.", tone: "error" })}>
        An error, which stays
      </Button>
      <Button onClick={() => toast({ text: "Scanning Northwind…", duration: null, key: "scan" })}>
        Stays until replaced
      </Button>
      <Button onClick={() => toast({ text: "Northwind: 4 new roles.", key: "scan" })}>
        Replaces it
      </Button>
      <Button
        onClick={() =>
          toast({
            text: "Stopped following Northwind, Acme Robotics, Zebra Lane and eleven other companies you had followed since October.",
            action: { label: "Undo", onClick: () => {} },
          })
        }
      >
        Long, with an action
      </Button>
    </div>
  );
}

/** Three toasts arrive raised. Press the buttons for the rest: replacement by
 *  key, and what a long line does to the toast's box. A toast that goes on its
 *  own waits while the pointer or the focus is on it, and starts its count
 *  again once both have left. */
export const Raising: Story = {
  render: () => <Raisers />,
  play: async ({ canvas, userEvent }) => {
    for (const name of ["With the way back", "An error, which stays", "Stays until replaced"]) {
      await userEvent.click(canvas.getByRole("button", { name }));
    }
  },
};
