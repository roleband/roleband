import type { Ref } from "react";
import "./BrandMark.css";

/* The product's own mark: the light with his lantern, in his own colours. The picture comes
 * from `brand/small_light.py`, and it is decoration: the app's name is said in words. */
export function BrandMark({ ref }: { ref?: Ref<HTMLSpanElement> }) {
  return <span ref={ref} className="ui-brand-mark" data-brand-mark="" aria-hidden="true" />;
}
