import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ApiError, api, type ApplicationCv } from "../../api";
import { msg } from "../../test/msg";
import { ToastProvider } from "../../ui";
import { recordDay } from "./recordDays";
import { CvSection } from "./CvSection";

/* The CV kept with a role, under Pipeline in the side column: an empty page
 * while the role is prepared for or applied to, then the page marked with its
 * state, which opens the file to read, mark sent, download or discard. */

vi.mock("../../api", async (importOriginal) => ({
  ...(await importOriginal<typeof import("../../api")>()),
  api: { cvFile: vi.fn() },
}));

const NOW = new Date("2026-11-21T12:00:00Z");
const PDF = new Blob(["%PDF-1.7 the CV"], { type: "application/pdf" });

function keptCv(overrides: Partial<ApplicationCv> = {}): ApplicationCv {
  return {
    id: 5,
    filename: "Ana Ruiz, CV for Wallet.pdf",
    media_type: "application/pdf",
    size_bytes: 2048,
    attached_at: "2026-11-18T10:00:00Z",
    sent_at: null,
    ...overrides,
  };
}

function renderSection(props: { cv?: ApplicationCv | null; preparing?: boolean; applied?: boolean } = {}) {
  const onAttach = vi.fn(async () => true);
  const onMarkSent = vi.fn(async () => true);
  const onDiscard = vi.fn(async () => true);
  const tree = (cv: ApplicationCv | null) => (
    <ToastProvider>
      <CvSection
        jobId={101}
        cv={cv}
        preparing={props.preparing ?? true}
        applied={props.applied ?? false}
        now={NOW}
        onAttach={onAttach}
        onMarkSent={onMarkSent}
        onDiscard={onDiscard}
      />
    </ToastProvider>
  );
  const view = render(tree(props.cv ?? null));
  return { onAttach, onMarkSent, onDiscard, show: (cv: ApplicationCv | null) => view.rerender(tree(cv)) };
}

const emptyPage = () => screen.queryByRole("button", { name: msg("applications-cv-empty") });
const page = () => screen.getByRole("button", { name: msg("applications-cv-open") });
const reader = (cv: ApplicationCv) => screen.queryByRole("dialog", { name: cv.filename });
/** What a file drag carries: files, or only text dragged from a page. */
const carrying = (types: string[], files: File[] = []) => ({ dataTransfer: { types, files, dropEffect: "none" } });

let saved: { name: string; href: string }[];
beforeEach(() => {
  saved = [];
  vi.mocked(api.cvFile).mockReset();
  URL.createObjectURL = vi.fn(() => "blob:the-cv");
  URL.revokeObjectURL = vi.fn();
  vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function (this: HTMLAnchorElement) {
    saved.push({ name: this.download, href: this.href });
  });
});
afterEach(() => {
  vi.restoreAllMocks();
});

