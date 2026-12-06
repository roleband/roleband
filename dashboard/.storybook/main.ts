import { defineMain } from "@storybook/react-vite/node";

/* The component workbench: one primitive or pattern on screen at a time, in the
 * states a real screen is too busy to show side by side — every variant, a long
 * label, focus, both themes.
 *
 * It builds through the app's own `vite.config.ts`, so an alias, a plugin or the
 * generated copy catalog the app gains is the workbench's too.
 *
 * A story is an entry in that workbench, never a second definition of a look:
 * the look belongs to the component and its sheet, which the ratchets under
 * `src/design/` own. A story that paints its own colours or spacing is outside
 * what those tests can see.
 */

/* Two plugins from `vite.config.ts` are about the APP's build and dev server,
 * and the workbench is neither. `roleband-startup-report` measures the shell's
 * startup graph and fails on anything but one entry chunk, which a Storybook
 * preview never has; `roleband-loopback-api` guards the dev server's `/api`
 * proxy, and no story reaches the API. The copy catalog plugin stays: a story
 * renders the same messages a screen does. */
const APP_ONLY_PLUGINS = ["roleband-startup-report", "roleband-loopback-api"];

export default defineMain({
  // Beside the component, like its test: `Button.stories.tsx` next to `Button.tsx`.
  stories: ["../src/**/*.stories.tsx"],
  addons: ["@storybook/addon-a11y", "@storybook/addon-docs"],
  framework: "@storybook/react-vite",
  /* Nothing about this app's development leaves the machine
     (SECURITY.md, docs/usage-data.md), the workbench included. */
  core: { disableTelemetry: true },
  viteFinal: (config) => ({
    ...config,
    plugins: (config.plugins ?? []).filter(
      (plugin) => !(plugin && "name" in plugin && APP_ONLY_PLUGINS.includes(plugin.name)),
    ),
  }),
});
