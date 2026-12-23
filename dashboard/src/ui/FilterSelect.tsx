import { ReactNode, useEffect, useId, useMemo, useRef, useState } from "react";
import { SearchField } from "./SearchField";
import { Button } from "./Button";
import { Icon } from "./Icon";
import { Popover } from "./Popover";
import "./FilterSelect.css";
import {
  sharedFilterRailNoOptionsMatch,
  sharedFilterSelectClear,
  sharedFilterSelectFilter,
  sharedFilterSelectFilterBy,
  sharedFilterSelectFilterByCount,
  sharedFilterSelectOptions,
  sharedFilterSelectSearch,
  sharedFilterSelectSearch2,
} from "../copy/gen/shared";

// Config-driven select-in-a-popover (F1 primitive). One facet = one trigger
// button that opens an option list: single or multi select, optional search,
// optional custom option rendering.
//
// Keyboard: focus stays on one element while the arrows move the active
// option, which that element names in `aria-activedescendant`. Searchable, it
// is the search box, a combobox controlling the list (the command palette's
// pattern); otherwise the list itself, focused when it opens. Options are not
// tab stops.

export interface FilterSelectOption {
  value: string;
  label: string;
  /** Optional count rendered right-aligned (facet cardinality). */
  count?: number;
}

export interface FilterSelectProps {
  /** Facet name shown on the trigger, e.g. "Company". */
  label: string;
  options: FilterSelectOption[];
  selected: string[];
  onChange: (next: string[]) => void;
  /** Multi select (checkbox semantics). Default true; false = single select. */
  multiple?: boolean;
  searchable?: boolean;
  renderOption?: (option: FilterSelectOption, isSelected: boolean) => ReactNode;
  icon?: ReactNode;
  emptyText?: string;
  className?: string;
}

