import { describe, expect, it } from "vitest";
import type { PicksScopeFilters } from "../../api";
import { changeOf, draftOf, emptied, isEmptyChange, toggled, withFamily, withKind } from "./topPicksScopeModel";

/** The Board of a real setup run, copied: director+ and principal product
 *  and program managers in Silicon Valley, any work mode. */
const STORED: PicksScopeFilters = {
  roles: [{ track: "product_program", families: ["product_management", "program_management"] }],
  levels: ["principal", "director_plus", "unstated"],
  places: ["silicon_valley"],
  work_modes: null,
};
const PRODUCT = ["product_management", "program_management", "technical_program_management"];

describe("the change a draft makes", () => {
  it("is nothing while the draft holds what is stored", () => {
    expect(isEmptyChange(changeOf(STORED, draftOf(STORED)))).toBe(true);
  });

  it("adds what a scope wider than the Board holds, and removes nothing", () => {
    let draft = draftOf(STORED);
    draft = toggled(draft, "levels", "senior", true);
    draft = toggled(draft, "places", "new_york", true);
    draft = withKind(draft, "management", true);

    expect(changeOf(STORED, draft)).toEqual({
      add_roles: [{ track: "management" }],
      add_levels: ["senior"],
      add_places: ["new_york"],
    });
  });

  it("removes a kind whose families changed and adds it back, since removals apply first", () => {
    const draft = withFamily(draftOf(STORED), "product_program", PRODUCT, "technical_program_management", true);

    expect(changeOf(STORED, draft)).toEqual({
      remove_roles: [{ track: "product_program" }],
      add_roles: [{
        track: "product_program",
        families: ["product_management", "program_management", "technical_program_management"],
      }],
    });
  });

  it("narrows a whole kind to the families it keeps, never to the ones turned off", () => {
    const whole: PicksScopeFilters = { ...STORED, roles: [{ track: "product_program", families: null }] };

    const draft = withFamily(draftOf(whole), "product_program", PRODUCT, "program_management", false);

    expect(changeOf(whole, draft)).toEqual({
      remove_roles: [{ track: "product_program" }],
      add_roles: [{ track: "product_program", families: ["product_management", "technical_program_management"] }],
    });
  });

  it("narrows any work mode by the modes turned off, and putting them back is no change", () => {
    const narrowed = toggled(draftOf(STORED), "modes", "onsite", false);
    expect(changeOf(STORED, narrowed)).toEqual({ remove_work_modes: ["onsite"] });

    expect(isEmptyChange(changeOf(STORED, toggled(narrowed, "modes", "onsite", true)))).toBe(true);
  });

  it("leaves a kind out once its last family is off", () => {
    let draft = draftOf(STORED);
    draft = withFamily(draft, "product_program", PRODUCT, "product_management", false);
    draft = withFamily(draft, "product_program", PRODUCT, "program_management", false);

    expect(draft.roles.has("product_program")).toBe(false);
    expect(changeOf(STORED, draft)).toEqual({ remove_roles: [{ track: "product_program" }] });
  });
});

describe("the filters a draft leaves empty", () => {
  it("names none while each filter holds a value", () => {
    expect(emptied(draftOf(STORED))).toEqual([]);
  });

  it("names every filter left with nothing chosen", () => {
    let draft = draftOf(STORED);
    draft = withKind(draft, "product_program", false);
    draft = toggled(draft, "places", "silicon_valley", false);
    for (const mode of ["onsite", "remote", "hybrid", "unknown"]) draft = toggled(draft, "modes", mode, false);

    expect(emptied(draft)).toEqual(["roles", "places", "work_modes"]);
  });

  it("counts an unknown level alone as no level", () => {
    let draft = draftOf(STORED);
    draft = toggled(draft, "levels", "principal", false);
    draft = toggled(draft, "levels", "director_plus", false);

    expect(draft.levels).toEqual(new Set(["unstated"]));
    expect(emptied(draft)).toEqual(["levels"]);
  });
});
