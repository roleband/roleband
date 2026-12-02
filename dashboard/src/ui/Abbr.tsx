import "./Abbr.css";

/** A short form in a column, row or chip too narrow for the full words
 *  (Est. TC). The eye reads the short form and gets the full words in a tip on
 *  hover, or on keyboard focus of the control it sits in; a screen reader hears
 *  only the full words, since an abbreviation spoken letter by letter means
 *  nothing.
 *
 *  The tip is the app's own, not `title`: a browser's title tooltip waits, and
 *  some hosts never show it at all.
 *
 *  The short form is hidden from readers, and the shell makes hidden text
 *  unselectable; it is the text on screen, so it claims selection back and
 *  copies like the labels beside it. */
export function Abbr({ short, full }: { short: string; full: string }) {
  return (
    <abbr className="ui-abbr">
      <span aria-hidden="true" data-selection="content">
        {short}
      </span>
      <span className="sr-only">{full}</span>
      <span className="ui-abbr-tip" aria-hidden="true">
        {full}
      </span>
    </abbr>
  );
}
