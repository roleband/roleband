import { useId } from "react";
import { layerPoints } from "../walk/RadarPyramid";

/* The radar's funnel alone, in the walk's own geometry (walk/RadarPyramid):
   five layers, each a dashed outline until its answer is saved, then filled.
   No guides, shares or captions: first setup's card writes only the level
   names beside it, and the walk's door draws it in small. */

/** The funnel's width and height in the walk's drawing: its centre is 96 and
 *  its widest half 90, so it fits 192 across. */
const WIDTH = 192;
const HEIGHT = 184;

export function FunnelShape({ filled, small = false }: { filled: readonly boolean[]; small?: boolean }) {
  const id = useId();
  return (
    <svg
      className={`setup-funnel${small ? " is-small" : ""}`}
      viewBox={`0 0 ${WIDTH} ${HEIGHT}`}
      aria-hidden="true"
    >
      <defs>
        <linearGradient id={`${id}-fill`} x1="0" x2="1" y1="0" y2="1">
          <stop offset="0" stopColor="var(--app-action)" stopOpacity="0.15" />
          <stop offset="1" stopColor="var(--app-action)" stopOpacity="0.55" />
        </linearGradient>
      </defs>
      {filled.map((on, index) => (
        <g key={index} className={`setup-funnel-layer${on ? " is-filled" : ""}`}>
          <polygon className="setup-funnel-open" points={layerPoints(index, filled.length)} />
          <polygon className="setup-funnel-fill" points={layerPoints(index, filled.length)} fill={`url(#${id}-fill)`} />
        </g>
      ))}
    </svg>
  );
}
