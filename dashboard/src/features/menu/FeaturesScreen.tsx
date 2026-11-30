import { useEffect, useState } from "react";
import { shellNavFeatures } from "../../copy/gen/shell";
import { commonUndo } from "../../copy/gen/common";
import {
  featuresAboutCompanies,
  featuresAboutDuplicates,
  featuresAboutInsights,
  featuresAboutNotifications,
  featuresAboutPipeline,
  featuresAboutProfile,
  featuresAboutRadar,
  featuresAboutSettings,
  featuresAboutTheme,
  featuresAboutTopPicks,
  featuresArrange,
  featuresArrangeDone,
  featuresArrangeIntro,
  featuresInMenu,
  featuresIntro,
  featuresNew,
  featuresOpen,
  featuresOpenPlace,
  featuresRestore,
  featuresRestored,
  featuresSaveFailed,
  featuresSectionResearch,
  featuresSectionUpkeep,
  featuresSectionWork,
  featuresSectionYou,
  featuresTheme,
  featuresThemeDark,
  featuresThemeLight,
} from "../../copy/gen/features";
import { MENU, entryIcon, entryLabel, type FeatureSection, type MenuEntry } from "../../navigation";
import { PageHeader } from "../../patterns/PageHeader";
import { listed, markNewOpened, newTagged } from "../../hooks/sideBar";
import { markNewSeen, restoreDefaultMenu, setListed } from "./menuChoices";
import { onArrangeSaveFailed, setArranging, useArranging } from "../../hooks/menuArrange";
import { useViewChoices, useViewChoicesAnswered } from "../../hooks/viewChoices";
import { chooseTheme, useChosenTheme, type Theme } from "../../hooks/theme";
import { Badge, Button, Icon, RouterLink, Segmented, Switch, useToast } from "../../ui";
import { Miniature } from "./Miniature";
import "./features.css";

/* Features: every place the side bar can list, each with a switch, grouped
 * by what it is for. Off means off the side bar only: the place still opens
 * from its row here, from the palette and from every link to it. The page
 * also opens the side bar's arrange mode and puts back the default menu. */

const MAC = typeof navigator !== "undefined" && /Mac|iPhone|iPad/.test(navigator.platform || navigator.userAgent);

const SECTIONS: { id: FeatureSection; title: () => string }[] = [
  { id: "work", title: featuresSectionWork },
  { id: "research", title: featuresSectionResearch },
  { id: "upkeep", title: featuresSectionUpkeep },
  { id: "you", title: featuresSectionYou },
];

/** What each place gives: the outcome first, then what is inside. */
const ABOUT: Record<string, () => string> = {
  radar: featuresAboutRadar,
  "top-picks": featuresAboutTopPicks,
  pipeline: featuresAboutPipeline,
  insights: featuresAboutInsights,
  companies: featuresAboutCompanies,
  duplicates: featuresAboutDuplicates,
  notifications: featuresAboutNotifications,
  profile: featuresAboutProfile,
  settings: featuresAboutSettings,
  theme: featuresAboutTheme,
};

export function FeaturesScreen() {
  const choices = useViewChoices();
  const answered = useViewChoicesAnswered();
  const arranging = useArranging();
  const theme = useChosenTheme();
  const { toast } = useToast();
  const [failed, setFailed] = useState(false);
  const tagged = newTagged(choices);

  // Opening the page is seeing every New tag on it: the side bar's dot goes.
  useEffect(() => {
    if (answered) markNewSeen();
  }, [answered]);

  // The mode belongs to this page, where its Done is.
  useEffect(() => () => setArranging(false), []);

  // A move is made in the side bar, away from this page's foot: one that was
  // not saved is said where the person is looking.
  useEffect(
    () => onArrangeSaveFailed(() => toast({ key: "features-order", tone: "error", text: featuresSaveFailed() })),
    [toast],
  );

  const saved = async (save: Promise<boolean>) => {
    setFailed(false);
    if (!(await save)) setFailed(true);
  };

  const restore = async () => {
    setFailed(false);
    const { saved: done, undo } = await restoreDefaultMenu();
    // The page shows the default menu whether or not every part of it was
    // saved, so the way back is offered either way.
    if (!done) setFailed(true);
    toast({ key: "features", text: featuresRestored(), action: { label: commonUndo(), onClick: () => void saved(undo()) } });
  };

  const row = (entry: MenuEntry) => {
    const name = entryLabel(entry);
    return (
      <div className="feat-lane" key={entry.id} data-entry={entry.id}>
        <Miniature id={entry.id} />
        <div className="feat-copy">
          <h3 className="feat-name">
            <Icon name={entryIcon(entry)} size={18} />
            {name}
            {tagged.has(entry.id) && <Badge tone="accent" variant="tint" size="sm" className="feat-new">{featuresNew()}</Badge>}
          </h3>
          {ABOUT[entry.id] && <p className="feat-about">{ABOUT[entry.id]()}</p>}
          {entry.path ? (
            <p className="feat-open">
              <RouterLink
                variant="link"
                className="feat-open-link"
                to={entry.path}
                aria-label={featuresOpenPlace({ name })}
                onClick={() => markNewOpened(entry.id)}
              >
                {featuresOpen()}
                <Icon name="arrowRight" size={14} />
              </RouterLink>
            </p>
          ) : (
            <Segmented<Theme>
              className="feat-theme"
              label={featuresTheme()}
              value={theme}
              onChange={chooseTheme}
              options={[
                { value: "light", label: featuresThemeLight() },
                { value: "dark", label: featuresThemeDark() },
              ]}
            />
          )}
        </div>
        <Switch
          className="feat-switch"
          checked={listed(entry, choices)}
          label={featuresInMenu({ name })}
          onChange={(shown) => {
            markNewOpened(entry.id);
            void saved(setListed(entry, shown));
          }}
        />
      </div>
    );
  };

  return (
    <main className="main features-screen" data-design-system="app">
      <PageHeader title={shellNavFeatures()}
        meta={<p>{arranging ? featuresArrangeIntro() : featuresIntro({ platform: MAC ? "mac" : "other" })}</p>}
        actions={arranging ? (
          <Button variant="primary" size="md" onClick={() => setArranging(false)}>
            <Icon name="check" size={16} />
            {featuresArrangeDone()}
          </Button>
        ) : (
          <Button variant="ghost" size="md" onClick={() => setArranging(true)}>
            <Icon name="grip" size={16} />
            {featuresArrange()}
          </Button>
        )}
      />

      {SECTIONS.map((section) => {
        const entries = MENU.filter((entry) => entry.section === section.id);
        if (entries.length === 0) return null;
        const head = `features-${section.id}`;
        return (
          <section key={section.id} className="feat-group" aria-labelledby={head}>
            <div className="feat-group-head"><h2 className="eyebrow" id={head}>{section.title()}</h2></div>
            <div className="panel feat-panel">{entries.map(row)}</div>
          </section>
        );
      })}

      <div className="feat-foot">
        {failed && <p className="feat-failed" role="alert">{featuresSaveFailed()}</p>}
        <Button variant="link" onClick={() => void restore()}>{featuresRestore()}</Button>
      </div>
    </main>
  );
}
