import { type RefObject, useEffect, useRef } from "react";
import { Button } from "../ui";
import "./Pager.css";
import { sharedPagerLabel, sharedPagerPage } from "../copy/gen/shared";

/** The pages a pager names, in order, `null` standing for a run left out.
 *  Up to seven pages, every one; past that, seven places: the first page and
 *  the last, and the current page with both its neighbours, so the next page
 *  and the one before are always one click away and the row keeps its width
 *  as the person steps through it. */
export function pageSlots(page: number, pages: number): (number | null)[] {
  if (pages <= 7) return Array.from({ length: pages }, (_, i) => i + 1);
  if (page <= 4) return [1, 2, 3, 4, 5, null, pages];
  if (page >= pages - 3) return [1, null, pages - 4, pages - 3, pages - 2, pages - 1, pages];
  return [1, null, page - 1, page, page + 1, null, pages];
}

/** The page the person chose last, until a pager marks it. Held outside the
 *  component: a screen may show its loading skeleton in the list's place while
 *  the page loads, so the pager that marks the page is a new one. */
let chosenPage: number | null = null;

/** The page numbers, the current one marked as the chosen tab is. Nothing
 *  when everything fits on one page. Offset state (including reconciliation
 *  after a count shrinks) stays with its query.
 *
 *  `scrollContainer` is the scroll of a screen whose content is the paged
 *  list: a chosen page brings it back to its top, so the page starts at its
 *  first row under the pinned toolbar and column head. Left where it was, the
 *  scroll is clipped to the shorter skeleton the screen shows while the page
 *  loads, and the new page opens part way down with its first row under the
 *  head. A list paged inside a longer screen passes none. */
export function Pager({ total, pageSize, offset, onOffsetChange, scrollContainer }: {
  total: number;
  pageSize: number;
  offset: number;
  onOffsetChange: (offset: number) => void;
  scrollContainer?: RefObject<HTMLElement | null>;
}) {
  const pages = Math.max(1, Math.ceil(total / pageSize));
  const page = Math.min(pages, Math.floor(offset / pageSize) + 1);
  const navRef = useRef<HTMLElement>(null);
  const currentRef = useRef<HTMLSpanElement>(null);

  // A chosen page's button becomes the current mark, so the focus it held
  // would fall to the document. It moves to the mark instead, keeping a
  // keyboard person's place in the row; focus the person put elsewhere in the
  // meantime stays where it is.
  useEffect(() => {
    if (chosenPage !== page) return;
    chosenPage = null;
    const active = document.activeElement;
    if (active == null || active === document.body || navRef.current?.contains(active)) {
      currentRef.current?.focus({ preventScroll: true });
    }
  }, [page]);

  if (pages <= 1) return null;

  return (
    <nav ref={navRef} className="pager" aria-label={sharedPagerLabel()} data-selection="chrome">
      <ol className="pager-pages">
        {pageSlots(page, pages).map((slot, index) => (
          slot == null ? (
            <li key={`gap-${index}`} className="pager-gap" aria-hidden="true">…</li>
          ) : (
            <li key={slot}>
              {slot === page ? (
                <span ref={currentRef} className="pager-page pager-current" aria-current="page" tabIndex={-1}>
                  {slot}
                </span>
              ) : (
                <Button
                  variant="icon"
                  size="sm"
                  className="ui-btn-bar pager-page"
                  aria-label={sharedPagerPage({ page: slot })}
                  onClick={() => {
                    chosenPage = slot;
                    scrollContainer?.current?.scrollTo?.({ top: 0, behavior: "instant" });
                    onOffsetChange((slot - 1) * pageSize);
                  }}
                >
                  {slot}
                </Button>
              )}
            </li>
          )
        ))}
      </ol>
    </nav>
  );
}
