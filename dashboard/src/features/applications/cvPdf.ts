import { GlobalWorkerOptions, getDocument, type PDFDocumentProxy, type PDFPageProxy } from "pdfjs-dist/legacy/build/pdf.mjs";
import workerUrl from "pdfjs-dist/legacy/build/pdf.worker.min.mjs?url";
import { quoted, type Quote, type Run } from "./cvMarks";

/* A CV's own pages, drawn here rather than by the browser's viewer, which
 * cannot be marked. A chunk of its own: only a CV on screen loads it. */

GlobalWorkerOptions.workerSrc = workerUrl;

/** The character maps a Chinese, Japanese or Korean font may name in place of
 *  holding its own: without them its words draw as nothing. Each is a file among
 *  the built ones, fetched when a CV needs it. The page's policy lets it fetch
 *  no `data:` address, so none is inlined. Their licence is built beside them,
 *  since it asks to go with every copy. */
const maps = import.meta.glob<string>("../../../node_modules/pdfjs-dist/cmaps/{*.bcmap,LICENSE}", { query: "?url&no-inline", import: "default", eager: true });
const mapUrl = new Map(Object.entries(maps).map(([path, url]) => [path.slice(path.lastIndexOf("/") + 1), url]));

/** Gives PDF.js the maps by name, where it would look for them in one folder. */
class CharacterMaps {
  async fetch({ kind, filename }: { kind: string; filename: string }): Promise<Uint8Array> {
    const url = kind === "cMapUrl" && mapUrl.get(filename);
    if (!url) throw new Error(`PDF.js asked for ${filename}, which is not shipped`);
    const answer = await fetch(url);
    if (!answer.ok) throw new Error(`${filename}: ${answer.status}`);
    return new Uint8Array(await answer.arrayBuffer());
  }
}

/** Where a marked run of words stands on its page, in fractions of the page. */
export interface MarkBox {
  left: number;
  top: number;
  width: number;
  height: number;
}

export interface CvPdf {
  pages: number;
  /** Draws a page (from 1) into the canvas, `width` CSS pixels wide. */
  draw: (page: number, canvas: HTMLCanvasElement, width: number, signal: AbortSignal) => Promise<void>;
  /** The page's height over its width. */
  shape: (page: number) => Promise<number>;
  /** The boxes of each quote on a page, in the quotes' order. */
  marks: (page: number, quotes: readonly Quote[]) => Promise<MarkBox[][]>;
  close: () => void;
}

async function runsOf(page: PDFPageProxy): Promise<Run[]> {
  const { items } = await page.getTextContent();
  return items.flatMap((item) => ("str" in item && item.str
    ? [{ words: item.str, x: item.transform[4], y: item.transform[5], width: item.width, height: item.height || Math.abs(item.transform[3]) }]
    : []));
}

/** Opens a CV's PDF. Rejects for a file it cannot read, such as a locked one. */
export async function openCvPdf(bytes: ArrayBuffer): Promise<CvPdf> {
  const task = getDocument({ data: bytes, BinaryDataFactory: CharacterMaps });
  let file: PDFDocumentProxy;
  try {
    file = await task.promise;
  } catch (error) {
    // Its worker outlives a file it could not read.
    void task.destroy();
    throw error;
  }
  return {
    pages: file.numPages,
    async shape(number) {
      const { width, height } = (await file.getPage(number)).getViewport({ scale: 1 });
      return height / width;
    },
    async draw(number, canvas, width, signal) {
      const page = await file.getPage(number);
      if (signal.aborted) return;
      const dense = Math.min(window.devicePixelRatio || 1, 3);
      const viewport = page.getViewport({ scale: (width * dense) / page.getViewport({ scale: 1 }).width });
      canvas.width = Math.round(viewport.width);
      canvas.height = Math.round(viewport.height);
      const render = page.render({ canvas, viewport });
      signal.addEventListener("abort", () => render.cancel(), { once: true });
      await render.promise;
    },
    async marks(number, quotes) {
      const page = await file.getPage(number);
      const viewport = page.getViewport({ scale: 1 });
      const runs = await runsOf(page);
      return quotes.map((quote) => quoted(runs, quote, number).map((run) => {
        // From a little under the line's foot to its ascenders.
        const [x1, y1] = viewport.convertToViewportPoint(run.x, run.y - run.height * 0.25);
        const [x2, y2] = viewport.convertToViewportPoint(run.x + run.width, run.y + run.height * 0.9);
        return {
          left: Math.min(x1, x2) / viewport.width,
          top: Math.min(y1, y2) / viewport.height,
          width: Math.abs(x2 - x1) / viewport.width,
          height: Math.abs(y2 - y1) / viewport.height,
        };
      }));
    },
    close: () => void task.destroy(),
  };
}
