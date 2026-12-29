import { existsSync, readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { describe, expect, it } from "vitest";

const ROOT = join(dirname(fileURLToPath(import.meta.url)), "..", "..");
const PUBLIC = join(ROOT, "public");

/** Width and height from a PNG's IHDR chunk. */
function pngSize(path: string): [number, number] {
  const bytes = readFileSync(path);
  expect(bytes.subarray(1, 4).toString("latin1")).toBe("PNG");
  return [bytes.readUInt32BE(16), bytes.readUInt32BE(20)];
}

const html = readFileSync(join(ROOT, "index.html"), "utf8");
const links = [...html.matchAll(/<link\s+rel="(icon|apple-touch-icon|manifest)"([^>]*)>/g)].map(([, rel, rest]) => ({
  rel,
  href: /href="\/([^"]+)"/.exec(rest)?.[1] ?? "",
  sizes: /sizes="([^"]+)"/.exec(rest)?.[1],
  conditional: /\bmedia=/.test(rest),
}));

describe("app icons", () => {
  it("links favicons, a touch icon and a manifest, each a file the build ships", () => {
    expect(links.map((link) => link.rel).sort()).toEqual(["apple-touch-icon", ...Array(3).fill("icon"), "manifest"]);
    for (const link of links) expect(existsSync(join(PUBLIC, link.href)), link.href).toBe(true);
  });

  it("serves every favicon at the size its link declares, and a 180 px touch icon", () => {
    for (const link of links.filter((l) => l.rel === "icon")) {
      expect(pngSize(join(PUBLIC, link.href)).join("x"), link.href).toBe(link.sizes);
    }
    const touch = links.find((l) => l.rel === "apple-touch-icon")!;
    expect(pngSize(join(PUBLIC, touch.href))).toEqual([180, 180]);
  });

  it("offers one icon of each size for every tab strip, whatever the browser's light or dark setting", () => {
    const icons = links.filter((l) => l.rel === "icon");
    expect(icons.map((l) => l.sizes)).toEqual(["16x16", "32x32", "48x48"]);
    // A strip can go against the setting: a dark theme on a light system, or a private window.
    expect(icons.filter((l) => l.conditional)).toEqual([]);
  });

  it("shows the rail's mark at one CSS pixel a square, with its shadow in the same frame", () => {
    const sheet = readFileSync(join(ROOT, "src/ui/BrandMark.css"), "utf8");
    const drawn = [/\bwidth: (\d+)px/, /\bheight: (\d+)px/].map((side) => Number(side.exec(sheet)?.[1]));
    const pictures = new Set([...sheet.matchAll(/url\("\/([^"]+)"\)/g)].map(([, name]) => name));
    expect([...pictures].sort()).toEqual(["light-small-shadow.png", "light-small.png"]);
    const [width, height] = drawn;
    expect(pngSize(join(PUBLIC, "light-small-shadow.png"))).toEqual([width, height]);
    // The mark is the first of the frames that lie side by side.
    const [wide, tall] = pngSize(join(PUBLIC, "light-small.png"));
    expect([wide % width, tall]).toEqual([0, height]);
    // Where he moves he is cut the same way.
    const moving = readFileSync(join(ROOT, "src/ui/smallLight.css"), "utf8");
    expect(moving).toContain(`width: ${width}px;\n  height: ${height}px;`);
    expect(moving.match(/calc\(-(\d+)px \* var\(--light-frame, 0\)\)/g)).toEqual(Array(2).fill(`calc(-${width}px * var(--light-frame, 0))`));
  });

  it("gives the manifest a name and an installable icon of every declared size, one of them maskable", () => {
    const manifest = JSON.parse(readFileSync(join(PUBLIC, "manifest.webmanifest"), "utf8"));
    expect(manifest.name).toBeTruthy();
    expect(manifest.start_url).toBe("/");
    for (const icon of manifest.icons as { src: string; sizes: string }[]) {
      expect(pngSize(join(PUBLIC, icon.src.replace(/^\//, ""))).join("x"), icon.src).toBe(icon.sizes);
    }
    const sizes = manifest.icons.map((icon: { sizes: string }) => icon.sizes);
    expect(sizes).toContain("192x192");
    expect(sizes).toContain("512x512");
    expect(manifest.icons.some((icon: { purpose?: string }) => icon.purpose === "maskable")).toBe(true);
  });
});