export function FilterSelect({
  label,
  options,
  selected,
  onChange,
  multiple = true,
  searchable = false,
  renderOption,
  icon,
  emptyText = sharedFilterRailNoOptionsMatch(),
  className,
}: FilterSelectProps) {
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState("");
  const [active, setActive] = useState(0);
  const triggerRef = useRef<HTMLButtonElement | null>(null);
  const id = useId();
  const listId = `${id}-list`;
  const searchRef = useRef<HTMLInputElement | null>(null);
  const listRef = useRef<HTMLDivElement | null>(null);

  const visible = useMemo(() => {
    const q = query.trim().toLowerCase();
    if (!q) return options;
    return options.filter(
      (o) => o.label.toLowerCase().includes(q) || o.value.toLowerCase().includes(q),
    );
  }, [options, query]);

  // Keep the active row valid as the query narrows the list.
  useEffect(() => {
    setActive((a) => Math.max(0, Math.min(a, visible.length - 1)));
  }, [visible.length]);

  // The search box takes focus, or the list when there is none. Here, in this
  // component's effect, and not by `autoFocus` or a callback ref: the
  // overlay's effect runs before this one and notes the focused element as
  // the one to hand focus back to on close, which has to be the button. While
  // the picker is open, options that arrive and a search that comes or goes
  // move focus to whichever now holds it.
  const listed = visible.length > 0;
  useEffect(() => {
    if (open) (searchRef.current ?? listRef.current)?.focus();
  }, [open, listed, searchable]);

  // The active option wears the ring, so it stays in sight as the arrows move
  // it past the edge of a list that scrolls.
  useEffect(() => {
    if (open) document.getElementById(`${id}-opt-${active}`)?.scrollIntoView?.({ block: "nearest" });
  }, [open, active, id]);

  /* An option takes the highlight only when the pointer has MOVED over it:
     arrowing scrolls options under a resting pointer, which the browser
     reports as the pointer entering them, and Enter would then act on an
     option the keyboard never reached. The press that opens the list says
     where the pointer starts, so its first move counts. */
  const pointerAt = useRef<{ x: number; y: number } | null>(null);
  const moved = (event: { clientX: number; clientY: number }) => {
    const last = pointerAt.current;
    pointerAt.current = { x: event.clientX, y: event.clientY };
    return last !== null && (last.x !== event.clientX || last.y !== event.clientY);
  };

  const close = () => {
    setOpen(false);
    setQuery("");
    setActive(0);
  };

  const toggleValue = (value: string) => {
    if (!multiple) {
      onChange(selected.includes(value) ? [] : [value]);
      close();
      return;
    }
    onChange(
      selected.includes(value) ? selected.filter((v) => v !== value) : [...selected, value],
    );
  };

  const onKeyDown = (e: React.KeyboardEvent) => {
    if (e.key === "ArrowDown") {
      e.preventDefault();
      setActive((a) => Math.min(a + 1, visible.length - 1));
    } else if (e.key === "ArrowUp") {
      e.preventDefault();
      setActive((a) => Math.max(a - 1, 0));
    } else if (e.key === "Home") {
      e.preventDefault();
      setActive(0);
    } else if (e.key === "End") {
      e.preventDefault();
      setActive(Math.max(0, visible.length - 1));
    } else if (e.key === "Enter") {
      e.preventDefault();
      const option = visible[active];
      if (option) toggleValue(option.value);
    }
  };

  const inSentence = String(label.toLowerCase());
  const triggerText = selected.length === 0 ? label : `${label} · ${selected.length}`;
  const activeId = visible.length ? `${id}-opt-${active}` : undefined;

  return (
    <>
      <button
        ref={triggerRef}
        type="button"
        className={`ui-filterselect-trigger${open ? " ui-open" : ""}${
          selected.length ? " ui-has-value" : ""
        }${className ? ` ${className}` : ""}`}
        aria-haspopup="dialog"
        aria-expanded={open}
        aria-label={
          selected.length === 0
            ? sharedFilterSelectFilterBy({ label: inSentence })
            : sharedFilterSelectFilterByCount({ label: inSentence, count: selected.length })
        }
        onClick={(event) => {
          // A press by key has no place (`detail` 0).
          pointerAt.current = event.detail > 0 ? { x: event.clientX, y: event.clientY } : null;
          if (open) close();
          else setOpen(true);
        }}
      >
        {icon}
        {triggerText}
      </button>
      <Popover
        isOpen={open}
        onClose={close}
        anchor={triggerRef.current}
        label={sharedFilterSelectFilter({ label: String(label) })}
        className="ui-filterselect-pop"
      >
        <div className="ui-filterselect" onKeyDown={onKeyDown}>
          <div className="ui-filterselect-head">
            <strong>{label}</strong>
            {multiple && selected.length > 0 && (
              <Button variant="link" className="ui-btn-quiet" onClick={() => onChange([])}>
                {sharedFilterSelectClear()}
              </Button>
            )}
          </div>
          {searchable && (
            <SearchField
              ref={searchRef}
              size="sm"
              className="ui-filterselect-search"
              label={sharedFilterSelectSearch({ label: String(label.toLowerCase()) })}
              placeholder={sharedFilterSelectSearch2({ label: String(label.toLowerCase()) })}
              value={query}
              onChange={setQuery}
              role="combobox"
              // With no option the list is not drawn, so the search names none.
              aria-expanded={visible.length > 0}
              aria-controls={visible.length > 0 ? listId : undefined}
              aria-autocomplete="list"
              aria-activedescendant={activeId}
            />
          )}
          {/* No options, no list: a listbox needs an option. */}
          {visible.length === 0 ? (
            <div className="ui-filterselect-empty" role="status">{emptyText}</div>
          ) : (
            <div
              ref={listRef}
              id={listId}
              className="ui-filterselect-list"
              role="listbox"
              aria-label={sharedFilterSelectOptions({ label: String(label) })}
              aria-multiselectable={multiple || undefined}
              aria-activedescendant={searchable ? undefined : activeId}
              tabIndex={searchable ? undefined : 0}
            >
              {visible.map((option, i) => {
                const isSelected = selected.includes(option.value);
                return (
                  <button
                    key={option.value}
                    type="button"
                    id={`${id}-opt-${i}`}
                    role="option"
                    tabIndex={-1}
                    aria-selected={isSelected}
                    className={`ui-filterselect-option${i === active ? " ui-cursor" : ""}`}
                    onClick={() => toggleValue(option.value)}
                    onMouseMove={(event) => {
                      if (moved(event)) setActive(i);
                    }}
                  >
                    {renderOption ? (
                      renderOption(option, isSelected)
                    ) : (
                      <>
                        <span className="ui-filterselect-mark" aria-hidden="true">
                          {isSelected && <Icon name="check" size={12} />}
                        </span>
                        <span className="ui-filterselect-label">{option.label}</span>
                        {option.count != null && (
                          <span className="ui-filterselect-count">{option.count}</span>
                        )}
                      </>
                    )}
                  </button>
                );
              })}
            </div>
          )}
        </div>
      </Popover>
    </>
  );
}
