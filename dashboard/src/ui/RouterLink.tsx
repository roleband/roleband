import { forwardRef } from "react";
import { Link, type LinkProps } from "react-router-dom";
import { buttonClasses, type ButtonSize, type ButtonVariant } from "./Button";
import "./Button.css";
import { Icon } from "./Icon";
import "./ExternalLink.css";

/* A move to another screen of the app, in the look of `ui/Button`
 * (docs/ui.md, Controls). It stays a router `Link`, so it keeps what a
 * `<button>` cannot: an address, middle-click and open in a new tab, and the
 * link role. Variants and sizes are Button's, with the same defaults; `link`
 * is the text rank and takes no size. There is no `disabled`: a move that is
 * not available is not rendered.
 *
 * `newTab` is for something to read beside unfinished work (docs/ui.md,
 * Controls): the page the person is on stays as it is, and the glyph says so
 * before the click. */
export interface RouterLinkProps extends LinkProps {
  variant?: ButtonVariant;
  size?: ButtonSize;
  /** Opens in a new tab, with the `external` glyph after its words. */
  newTab?: boolean;
}

const NEW_TAB = { target: "_blank", rel: "noreferrer" } as const;

export const RouterLink = forwardRef<HTMLAnchorElement, RouterLinkProps>(function RouterLink(
  { variant = "ghost", size = "md", className, newTab = false, children, ...rest },
  ref,
) {
  return (
    <Link ref={ref} className={buttonClasses(variant, size, className)} {...rest} {...(newTab ? NEW_TAB : {})}>
      {children}
      {newTab && <span className="ui-new-tab-mark" aria-hidden="true">{"\u2060"}<Icon name="external" size={12} /></span>}
    </Link>
  );
});
