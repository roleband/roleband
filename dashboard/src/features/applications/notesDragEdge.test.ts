import { describe, expect, it } from "vitest";
import { edgeFor } from "./notesDragEdge";

const page = { left: 100, right: 500, top: 200, bottom: 400 };

describe("where a selection dragged out of the notes page goes", () => {
  it("has no say over a point on the page: the editor's own answer stands", () => {
    expect(edgeFor(page, { left: 100, top: 200 })).toBeNull();
    expect(edgeFor(page, { left: 300, top: 300 })).toBeNull();
    expect(edgeFor(page, { left: 499.5, top: 399.5 })).toBeNull();
  });

  it("goes to the text's start from anywhere above the page, beside it or not", () => {
    expect(edgeFor(page, { left: 300, top: 199 })).toBe("start");
    expect(edgeFor(page, { left: 20, top: 20 })).toBe("start");
    expect(edgeFor(page, { left: 900, top: 150 })).toBe("start");
  });

  it("goes to the text's end from anywhere below the page, beside it or not", () => {
    expect(edgeFor(page, { left: 300, top: 400 })).toBe("end");
    expect(edgeFor(page, { left: 20, top: 700 })).toBe("end");
    expect(edgeFor(page, { left: 900, top: 401 })).toBe("end");
  });

  it("goes to the near end of the line level with the pointer from beside the page", () => {
    expect(edgeFor(page, { left: 20, top: 260 })).toEqual({ left: 101, top: 260 });
    expect(edgeFor(page, { left: 99.5, top: 260 })).toEqual({ left: 101, top: 260 });
    expect(edgeFor(page, { left: 900, top: 330 })).toEqual({ left: 499, top: 330 });
    expect(edgeFor(page, { left: 500, top: 330 })).toEqual({ left: 499, top: 330 });
  });
});
