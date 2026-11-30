import type { ReactNode } from "react";
import { Icon } from "../../ui/Icon";

/* A small drawing of each screen, built from the same few marks: a bar (`i`),
 * a stronger bar (`k`), the action colour (`a`), two data colours (`g`, `b`),
 * a square (`o`), a dot (`c`), a capsule (`cap`) and a box. No text in it, so
 * there is nothing to translate, and both themes paint it from tokens. A
 * feature with no drawing yet shows an empty frame. */

const DRAWINGS: Partial<Record<string, () => ReactNode>> = {
  radar: () => (
    <>
      <span className="col" style={{ width: "4.6em" }}>
        <i className="k w3" /><i className="w4" /><i className="w3" /><i className="w4" /><i className="w2" /><i className="w3" />
      </span>
      <span className="rows grow">
        <span className="row"><i className="o a" /><i className="k w7" /><span className="grow" /><i className="g w3" /></span>
        <span className="row"><i className="o" /><i className="k w5" /><span className="grow" /><i className="g w2" /></span>
        <span className="row"><i className="o" /><i className="k w8" /><span className="grow" /><i className="g w3" /></span>
        <span className="row"><i className="o" /><i className="k w6" /><span className="grow" /><i className="g w2" /></span>
        <span className="row"><i className="o" /><i className="k w7" /><span className="grow" /><i className="g w3" /></span>
      </span>
    </>
  ),
  "top-picks": () => (
    <>
      <span className="col faint" style={{ width: "5.6em", gap: "0.62em", justifyContent: "center" }}>
        <span className="row"><i className="t" /><i className="w4" /></span>
        <span className="row"><i className="t" /><i className="w3" /></span>
        <span className="row"><i className="t" /><i className="w4" /></span>
        <span className="row"><i className="t" /><i className="w2" /></span>
        <span className="row"><i className="t" /><i className="w4" /></span>
        <span className="row"><i className="t" /><i className="w3" /></span>
        <span className="row"><i className="t" /><i className="w4" /></span>
      </span>
      <span className="col spark" style={{ justifyContent: "center" }}><Icon name="sparkle" size={19} /></span>
      <span className="col grow" style={{ justifyContent: "center", gap: "0.7em" }}>
        <span className="box col" data-chosen="" style={{ gap: "0.55em" }}>
          <span className="row"><i className="o a" /><i className="k w6" /><span className="grow" /><i className="g w2" /></span>
          <span className="row"><i className="c g" /><i className="w7" /></span>
          <span className="row"><i className="c g" /><i className="w5" /></span>
        </span>
        <span className="box col" style={{ gap: "0.55em" }}>
          <span className="row"><i className="o" /><i className="k w5" /><span className="grow" /><i className="g w2" /></span>
          <span className="row"><i className="c g" /><i className="w6" /></span>
        </span>
      </span>
    </>
  ),
  pipeline: () => (
    <>
      <span className="col grow stage">
        <span className="row"><i className="k w3" /><span className="grow" /><i className="c" /></span>
        <span className="box col card"><span className="row"><i className="t" /><i className="k w3" /></span><i className="w4" /></span>
        <span className="box col card"><span className="row"><i className="t" /><i className="k w4" /></span><i className="w3" /></span>
        <span className="box col card"><span className="row"><i className="t" /><i className="k w3" /></span><i className="w4" /></span>
      </span>
      <span className="col grow stage">
        <span className="row"><i className="k w4" /><span className="grow" /><i className="c" /></span>
        <span className="box col card" data-chosen=""><span className="row"><i className="t a" /><i className="k w3" /></span><i className="cap a w4 slim" /></span>
        <span className="box col card"><span className="row"><i className="t" /><i className="k w4" /></span><i className="w3" /></span>
      </span>
      <span className="col grow stage">
        <span className="row"><i className="k w3" /><span className="grow" /><i className="c g" /></span>
        <span className="box col card"><span className="row"><i className="t" /><i className="k w3" /></span><i className="g w4" /></span>
      </span>
    </>
  ),
  insights: () => (
    <span className="col grow">
      <span className="row"><i className="cap ink w4" /><i className="cap w3" /><i className="cap w4" /><i className="cap w3" /></span>
      <span className="bars grow">
        {[38, 52, 44, 66, 58, 80, 96, 72].map((height, at) => (
          <i key={at} className={at === 6 ? "a" : undefined} style={{ height: `${height}%` }} />
        ))}
      </span>
    </span>
  ),
  companies: () => (
    <>
      <span className="col" style={{ width: "6.4em", gap: "0.5em" }}>
        <span className="row"><i className="o" /><i className="k w3" /></span>
        <span className="row box" data-chosen=""><i className="o a" /><i className="k w4" /></span>
        <span className="row"><i className="o" /><i className="k w3" /></span>
        <span className="row"><i className="o" /><i className="k w4" /></span>
        <span className="row"><i className="o" /><i className="k w2" /></span>
      </span>
      <span className="col grow">
        <span className="row"><i className="o a mark" /><span className="col" style={{ gap: "0.5em" }}><i className="k w6" /><i className="w4" /></span></span>
        <span className="row">
          <span className="box col grow" style={{ gap: "0.5em" }}><i className="w3" /><i className="k w2" /></span>
          <span className="box col grow" style={{ gap: "0.5em" }}><i className="w3" /><i className="g w3" /></span>
        </span>
        <i className="b" style={{ width: "78%" }} />
        <i className="b" style={{ width: "54%" }} />
        <i className="b" style={{ width: "66%" }} />
      </span>
    </>
  ),
  duplicates: () => (
    <span className="col grow">
      <span className="row grow pair">
        <span className="box col grow" style={{ gap: "0.55em" }}>
          <span className="row"><i className="o" /><i className="k w4" /></span><i className="w6" /><i className="w5" /><i className="g w3" />
        </span>
        <span className="col joint"><i className="c a link" /></span>
        <span className="box col grow" style={{ gap: "0.55em" }}>
          <span className="row"><i className="o" /><i className="k w4" /></span><i className="w6" /><i className="w4" /><i className="g w3" />
        </span>
      </span>
      <span className="row" style={{ justifyContent: "center" }}><i className="cap ink w5" /><i className="cap w5" /><i className="cap w5" /></span>
    </span>
  ),
  notifications: () => (
    <span className="rows grow">
      <span className="row"><i className="c a" /><span className="col grow" style={{ gap: "0.5em" }}><i className="k w10" /><i className="w7" /></span><i className="w2" /></span>
      <span className="row"><i className="c a" /><span className="col grow" style={{ gap: "0.5em" }}><i className="k w8" /><i className="w9" /></span><i className="w2" /></span>
      <span className="row"><i className="c" /><span className="col grow" style={{ gap: "0.5em" }}><i className="w9" /><i className="w6" /></span><i className="w2" /></span>
      <span className="row"><i className="c" /><span className="col grow" style={{ gap: "0.5em" }}><i className="w7" /><i className="w8" /></span><i className="w2" /></span>
    </span>
  ),
  profile: () => (
    <>
      <span className="col person">
        <span className="ava"><Icon name="person" size={21} /></span>
        <i className="k w4" /><i className="w3" />
      </span>
      <span className="col grow facets">
        <span className="col" style={{ gap: "0.5em" }}>
          <i className="w3" />
          <span className="row"><i className="cap ink w5" /><i className="cap w4" /><i className="cap w3" /></span>
        </span>
        <span className="col" style={{ gap: "0.5em" }}>
          <i className="w4" />
          <span className="row" style={{ gap: "0.3em" }}><i className="cap w2" /><i className="cap ink w2" /><i className="cap ink w2" /><i className="cap w2" /><i className="cap w2" /></span>
        </span>
        <span className="col" style={{ gap: "0.6em" }}>
          <i className="w3" />
          <span className="row" style={{ gap: 0 }}><i className="a" style={{ width: "58%" }} /><i className="c a knob" /><i className="grow" /></span>
        </span>
      </span>
    </>
  ),
  settings: () => (
    <span className="col grow">
      <span className="row"><i className="cap ink w4" /><i className="cap w2" /><i className="cap w4" /><i className="cap w3" /><i className="cap w3" /></span>
      <span className="box rows grow toggles">
        <span className="row"><i className="sw" /><i className="k w7" /></span>
        <span className="row"><i className="sw sw-out" /><i className="k w5" /></span>
        <span className="row"><i className="sw" /><i className="k w8" /></span>
      </span>
    </span>
  ),
  theme: () => (
    <>
      <span className="day"><i className="k w6" /><i className="w8" /><i className="w5" /><i className="a w4 foot" /></span>
      <span className="night"><i className="k w6" /><i className="w8" /><i className="w5" /><i className="a w4 foot" /></span>
    </>
  ),
};

export function Miniature({ id }: { id: string }) {
  const draw = DRAWINGS[id];
  return (
    <span className={`mini${draw ? "" : " blank"}${id === "theme" ? " split" : ""}`} aria-hidden="true">
      {draw?.()}
    </span>
  );
}
