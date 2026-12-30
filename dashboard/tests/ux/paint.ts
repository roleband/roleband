import { expect } from "./fixtures";
import { inflateSync } from "node:zlib";
import type { Locator, Page } from "@playwright/test";

/* What the browser PAINTS at a control, as its own hit-testing reports it.
 *
 * `toBeVisible()` is a box and `visibility`, never occlusion. A toast buried
 * under an opaque cover passes it: it has a box, nothing hides it, and nothing
 * on screen can reach it. Where the claim
 * is "the reader can see this and act on it", assert what is on top at the
 * control's centre, and act there with a real pointer. */
async function paintedAtCentre(locator: Locator): Promise<boolean> {
  return locator.evaluate((el) => {
    const r = el.getBoundingClientRect();
    const hit = document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2);
    return hit !== null && (hit === el || el.contains(hit));
  });
}

export async function expectOnTop(locator: Locator, what: string) {
  await expect
    .poll(() => paintedAtCentre(locator), { message: `${what} is not what is painted at its own centre` })
    .toBe(true);
}

/* A pointer at the control's centre with no actionability checks and no
   `force`: the event lands on whatever is painted there, so a control that is
   covered is simply not clicked and the assertion after it fails. The box is
   polled, not read once: a control drawn again between the last assertion and
   this read has no box for that moment. */
export async function pointAndClick(page: Page, locator: Locator) {
  const seen: { box: Awaited<ReturnType<Locator["boundingBox"]>> } = { box: null };
  await expect
    .poll(async () => (seen.box = await locator.boundingBox()) !== null, { message: "the control has no box to point at" })
    .toBe(true);
  const { x, y, width, height } = seen.box!;
  await page.mouse.click(x + width / 2, y + height / 2);
}

/* Everything painted over a cover that is not the cover or the layer that
   ranks above it. A cover is modal and opaque — the screen — so a 9x9 sweep of
   the viewport must land on nothing else. Under the layer scale a cover ranks
   BELOW a dialog or popover (ui/Overlay.css), so one left open on the list
   underneath floats over the cover instead of being buried by it; this is
   the sweep that sees that. `data-above-cover` is ui/Overlay's ABOVE_COVER,
   spelled out because a spec cannot import a module that imports CSS. */
export async function strangersOver(cover: Locator): Promise<string[]> {
  return cover.evaluate((dialog) => {
    const found: string[] = [];
    for (let i = 1; i < 10; i += 1) {
      for (let j = 1; j < 10; j += 1) {
        const x = (innerWidth * i) / 10;
        const y = (innerHeight * j) / 10;
        const hit = document.elementFromPoint(x, y);
        if (!hit || dialog.contains(hit) || hit.closest("[data-above-cover]")) continue;
        found.push(`${Math.round(x)},${Math.round(y)} ${hit.tagName.toLowerCase()}.${[...hit.classList].join(".")}`);
      }
    }
    return found;
  });
}

/** The RGB of a screenshot's pixels, decoded from the PNG Playwright takes
 *  (8-bit, RGB or RGBA, not interlaced). */
