import "./SetupCompanies.css";
import { useEffect, useRef, useState } from "react";
import { Button, CompanyIcon, Icon } from "../../ui";
import type { CompanyDiscoveryCompany } from "../../api";
import { list as copyList } from "../../copy/format";
import { commonTryAgain } from "../../copy/gen/common";
import type { NamedCompany, SetupCompaniesProps } from "../../routing/setupMode";
import { CompaniesDataProvider, useCompanies, useCompanyDirectory, type WriteFailure } from "./CompaniesData";
import { FollowConfirmDialog } from "./CuratedList";
import { aboutCount, directoryHitCompany, listedCompanies } from "./companiesModel";
import { awaitingConsent } from "./followCopy";
import {
  companiesSetupAndMore,
  companiesSetupBack,
  companiesSetupChoiceAria,
  companiesSetupEveryListed,
  companiesSetupEveryListedDetail,
  companiesSetupEverything,
  companiesSetupEverythingDetail,
  companiesSetupFollowedNow,
  companiesSetupLater,
  companiesSetupLoadFailed,
  companiesSetupNamed,
  companiesSetupStart,
  companiesSetupWellKnown,
  companiesSetupWellKnownDetail,
} from "../../copy/gen/companies";

/* First-run setup's last step: which companies the radar scans.

   A fresh install follows the curated list, and keeping what it follows is
   the default answer. The step names what is followed, not the list itself:
   an install that left setup and came back may follow fewer or more.
   The two wider answers are the Settings register's own bulk follows: Follow
   all, and for "Plus other companies" Follow all together with the set of other
   companies, asked as ONE question. They go through the register's
   confirmation, because for a company whose site limits collection the
   dialog's words ARE the consent the server records (followCopy.ts). Setup
   goes on only once that question is answered yes; a cancel leaves the person
   on this step with nothing followed.

   The companies the person named to their assistant are not asked again:
   the step names them, and Start follows each one the set did not already
   follow, after the set's question, asking first, one at a time, about each
   whose site needs the person's agreement. A no to one of those leaves it
   unfollowed and goes on. Setup goes on only once every follow has saved: a
   failed one is said here and the step stays, and Start again follows what
   is still unfollowed. With names to follow, Start waits for the register.
 */

type Choice = "curated" | "listed" | "everything";
const CHOICES: readonly string[] = ["curated", "listed", "everything"] satisfies Choice[];

/** How many names stand for the followed companies before "and N more". */
const NAMES_SHOWN = 10;

/** A named company as the register knows it, or as the assistant found it
 *  when the register does not list it. */
function namedRow(company: NamedCompany, known: readonly CompanyDiscoveryCompany[]): CompanyDiscoveryCompany {
  const row = known.find((one) => one.slug === company.slug);
  if (row) return row;
  return {
    ...directoryHitCompany({ slug: company.slug, display: company.name, tracked: false, enabled: false }),
    wall: company.walled ? "robots" : null,
    directed: company.directed,
  };
}

