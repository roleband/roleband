import { useState } from "react";
import { Link } from "react-router-dom";
import type { ApplicationCard } from "../../api";
import type { StageSlug } from "../../copy/vocabulary";
import { companyName } from "../../format";
import { Button, CompanyIcon, Content, Icon, MenuItem, dragSurface } from "../../ui";
import { applicationsCardActions, applicationsMenuLabel, applicationsMenuRemove } from "../../copy/gen/applications";
import { cardNoticeKind } from "./postingNotice";
import { useRoleLink } from "./roleLink";
import { CardComposer } from "./CardComposer";
import type { WordsKind } from "./CaptureParts";
import { SignalRow } from "./SignalRow";
import { StageMenu } from "./StageMenu";
import type { CardDragHandlers } from "./useCardDrag";

export interface ApplicationTileProps {
  card: ApplicationCard;
  now: Date;
  onMove: (card: ApplicationCard, stage: StageSlug) => void;
  onRemove: (card: ApplicationCard) => void;
  /** The board's handlers that drag this card to another column. */
  drag?: CardDragHandlers;
  /** How far the card is drawn from its place while it is dragged. */
  dragged?: { dx: number; dy: number } | null;
  /** Whether the card matches the filters while the board highlights
   *  matches; unset when nothing highlights. */
  match?: boolean;
  /** The card has just been moved here: it wears the ring for a moment, so
   *  the eye finds where its column put it. */
  landed?: boolean;
}

/** One application on the board. The title opens the application, and its
 *  link covers the card, the row of signals under it included; the one button
 *  beside the company holds every move.
 *  The card itself drags to another column, the pointer's fast path for the
 *  same moves. */
export function ApplicationTile({ card, now, onMove, onRemove, drag, dragged, match, landed }: ApplicationTileProps) {
  const [menuButton, setMenuButton] = useState<HTMLButtonElement | null>(null);
  const [menuOpen, setMenuOpen] = useState(false);
  const [tile, setTile] = useState<HTMLDivElement | null>(null);
  const [composing, setComposing] = useState<WordsKind | null>(null);
  const role = useRoleLink();
  const company = companyName(card.company);

  /* A drag surface (src/ui/dragSurface.ts): a drag that starts on the card
     moves it and selects nothing. The company and the title stay copyable
     by select-all, as content inside a control. */
  return (
    <>
    <div
      ref={setTile}
      className="app-tile"
      data-job-id={card.job_id}
      data-posting-closed={cardNoticeKind(card) === "closed" || undefined}
      data-dragging={dragged ? "" : undefined}
      data-match={match == null ? undefined : String(match)}
      data-landed={landed ? "" : undefined}
      style={dragged ? { transform: `translate(${dragged.dx}px, ${dragged.dy}px)` } : undefined}
      {...dragSurface}
      {...drag}
    >
      <div className="app-tile-head">
        <CompanyIcon slug={card.company} display={company} size={16} />
        <span className="app-tile-company" data-selection="content">{company}</span>
        <Button
          ref={setMenuButton}
          variant="icon"
          size="sm"
          className="app-tile-menu"
          aria-label={applicationsCardActions({ title: card.title })}
          aria-haspopup="dialog"
          aria-expanded={menuOpen}
          onClick={() => setMenuOpen((open) => !open)}
        >
          <Icon name="more" size={16} />
        </Button>
      </div>
      <Link {...role(card)} className="app-tile-open" draggable={false}>
        <span className="app-tile-title" data-selection="content"><Content text={card.title} /></span>
      </Link>
      <SignalRow card={card} now={now} tile={tile} />
    </div>
    {/* Beside the card, not in it: the menu is portalled, and React would
        bubble a press inside it to the card's drag handlers. */}
      <StageMenu
        current={card.stage}
        endedAt={card.ended_at_stage}
        label={applicationsMenuLabel({ title: card.title })}
        anchor={menuButton}
        isOpen={menuOpen}
        onClose={() => setMenuOpen(false)}
        onMove={(stage) => {
          setMenuOpen(false);
          onMove(card, stage);
        }}
        onCapture={(kind) => {
          // The menu's button opened all this, and the composer gives the
          // keyboard back to it: it is the composer's opener, not the menu.
          menuButton?.focus();
          setMenuOpen(false);
          setComposing(kind);
        }}
      >
        {/* Leaving the pipeline is offered at every stage: the role keeps
            what it holds, and saving it again brings it back. */}
        <MenuItem
          onSelect={() => {
            setMenuOpen(false);
            onRemove(card);
          }}
        >
          {applicationsMenuRemove()}
        </MenuItem>
      </StageMenu>
      <CardComposer card={card} kind={composing} anchor={tile} onClose={() => setComposing(null)} />
    </>
  );
}