describe("the CV section", () => {
  it("offers an empty page while the role is prepared for, and nothing once it is past that with no CV", () => {
    renderSection({ preparing: true });
    expect(screen.getByText(msg("applications-cv-title"))).toBeInTheDocument();
    expect(emptyPage()).toHaveTextContent(msg("applications-cv-empty"));
    expect(screen.queryByText(msg("applications-cv-ready"))).toBeNull();
  });

  it("names the empty page by the words on it, and says after them what a press does", () => {
    renderSection({ preparing: true });
    // A name that holds the words on screen is the one speech control and a
    // person reading the page find; the action follows as its description.
    const empty = screen.getByRole("button", { name: msg("applications-cv-empty") });
    expect(empty).toHaveAccessibleDescription(msg("applications-cv-add"));
    expect(screen.queryByText(msg("applications-cv-add")), "the description is not drawn").not.toBeVisible();
  });

  it("draws nothing for a role saved or ended that has no CV", () => {
    renderSection({ preparing: false, applied: false });
    expect(screen.queryByText(msg("applications-cv-title"))).toBeNull();
    expect(emptyPage()).toBeNull();
  });

  it("still takes a CV once the role is applied to", async () => {
    const { onAttach } = renderSection({ preparing: false, applied: true });
    expect(emptyPage()).toHaveTextContent(msg("applications-cv-empty"));
    const file = new File(["my CV"], "cv.pdf", { type: "application/pdf" });
    await userEvent.upload(document.querySelector<HTMLInputElement>('input[type="file"]')!, file);
    expect(onAttach).toHaveBeenCalledWith(file);
  });

  it("takes a file chosen from the empty page", async () => {
    const { onAttach } = renderSection();
    const file = new File(["my CV"], "cv.pdf", { type: "application/pdf" });
    const input = document.querySelector<HTMLInputElement>('input[type="file"]')!;
    expect(input).toHaveAttribute("accept", expect.stringContaining(".pdf"));
    await userEvent.upload(input, file);
    expect(onAttach).toHaveBeenCalledWith(file);
  });

  it("takes a file dropped on the empty page, and says so while one is held over it", () => {
    const { onAttach } = renderSection();
    const file = new File(["my CV"], "cv.docx");
    const target = emptyPage()!;
    // Text dragged from a page is not a file: the page does not answer it.
    fireEvent.dragEnter(target, carrying(["text/plain"]));
    expect(target).toHaveTextContent(msg("applications-cv-empty"));
    fireEvent.dragEnter(target, carrying(["Files"], [file]));
    expect(target).toHaveTextContent(msg("applications-cv-drop"));
    fireEvent.drop(target, carrying(["Files"], [file]));
    expect(onAttach).toHaveBeenCalledWith(file);
    expect(target).toHaveTextContent(msg("applications-cv-empty"));
  });

  it("marks a kept CV ready to send with the day it was added, and offers no empty page", () => {
    const cv = keptCv();
    renderSection({ cv });
    expect(screen.getByText(msg("applications-cv-ready"))).toBeInTheDocument();
    expect(screen.getByText(recordDay(cv.attached_at, NOW))).toBeInTheDocument();
    expect(emptyPage()).toBeNull();
  });

  it("marks the CV sent with the application once the role is past preparing", () => {
    const cv = keptCv({ sent_at: "2026-11-20T09:00:00Z" });
    renderSection({ cv, preparing: false, applied: true });
    expect(screen.getByText(msg("applications-cv-sent", { day: recordDay(cv.sent_at!, NOW) }))).toBeInTheDocument();
    expect(screen.getByText(msg("applications-cv-sent-with"))).toBeInTheDocument();
    expect(screen.queryByText(msg("applications-cv-ready"))).toBeNull();
  });

  it("downloads from the page's corner without opening the CV", async () => {
    vi.mocked(api.cvFile).mockResolvedValue(PDF);
    const cv = keptCv();
    renderSection({ cv });
    await userEvent.click(screen.getByRole("button", { name: msg("applications-cv-download-label") }));
    await waitFor(() => expect(saved).toEqual([{ name: cv.filename, href: "blob:the-cv" }]));
    expect(api.cvFile).toHaveBeenCalledWith(101, cv.id);
    expect(reader(cv)).toBeNull();
  });

  it("says a download that failed, in the person's words", async () => {
    vi.mocked(api.cvFile).mockRejectedValue(new TypeError("Failed to fetch"));
    renderSection({ cv: keptCv() });
    await userEvent.click(screen.getByRole("button", { name: msg("applications-cv-download-label") }));
    expect(await screen.findByText(msg("applications-cv-download-failed"))).toBeInTheDocument();
    expect(saved).toEqual([]);
  });
});