function SetupCompaniesBody({ footClassName, saving, onBack, onStart, keptChoice, onChoice, named = [] }: SetupCompaniesProps) {
  const { resource, listAction, requestListAction, requestEverything, toggleCompany, writing, failures } = useCompanies();
  const { status } = useCompanyDirectory();
  const [chosen, setChosen] = useState<Choice>(() => (keptChoice && CHOICES.includes(keptChoice) ? keptChoice as Choice : "curated"));
  // Which question is open: the set's, or one named company's agreement.
  const [asking, setAsking] = useState<"set" | "named" | null>(null);
  // The named companies still to ask about, in the order named.
  const toAsk = useRef<CompanyDiscoveryCompany[]>([]);
  // The failures already reported when Start was pressed. Every write clears
  // its subject's failure as it starts and reports a new one if it fails, so
  // any failure not in this set came from this Start: one that lands while a
  // later question is open, and a retried follow that fails again, included.
  const before = useRef<ReadonlySet<WriteFailure>>(new Set());
  // Every question answered: setup goes on once the writes it started have saved.
  const [finishing, setFinishing] = useState(false);
  const [failed, setFailed] = useState<string[]>([]);

  const state = resource.data ?? null;
  const followed = state?.companies.filter((company) => company.enabled) ?? [];
  const listedCount = listedCompanies(state).length;
  const directorySize = status && !status.following ? status.size : 0;
  // A kept choice the install no longer offers falls back to the default.
  const choice: Choice = (chosen === "listed" && listedCount === 0) || (chosen === "everything" && directorySize === 0) ? "curated" : chosen;

  const followedSlugs = new Set(followed.map((company) => company.slug));
  const namedRows = state ? named.map((company) => namedRow(company, state.companies)) : [];
  const unfollowedNamed = namedRows.filter((company) => !followedSlugs.has(company.slug));

  const askNext = () => {
    const next = toAsk.current.shift();
    if (!next) {
      setAsking(null);
      setFinishing(true);
      return;
    }
    setAsking("named");
    toggleCompany(next);
  };

  useEffect(() => {
    if (!finishing || writing) return;
    const fresh = failures.filter((failure) => !before.current.has(failure));
    setFinishing(false);
    if (fresh.length > 0) {
      setFailed(fresh.map((failure) => failure.text));
      return;
    }
    void onStart();
  }, [finishing, writing, failures, onStart]);

  // Those that need no agreement are followed at once; each that does is
  // asked about in turn, and Start goes on once the last is answered and
  // saved. `covered` are the companies the set's yes follows already.
  const followNamed = (covered: ReadonlySet<string> = new Set()) => {
    const left = unfollowedNamed.filter((company) => !covered.has(company.slug));
    const waiting = awaitingConsent(left);
    for (const company of left) if (!waiting.includes(company)) toggleCompany(company);
    toAsk.current = waiting;
    askNext();
  };

  const start = () => {
    setFailed([]);
    before.current = new Set(failures);
    if (choice === "everything") {
      setAsking("set");
      requestEverything();
      return;
    }
    if (choice === "listed" && listAction === "follow-all") {
      setAsking("set");
      requestListAction();
      return;
    }
    followNamed();
  };

  const answered = (yes: boolean) => {
    if (asking === "named") {
      askNext();
      return;
    }
    setAsking(null);
    if (yes) followNamed(new Set(listedCompanies(state).filter((company) => !followedSlugs.has(company.slug)).map((company) => company.slug)));
  };

  const options: { id: Choice; label: string; detail: string | null; available: boolean }[] = [
    {
      id: "curated",
      label: companiesSetupWellKnown(),
      detail: followed.length > 0 ? companiesSetupWellKnownDetail({ count: followed.length }) : null,
      available: true,
    },
    {
      id: "listed",
      label: companiesSetupEveryListed(),
      detail: listedCount > 0 ? companiesSetupEveryListedDetail({ count: listedCount }) : null,
      available: listedCount > 0,
    },
    {
      id: "everything",
      label: companiesSetupEverything(),
      detail: directorySize > 0 ? companiesSetupEverythingDetail({ about: aboutCount(directorySize) }) : null,
      available: directorySize > 0,
    },
  ];

  return (
    <div className="setup-companies">
      {followed.length > 0 && (
        <div>
          <p className="setup-companies-label">{companiesSetupFollowedNow()}</p>
          <ul className="setup-companies-names">
            {followed.slice(0, NAMES_SHOWN).map((company) => (
              <li key={company.slug} data-selection="content">
                <CompanyIcon slug={company.slug} display={company.display} size={16} />
                {company.display}
              </li>
            ))}
            {followed.length > NAMES_SHOWN && (
              <li className="setup-companies-more">{companiesSetupAndMore({ count: followed.length - NAMES_SHOWN })}</li>
            )}
          </ul>
        </div>
      )}
      {unfollowedNamed.length > 0 && (
        <p className="setup-companies-named" data-selection="content">
          {companiesSetupNamed({ names: copyList(unfollowedNamed.map((company) => company.display)) })}
        </p>
      )}
      {resource.error && !state && (
        <p className="setup-companies-note" role="status">
          {companiesSetupLoadFailed()}
          {named.length > 0 && <Button variant="link" onClick={resource.retry}>{commonTryAgain()}</Button>}
        </p>
      )}
      {failed.map((text) => <p key={text} className="setup-companies-note" role="alert">{text}</p>)}

      <fieldset className="setup-companies-choice">
        <legend className="sr-only">{companiesSetupChoiceAria()}</legend>
        <div className="select-card-grid walk-cards">
          {options.filter((option) => option.available).map((option) => (
            <label className="select-card" key={option.id}>
              <input
                type="radio"
                name="setup-companies"
                checked={choice === option.id}
                onChange={() => {
                  setChosen(option.id);
                  onChoice?.(option.id);
                }}
              />
              <span className="select-card-label">{option.label}</span>
              {option.detail && <small>{option.detail}</small>}
            </label>
          ))}
        </div>
      </fieldset>

      <p className="setup-companies-note">
        <Icon name="gear" size={14} />
        {companiesSetupLater()}
      </p>

      <footer className={footClassName}>
        <Button variant="ghost" onClick={onBack}>{companiesSetupBack()}</Button>
        <Button
          variant="primary"
          onClick={start}
          disabled={saving || asking !== null || finishing || (named.length > 0 && !state)}
        >
          {companiesSetupStart({ choice: saving || finishing ? "yes" : "no" })}
        </Button>
      </footer>
      <FollowConfirmDialog onAnswered={answered} />
    </div>
  );
}

export function SetupCompanies(props: SetupCompaniesProps) {
  return (
    <CompaniesDataProvider>
      <SetupCompaniesBody {...props} />
    </CompaniesDataProvider>
  );
}
