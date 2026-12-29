/* Where a message sits on a screen whose content stops short of the window.
 *
 * The toast host is the app's, fixed to the window's corner, which is right
 * where a screen fills the window. A screen that centres its content says here
 * where that content ends, and Toast.css reads it. The place is one value for
 * the whole app, so only the screen the reader is on may set it, and it gives
 * the corner back when it leaves or another screen covers it.
 */

export interface ToastPlace {
  /** From the window's right edge to the content's, in pixels. */
  end: number;
  /** The room a message has beside the content, in pixels. It stays inside it,
   *  unless the room is too narrow to read a message in (Toast.css). */
  width: number;
}

const END = "--toast-end";
const WIDTH = "--toast-width";

/** Moves the messages to `place`, or back to the window's corner with null. */
export function placeToasts(place: ToastPlace | null): void {
  const root = document.documentElement.style;
  if (!place) {
    root.removeProperty(END);
    root.removeProperty(WIDTH);
    return;
  }
  root.setProperty(END, `${place.end.toFixed(2)}px`);
  root.setProperty(WIDTH, `${place.width.toFixed(2)}px`);
}
