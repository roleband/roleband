/* A selection dragged out of the notes page reaches the text's nearest edge,
 * as it does in a native text field.
 *
 * ProseMirror makes a drag selection itself: it cancels the browser's own and
 * reads each pointer move through `view.posAtCoords`, which has no position
 * for a point outside the page, so the move is dropped and the selection stays
 * where the pointer left the text. While the button is held after a press on
 * the page, this answers such a point with the edge it stands nearest, and
 * ProseMirror goes on selecting with its own anchor, word steps and scrolling. */

import { Extension } from "@tiptap/core";
import { Plugin, Selection } from "@tiptap/pm/state";
import type { EditorView } from "@tiptap/pm/view";

interface Box { left: number; right: number; top: number; bottom: number }
interface Point { left: number; top: number }

/** Where a point outside the page's box takes a dragged selection: above the
 *  box, the text's start; below it, the text's end; beside a line, the point
 *  moved just inside the box, level with it. Null for a point in the box. */
export function edgeFor(box: Box, at: Point): "start" | "end" | Point | null {
  if (at.top < box.top) return "start";
  if (at.top >= box.bottom) return "end";
  if (at.left >= box.left && at.left < box.right) return null;
  return { left: Math.min(Math.max(at.left, box.left + 1), box.right - 1), top: at.top };
}

type Found = ReturnType<EditorView["posAtCoords"]>;

export const dragPastEdge = Extension.create({
  name: "notesDragPastEdge",
  addProseMirrorPlugins() {
    let held = false;
    return [
      new Plugin({
        props: {
          handleDOMEvents: {
            mousedown: (_view, event) => {
              held = event.button === 0;
              return false;
            },
          },
        },
        view: (view) => {
          const own = view.posAtCoords.bind(view);
          view.posAtCoords = (coords): Found => {
            const found = own(coords);
            if (found || !held) return found;
            const edge = edgeFor(view.dom.getBoundingClientRect(), coords);
            if (edge === "start") return { pos: Selection.atStart(view.state.doc).from, inside: -1 };
            if (edge === "end") return { pos: Selection.atEnd(view.state.doc).to, inside: -1 };
            return edge ? own(edge) : null;
          };
          const letGo = () => {
            held = false;
          };
          window.addEventListener("mouseup", letGo, true);
          window.addEventListener("dragstart", letGo, true);
          window.addEventListener("blur", letGo);
          return {
            destroy: () => {
              Reflect.deleteProperty(view, "posAtCoords");
              window.removeEventListener("mouseup", letGo, true);
              window.removeEventListener("dragstart", letGo, true);
              window.removeEventListener("blur", letGo);
            },
          };
        },
      }),
    ];
  },
});
