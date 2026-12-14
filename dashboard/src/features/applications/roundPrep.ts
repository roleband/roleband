import type { Job, JobDetail } from "../../api";
import {
  applicationsPrepCompany,
  applicationsPrepPay,
  applicationsPrepSkill,
} from "../../copy/gen/applications";
import { skillName } from "../../copy/vocab";
import { companyName } from "../../format";
import { payShown } from "../../payShown";

/** One thing to prepare for a round. `key` is what a round stores once it is
 *  ticked (`PrepKey` in `backend/tracker/agents/pursuits.py`): `skill:<slug>`,
 *  `pay` or `company`. */
export interface PrepItem {
  key: string;
  text: string;
  /** Where the item is read up on, when it is a page of the app. */
  to?: string;
}

/** The skills a round asks to prepare: the posting's core and important ones,
 *  the most important first. */
const SKILLS = 5;
const ASKED = new Set(["core", "important"]);

/** A round's preparation checklist, from what the radar knows of the role:
 *  the skills its posting asks for most, its comp band at the posting's level
 *  and place, and its company's profile. Built from the posting the page has
 *  read, so a role whose detail is not in yet lists the company alone. */
export function prepChecklist(job: Job | JobDetail): PrepItem[] {
  const skills = "requirements" in job && job.requirements ? job.requirements.skills : [];
  const items: PrepItem[] = [...skills]
    .filter((skill) => ASKED.has(skill.importance_band))
    .sort((a, b) => b.importance_score - a.importance_score)
    .filter((skill, index, all) => all.findIndex((one) => one.slug === skill.slug) === index)
    .slice(0, SKILLS)
    .map((skill) => ({ key: `skill:${skill.slug}`, text: applicationsPrepSkill({ skill: skillName(skill.slug) }) }));
  const pay = payShown(job);
  if (pay.text !== "—" && !pay.notCovered) items.push({ key: "pay", text: applicationsPrepPay({ band: pay.text }) });
  items.push({
    key: "company",
    text: applicationsPrepCompany({ company: companyName(job.company) }),
    to: `/company/${encodeURIComponent(job.company)}`,
  });
  return items;
}

/** The checklist as one round shows it: every item the role offers now, then
 *  any skill the round ticked that the posting no longer asks for, so a skill
 *  prepared is never lost from view. */
export function roundChecklist(items: readonly PrepItem[], prepared: readonly string[]): (PrepItem & { done: boolean })[] {
  const offered = new Set(items.map((item) => item.key));
  return [
    ...items.map((item) => ({ ...item, done: prepared.includes(item.key) })),
    ...prepared.filter((key) => !offered.has(key)).flatMap((key) => {
      const text = keptText(key);
      return text ? [{ key, text, done: true }] : [];
    }),
  ];
}

/** The words of a ticked skill the posting no longer asks for, named from its
 *  slug. A comp band the role no longer shows has no figure to say. */
function keptText(key: string): string | null {
  return key.startsWith("skill:") ? applicationsPrepSkill({ skill: skillName(key.slice("skill:".length)) }) : null;
}
