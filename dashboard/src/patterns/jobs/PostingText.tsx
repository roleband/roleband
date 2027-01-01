import type { Ref } from "react";
import { ownHeading } from "../../copy/vocab";
import { Content } from "../../ui/Content";
import { sectionBlocks, type DrawnSection, type Item } from "./sectionBlocks";

/** A posting's own words, in the sections and lists the employer gave them,
 *  or as one text where they came with none. Nothing where there are none:
 *  what to say then is the caller's. */
export function PostingText({ sections, fallback, className = "", listRef }: {
  sections?: DrawnSection[];
  fallback?: string | null;
  className?: string;
  /** The box the sections are drawn in. */
  listRef?: Ref<HTMLDivElement>;
}) {
  if (sections?.length) {
    return (
      <div className={`jd-sections${className}`} ref={listRef}>
        {sections.map((section, index) => (
          <section className={`jd-section jd-section-${section.key}`} key={`${section.key}-${index}`}>
            <h2>{ownHeading(section.key, section.title) ?? <Content text={section.title} />}</h2>
            {sectionBlocks(section).map((block, blockIndex) => {
              if (block.kind === "heading") return <h3 key={blockIndex}><Content text={block.text} /></h3>;
              if (block.kind === "list") return <Items key={blockIndex} items={block.items} />;
              return <p key={blockIndex}><Lines lines={block.lines} /></p>;
            })}
          </section>
        ))}
      </div>
    );
  }
  return fallback ? <div className={`jd jd-fallback${className}`}><Content text={fallback} /></div> : null;
}

/** A list as the employer nested it: the items of a list inside an item under it. */
function Items({ items }: { items: Item[] }) {
  return (
    <ul>
      {items.map((item, index) => (
        <li key={index}>
          <Lines lines={item.lines} />
          {item.items.length > 0 && <Items items={item.items} />}
        </li>
      ))}
    </ul>
  );
}

/** Lines the employer broke, kept apart inside one block. */
function Lines({ lines }: { lines: string[] }) {
  return lines.map((line, index) => (
    <span key={index}>
      {index > 0 && <br />}
      <Content text={line} />
    </span>
  ));
}