describe("the CV reader", () => {
  it("opens from the page with the CV's state, and shows a PDF in the browser's own viewer", async () => {
    vi.mocked(api.cvFile).mockResolvedValue(PDF);
    const cv = keptCv();
    renderSection({ cv });
    await userEvent.click(page());
    const dialog = reader(cv)!;
    expect(within(dialog).getByText(msg("applications-cv-ready"))).toBeInTheDocument();
    const frame = await waitFor(() => dialog.querySelector("iframe")!);
    expect(frame).toHaveAttribute("title", cv.filename);
    expect(frame.getAttribute("src")).toMatch(/^blob:the-cv#/);
    expect(api.cvFile).toHaveBeenCalledWith(101, cv.id, expect.any(AbortSignal));

    await userEvent.click(within(dialog).getByRole("button", { name: msg("applications-cv-download") }));
    expect(saved).toEqual([{ name: cv.filename, href: "blob:the-cv" }]);
  });

  it("shows a text CV as its text, and any other kind as a word to download it", async () => {
    vi.mocked(api.cvFile).mockResolvedValueOnce(new Blob(["Ana Ruiz\nProduct manager"], { type: "text/plain" }));
    const text = keptCv({ filename: "cv.txt", media_type: "text/plain" });
    renderSection({ cv: text });
    await userEvent.click(page());
    expect(await within(reader(text)!).findByText(/Product manager/)).toBeInTheDocument();
    expect(reader(text)!.querySelector("iframe")).toBeNull();
  });

  it("says a Word CV opens in its own app, and still downloads it", async () => {
    vi.mocked(api.cvFile).mockResolvedValue(new Blob(["PK"]));
    const word = keptCv({ filename: "cv.docx", media_type: "application/vnd.openxmlformats-officedocument.wordprocessingml.document" });
    renderSection({ cv: word });
    await userEvent.click(page());
    expect(await within(reader(word)!).findByText(msg("applications-cv-no-preview"))).toBeInTheDocument();
    expect(reader(word)!.querySelector("iframe")).toBeNull();
    await userEvent.click(within(reader(word)!).getByRole("button", { name: msg("applications-cv-download") }));
    expect(saved.map((file) => file.name)).toEqual(["cv.docx"]);
  });

  it("asks before discarding: Cancel keeps the CV, Discard lets it go and closes the reader", async () => {
    vi.mocked(api.cvFile).mockResolvedValue(PDF);
    const cv = keptCv();
    const { onDiscard } = renderSection({ cv });
    await userEvent.click(page());
    const bin = within(reader(cv)!).getByRole("button", { name: msg("applications-cv-discard-label") });
    const question = () => screen.queryByRole("group", { name: msg("applications-cv-discard-confirm") });

    await userEvent.click(bin);
    await userEvent.click(within(question()!).getByRole("button", { name: msg("applications-interview-cancel") }));
    expect(question()).toBeNull();
    expect(bin).toHaveFocus();
    expect(onDiscard).not.toHaveBeenCalled();

    await userEvent.click(bin);
    await userEvent.click(within(question()!).getByRole("button", { name: msg("applications-cv-discard") }));
    expect(onDiscard).toHaveBeenCalledWith(cv);
    expect(reader(cv)).toBeNull();
  });

  it("marks a CV sent once the role is applied to, and Undo in its place takes that back", async () => {
    vi.mocked(api.cvFile).mockResolvedValue(PDF);
    const cv = keptCv();
    const { onMarkSent, show } = renderSection({ cv, preparing: false, applied: true });
    await userEvent.click(page());
    const mark = within(reader(cv)!).getByRole("button", { name: msg("applications-cv-mark-sent") });

    await userEvent.click(mark);
    expect(onMarkSent).toHaveBeenLastCalledWith(cv, true);
    // The role read again: the CV reads sent, and Undo holds the keyboard in Mark as sent's place.
    const sent = { ...cv, sent_at: "2026-11-21T11:59:00Z" };
    show(sent);
    expect(within(reader(sent)!).getByText(msg("applications-cv-sent", { day: recordDay(sent.sent_at, NOW) }))).toBeInTheDocument();
    expect(mark).toHaveTextContent(msg("applications-cv-mark-sent-undo"));
    expect(mark).toHaveFocus();

    await userEvent.click(mark);
    expect(onMarkSent).toHaveBeenLastCalledWith(sent, false);
    show(cv);
    expect(mark).toHaveTextContent(msg("applications-cv-mark-sent"));
    expect(mark).toHaveFocus();
  });

  it("offers Mark as sent only for a CV not sent once the role is applied to", async () => {
    vi.mocked(api.cvFile).mockResolvedValue(PDF);
    const markButton = () => screen.queryByRole("button", { name: msg("applications-cv-mark-sent") });
    // Before applying, the move that applies marks it.
    const preparing = renderSection({ cv: keptCv(), preparing: true, applied: false });
    await userEvent.click(page());
    expect(reader(keptCv())).not.toBeNull();
    expect(markButton()).toBeNull();
    // A CV already sent says so in the head, with nothing to press.
    preparing.show(null);
    const sent = keptCv({ sent_at: "2026-11-20T09:00:00Z" });
    renderSection({ cv: sent, preparing: false, applied: true });
    await userEvent.click(screen.getByRole("button", { name: msg("applications-cv-open") }));
    expect(reader(sent)).not.toBeNull();
    expect(markButton()).toBeNull();
    expect(screen.queryByRole("button", { name: msg("applications-cv-mark-sent-undo") })).toBeNull();
  });

  it("keeps Mark as sent as it was when the mark is refused", async () => {
    vi.mocked(api.cvFile).mockResolvedValue(PDF);
    const cv = keptCv();
    const { onMarkSent } = renderSection({ cv, preparing: false, applied: true });
    onMarkSent.mockResolvedValueOnce(false);
    await userEvent.click(page());
    const mark = within(reader(cv)!).getByRole("button", { name: msg("applications-cv-mark-sent") });
    await userEvent.click(mark);
    expect(onMarkSent).toHaveBeenCalledWith(cv, true);
    expect(mark).toHaveTextContent(msg("applications-cv-mark-sent"));
  });

  it("says a file it could not read, and reads it again on Try again", async () => {
    vi.mocked(api.cvFile).mockRejectedValueOnce(new TypeError("Failed to fetch")).mockResolvedValueOnce(PDF);
    const cv = keptCv();
    renderSection({ cv });
    await userEvent.click(page());
    const dialog = reader(cv)!;
    expect(await within(dialog).findByText(msg("applications-cv-read-failed"))).toBeInTheDocument();
    await userEvent.click(within(dialog).getByRole("button", { name: msg("common-try-again") }));
    await waitFor(() => expect(dialog.querySelector("iframe")).not.toBeNull());
  });

  it("says a CV discarded elsewhere is gone, with nothing to try again", async () => {
    vi.mocked(api.cvFile).mockRejectedValue(new ApiError("gone", 404, "cv-not-found"));
    const cv = keptCv();
    renderSection({ cv });
    await userEvent.click(page());
    expect(await within(reader(cv)!).findByText(msg("error-cv-not-found"))).toBeInTheDocument();
    expect(within(reader(cv)!).queryByRole("button", { name: msg("common-try-again") })).toBeNull();
  });
});

describe("the keyboard, and files let go elsewhere", () => {
  /** The section as the posting draws it, drawn again with the CV it reads next. */
  function drawn(cv: ApplicationCv | null, onAttach: (file: File) => Promise<boolean>, onDiscard = vi.fn(async () => true)) {
    const tree = (kept: ApplicationCv | null) => (
      <ToastProvider>
        <CvSection jobId={101} cv={kept} preparing applied={false} now={NOW} onAttach={onAttach} onMarkSent={vi.fn(async () => true)} onDiscard={onDiscard} />
      </ToastProvider>
    );
    const view = render(tree(cv));
    return { show: (next: ApplicationCv | null) => view.rerender(tree(next)), view, onDiscard };
  }
  const fileInput = () => document.querySelector<HTMLInputElement>('input[type="file"]')!;

  it("leaves the keyboard where the person moved it while the file was on its way", async () => {
    let land: (kept: boolean) => void = () => undefined;
    const onAttach = vi.fn(() => new Promise<boolean>((resolve) => {
      land = resolve;
    }));
    const { show } = drawn(null, onAttach);
    emptyPage()!.focus();
    await userEvent.upload(fileInput(), new File(["my CV"], "cv.pdf"));
    await waitFor(() => expect(onAttach).toHaveBeenCalled());
    const elsewhere = document.createElement("button");
    document.body.append(elsewhere);
    elsewhere.focus();

    await act(async () => land(true));
    show(keptCv());

    expect(elsewhere).toHaveFocus();
    elsewhere.remove();
  });

  it("moves the keyboard to the page that replaces the one pressed, after adding and after discarding", async () => {
    vi.mocked(api.cvFile).mockResolvedValue(PDF);
    const cv = keptCv();
    const onAttach = vi.fn(async () => true);
    const { show, onDiscard } = drawn(null, onAttach);
    emptyPage()!.focus();
    await userEvent.upload(fileInput(), new File(["my CV"], "cv.pdf"));
    await waitFor(() => expect(onAttach).toHaveBeenCalled());
    show(cv);
    await waitFor(() => expect(page()).toHaveFocus());

    await userEvent.click(page());
    await userEvent.click(within(reader(cv)!).getByRole("button", { name: msg("applications-cv-discard-label") }));
    await userEvent.click(screen.getByRole("button", { name: msg("applications-cv-discard") }));
    expect(onDiscard).toHaveBeenCalledWith(cv);
    show(null);
    await waitFor(() => expect(emptyPage()).toHaveFocus());
  });

  it("leaves the keyboard where it is when the CV was refused", async () => {
    const onAttach = vi.fn(async () => false);
    const { show } = drawn(null, onAttach);
    emptyPage()!.focus();
    await userEvent.upload(fileInput(), new File(["my CV"], "cv.pdf"));
    await waitFor(() => expect(onAttach).toHaveBeenCalled());
    const elsewhere = document.createElement("button");
    document.body.append(elsewhere);
    elsewhere.focus();
    // A CV kept from another window later does not take the keyboard.
    show(keptCv());
    await screen.findByText(msg("applications-cv-ready"));
    expect(elsewhere).toHaveFocus();
    elsewhere.remove();
  });

  it("keeps the keyboard on the empty page while a file is on its way, and takes no other", async () => {
    let settle!: (kept: boolean) => void;
    const onAttach = vi.fn(() => new Promise<boolean>((resolve) => (settle = resolve)));
    drawn(null, onAttach);
    const target = emptyPage()!;
    target.focus();
    await userEvent.upload(fileInput(), new File(["first"], "first.pdf"));
    expect(target).toHaveAttribute("aria-busy", "true");
    expect(target).toHaveAttribute("aria-disabled", "true");
    expect(target).not.toBeDisabled();
    target.focus();
    expect(target).toHaveFocus();
    fireEvent.drop(target, carrying(["Files"], [new File(["second"], "second.pdf")]));
    await userEvent.upload(fileInput(), new File(["third"], "third.pdf"));
    expect(onAttach).toHaveBeenCalledTimes(1);
    await act(async () => settle(false));
    expect(target).not.toHaveAttribute("aria-busy");
  });

  it("closes only the discard question on Escape, with the keyboard back on the bin, then the reader", async () => {
    vi.mocked(api.cvFile).mockResolvedValue(PDF);
    const cv = keptCv();
    renderSection({ cv });
    await userEvent.click(page());
    const bin = within(reader(cv)!).getByRole("button", { name: msg("applications-cv-discard-label") });
    await userEvent.click(bin);
    expect(screen.getByRole("group", { name: msg("applications-cv-discard-confirm") })).toBeInTheDocument();
    await userEvent.keyboard("{Escape}");
    expect(screen.queryByRole("group", { name: msg("applications-cv-discard-confirm") })).toBeNull();
    expect(reader(cv)).not.toBeNull();
    expect(bin).toHaveFocus();
    await userEvent.keyboard("{Escape}");
    expect(reader(cv)).toBeNull();
  });

  it("refuses a file let go beside the empty page, but not text, a field's own drop, or once no page takes one", () => {
    const file = new File(["my CV"], "cv.pdf");
    const { show } = drawn(null, vi.fn(async () => true));
    // fireEvent answers false when the drop was refused.
    expect(fireEvent.dragOver(document.body, carrying(["Files"], [file]))).toBe(false);
    expect(fireEvent.drop(document.body, carrying(["Files"], [file]))).toBe(false);
    expect(fireEvent.drop(document.body, carrying(["text/plain"]))).toBe(true);
    const field = document.createElement("textarea");
    document.body.append(field);
    expect(fireEvent.drop(field, carrying(["Files"], [file]))).toBe(true);
    field.remove();
    show(keptCv());
    expect(fireEvent.drop(document.body, carrying(["Files"], [file]))).toBe(true);
  });
});