function decodePng(png: Buffer): { at: (x: number, y: number) => number[] } {
  let pos = 8;
  let width = 0;
  let channels = 3;
  const data: Buffer[] = [];
  while (pos < png.length) {
    const length = png.readUInt32BE(pos);
    const kind = png.toString("ascii", pos + 4, pos + 8);
    const chunk = png.subarray(pos + 8, pos + 8 + length);
    if (kind === "IHDR") {
      width = chunk.readUInt32BE(0);
      channels = chunk[9] === 6 ? 4 : 3;
    }
    if (kind === "IDAT") data.push(chunk);
    pos += 12 + length;
  }
  const raw = inflateSync(Buffer.concat(data));
  const stride = width * channels;
  const rows = raw.length / (stride + 1);
  const out = Buffer.alloc(rows * stride);
  for (let y = 0; y < rows; y++) {
    const filter = raw[y * (stride + 1)];
    for (let x = 0; x < stride; x++) {
      const value = raw[y * (stride + 1) + 1 + x];
      const a = x >= channels ? out[y * stride + x - channels] : 0;
      const b = y > 0 ? out[(y - 1) * stride + x] : 0;
      const c = x >= channels && y > 0 ? out[(y - 1) * stride + x - channels] : 0;
      let predicted = 0;
      if (filter === 1) predicted = a;
      else if (filter === 2) predicted = b;
      else if (filter === 3) predicted = (a + b) >> 1;
      else if (filter === 4) {
        const p = a + b - c;
        const [pa, pb, pc] = [Math.abs(p - a), Math.abs(p - b), Math.abs(p - c)];
        predicted = pa <= pb && pa <= pc ? a : pb <= pc ? b : c;
      }
      out[y * stride + x] = (value + predicted) & 255;
    }
  }
  return { at: (x, y) => [...out.subarray(y * stride + x * channels, y * stride + x * channels + 3)] };
}

/** How far an element's own ground changes with what stands behind it: the
 *  largest channel difference between its paint over a white page and over a
 *  black one, read just inside its corners, clear of its words. Zero for an
 *  opaque ground. */
export async function showsThrough(page: Page, element: Locator): Promise<number> {
  // An element still on its way in is see-through because it fades, and a box
  // read then is not where the screenshot draws it: the points land beside it.
  await expect
    .poll(() => element.evaluate((el) => el.getAnimations().every((one) => one.playState === "finished")), {
      message: "the element is still on its way in",
    })
    .toBe(true);
  const box = (await element.boundingBox())!;
  const points = [
    [box.x + 6, box.y + box.height / 2],
    [box.x + box.width / 2, box.y + 3],
    [box.x + box.width / 2, box.y + box.height - 4],
  ].map(([x, y]) => [Math.round(x), Math.round(y)] as const);
  const over = async (ground: string) => {
    await page.evaluate((colour) => {
      const sheet = document.querySelector<HTMLElement>("[data-test-ground]") ?? document.body.appendChild(document.createElement("div"));
      sheet.dataset.testGround = "";
      // Over every screen and under the toast layer (ui/Overlay.css).
      sheet.style.cssText = `position: fixed; inset: 0; z-index: 105; background: ${colour};`;
    }, ground);
    const shot = decodePng(await page.screenshot({ scale: "css", animations: "disabled" }));
    // Clear of the element's shadow the sheet itself is read, so the measure is known to stand behind it.
    return { beside: shot.at(points[1][0], Math.round(box.y - 100)), inside: points.map(([x, y]) => shot.at(x, y)) };
  };
  const [white, black] = [await over("#fff"), await over("#000")];
  await page.evaluate(() => document.querySelector("[data-test-ground]")?.remove());
  expect([white.beside, black.beside], "the test's ground is what stands behind the element").toEqual([[255, 255, 255], [0, 0, 0]]);
  return Math.max(...white.inside.flatMap((pixel, at) => pixel.map((value, channel) => Math.abs(value - black.inside[at][channel]))));
}

/** How far an element that imitates the page's ground strays from it: the
 *  largest channel difference between its paint and the page's just above it,
 *  read at points along its empty right end. An element that paints the
 *  page's wash against its own box instead of the window shows as a band, a
 *  difference of tens; one that lands on the page's pixels differs by none. */
export async function groundStray(page: Page, element: Locator): Promise<number> {
  const box = (await element.boundingBox())!;
  const shot = decodePng(await page.screenshot({ scale: "css" }));
  let stray = 0;
  for (const fromEnd of [24, 120, 280]) {
    const x = Math.round(box.x + box.width - fromEnd);
    const inside = shot.at(x, Math.round(box.y + box.height / 2 + 4));
    const above = shot.at(x, Math.round(box.y - 3));
    stray = Math.max(stray, ...inside.map((value, channel) => Math.abs(value - above[channel])));
  }
  return stray;
}
