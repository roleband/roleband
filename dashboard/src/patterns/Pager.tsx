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

/** The page numbers, the current one marked as the chosen tab is. Nothing
 *  when everything fits on one page. Offset state (including reconciliation
 *  after a count shrinks) stays with its query. */
export function Pager({ total, pageSize, offset, onOffsetChange }: {
  total: number;
  pageSize: number;
  offset: number;
  onOffsetChange: (offset: number) => void;
}) {
  const pages = Math.max(1, Math.ceil(total / pageSize));
  const page = Math.min(pages, Math.floor(offset / pageSize) + 1);
  if (pages <= 1) return null;

  return (
    <nav className="pager" aria-label={sharedPagerLabel()} data-selection="chrome">
      <ol className="pager-pages">
        {pageSlots(page, pages).map((slot, index) => (
          slot == null ? (
            <li key={`gap-${index}`} className="pager-gap" aria-hidden="true">…</li>
          ) : (
            <li key={slot}>
              {slot === page ? (
                <span className="pager-page pager-current" aria-current="page">{slot}</span>
              ) : (
                <Button
                  variant="icon"
                  size="sm"
                  className="ui-btn-bar pager-page"
                  aria-label={sharedPagerPage({ page: slot })}
                  onClick={() => onOffsetChange((slot - 1) * pageSize)}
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
