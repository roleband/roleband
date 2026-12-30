import { useEffect, useRef, useState } from "react";
import { api, type ApplicationDocument } from "../../api";
import { useAsyncResource } from "../../hooks/useAsyncResource";
import { useElementWidth } from "../../hooks/useElementWidth";
import {
  applicationsCvDownloadFailed,
  applicationsCvDownloadLabel,
  applicationsCvOpen,
  applicationsCvPage,
} from "../../copy/gen/applications";
import { FilePage, useToast } from "../../ui";
import { errorText } from "../../api/errorText";
import { saveFile } from "./saveFile";
import type { Quote } from "./cvMarks";
import type { CvPdf, MarkBox } from "./cvPdf";

/** A mark's place is only as exact as its words, so it covers a little more. */
const place = (box: MarkBox) => ({
  left: `${box.left * 100}%`, top: `${box.top * 100}%`, width: `${box.width * 100}%`, height: `${box.height * 100}%`,
});

/** One page of the CV, with the lines that answer the posting marked, and
 *  those of the point the person is on marked more. */
function Page({ pdf, number, quotes, chosen }: { pdf: CvPdf; number: number; quotes: readonly Quote[]; chosen: ReadonlySet<string> }) {
  const canvas = useRef<HTMLCanvasElement>(null);
  const [sheet, setSheet] = useState<HTMLElement | null>(null);
  const width = useElementWidth(sheet);
  const [shape, setShape] = useState<number | null>(null);
  const [marks, setMarks] = useState<MarkBox[][]>([]);
  useEffect(() => {
    let live = true;
    void pdf.shape(number).then((ratio) => { if (live) setShape(ratio); }, () => undefined);
    void pdf.marks(number, quotes).then((found) => { if (live) setMarks(found); }, () => undefined);
    return () => { live = false; };
  }, [pdf, number, quotes]);
  useEffect(() => {
    if (!width || !canvas.current) return;
    const leaving = new AbortController();
    // A drawing given up for a wider one rejects, and so does a page the file has broken.
    void pdf.draw(number, canvas.current, width, leaving.signal).catch(() => undefined);
    return () => leaving.abort();
  }, [pdf, number, width]);
  return (
    <span className="app-cv-sheet" ref={setSheet} style={{ aspectRatio: shape ? `1 / ${shape}` : undefined }}>
      <canvas ref={canvas} />
      {quotes.map((quote, index) => marks[index]?.map((box, line) => (
        <i key={`${index}-${line}`} data-on={chosen.has(quote.text) ? "" : undefined} style={place(box)} />
      )))}
    </span>
  );
}

/** The CV as its own pages, small, side by side: one button that opens it to
 *  read. A file with no pages to draw, a Word file or a PDF this cannot read,
 *  is the drawing every file has, which opens the same way. */
export function CvPages({ jobId, doc, quotes, chosen, onOpen }: {
  jobId: number;
  doc: ApplicationDocument;
  /** The lines of the CV that answer the posting. */
  quotes: readonly Quote[];
  chosen: ReadonlySet<string>;
  onOpen: () => void;
}) {
  const { toast } = useToast();
  const drawable = doc.media_type === "application/pdf";
  const read = useAsyncResource(async (signal) => {
    if (!drawable) return null;
    const [blob, { openCvPdf }] = await Promise.all([api.documentFile(jobId, doc.id, signal), import("./cvPdf")]);
    const pdf = await openCvPdf(await blob.arrayBuffer());
    if (signal.aborted) pdf.close();
    return pdf;
  }, [jobId, doc.id, drawable]);
  const pdf = read.data ?? null;
  useEffect(() => () => pdf?.close(), [pdf]);

  const download = async () => {
    try {
      saveFile(await api.documentFile(jobId, doc.id), doc.filename);
    } catch (error) {
      toast({ key: "applications", tone: "error", text: errorText(error, applicationsCvDownloadFailed()) });
    }
  };
  if (!drawable || read.error) {
    return (
      <div className="app-cv-file">
        <FilePage
          label={applicationsCvOpen()}
          onOpen={onOpen}
          corner={{ label: applicationsCvDownloadLabel(), onPress: () => void download() }}
        />
      </div>
    );
  }
  const numbers = pdf ? Array.from({ length: pdf.pages }, (_, index) => index + 1) : [1, 2];
  return (
    <button type="button" className="app-cv-pages" aria-label={applicationsCvOpen()} data-count={Math.min(numbers.length, 3)} onClick={onOpen}>
      {numbers.map((number) => (
        <span className="app-cv-leaf" key={number}>
          {pdf ? <Page pdf={pdf} number={number} quotes={quotes} chosen={chosen} /> : <span className="app-cv-sheet" />}
          {numbers.length > 1 && <small aria-hidden="true">{applicationsCvPage({ number })}</small>}
        </span>
      ))}
    </button>
  );
}
