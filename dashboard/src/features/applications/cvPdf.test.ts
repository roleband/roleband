import { getDocument } from "pdfjs-dist/legacy/build/pdf.mjs";
import { expect, it, vi } from "vitest";
import { openCvPdf } from "./cvPdf";

vi.mock("pdfjs-dist/legacy/build/pdf.mjs", () => ({ GlobalWorkerOptions: {}, getDocument: vi.fn() }));
vi.mock("pdfjs-dist/legacy/build/pdf.worker.min.mjs?url", () => ({ default: "worker.mjs" }));

it("lets go of the worker of a file it cannot open, and says why", async () => {
  const locked = new Error("a password is needed");
  const destroy = vi.fn(async () => undefined);
  vi.mocked(getDocument).mockReturnValue({ promise: Promise.reject(locked), destroy } as unknown as ReturnType<typeof getDocument>);
  await expect(openCvPdf(new ArrayBuffer(1))).rejects.toBe(locked);
  expect(destroy).toHaveBeenCalledOnce();
});
