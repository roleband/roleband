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

/* `roleband-startup-report` measures the shell's startup graph and fails on
 * anything but one entry chunk, which a Storybook preview never has, so the
 * workbench is built without it.
 *
 * Every other plugin stays. `roleband-loopback-api` refuses a request for
 * `/api` whose peer is not this computer before the proxy can forward it;
 * Storybook answers no `/api` of its own, and keeping the guard is what makes
 * that true whatever it does with the `server.proxy` it inherits from here. The
 * copy catalog plugin stays because a story renders the messages a screen does.
 */
const APP_ONLY_PLUGINS = ["roleband-startup-report"];

export default defineMain({
  // Beside the component, like its test: `Button.stories.tsx` next to `Button.tsx`.
  stories: ["../src/**/*.stories.tsx"],
  addons: ["@storybook/addon-a11y", "@storybook/addon-docs"],
  framework: "@storybook/react-vite",
  /* `disableTelemetry` stops Storybook's own analytics and the dev script passes
     `--no-version-updates` for its update check. One request is left that no
     setting prevents: the manager asks the dev server for the Storybook news
     feed, and the server fetches `storybook.js.org/whats-new/v1` BEFORE it reads
     `disableWhatsNewNotifications`, so that switch only hides the notification
     the answer would raise. It carries nothing of this project. Nothing else
     about developing the app leaves the machine, and nothing the app ships
     does: SECURITY.md owns the installed app's egress, docs/usage-data.md the
     opt-in events. */
  core: { disableTelemetry: true, disableWhatsNewNotifications: true },
  viteFinal: (config) => ({
    ...config,
    plugins: (config.plugins ?? []).filter(
      (plugin) => !(plugin && "name" in plugin && APP_ONLY_PLUGINS.includes(plugin.name)),
    ),
  }),
});
