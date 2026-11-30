import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { msg } from "../../test/msg";
import { fakeViewChoiceServer } from "../../test/viewChoicesServer";
import { PreferencesSection } from "./PreferencesSection";

describe("Settings › Preferences", () => {
  it("holds language and region, and none of the side bar's switches", () => {
    fakeViewChoiceServer({});
    render(<PreferencesSection />);
    expect(screen.getByRole("heading", { level: 2, name: msg("settings-language-title") })).toBeInTheDocument();
    // The side bar's switches are the Features page's.
    for (const place of [msg("shell-nav-insights"), msg("shell-nav-companies"), msg("shell-nav-duplicates")]) {
      expect(screen.queryByRole("checkbox", { name: place })).toBeNull();
    }
  });
});
