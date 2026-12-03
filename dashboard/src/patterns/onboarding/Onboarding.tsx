import { Children, Fragment, useId, type CSSProperties, type ReactNode } from "react";
import { sharedOnboardSteps } from "../../copy/gen/shared";
import { Icon } from "../../ui";
import "./onboarding.css";

/** The steps as a line of progress: the steps before `current` are done, and
 *  a line runs from them to `current` with a mark at `at` along it. */
export interface OnboardingProgress {
  /** The share of the line behind the mark, from 0 to 1. */
  at: number;
  /** What travels along the line. */
  mark: ReactNode;
  /** Names the line for assistive technology. */
  label: string;
  /** The work behind it has gone quiet: the mark rests and nothing moves. */
  quiet?: boolean;
  /** One line under the steps on where things stand, read out as it changes. */
  status: ReactNode;
}

/* Onboarding: what a feature shows before it is set up, the app's one way to
   introduce a feature. It is a pattern of its own, apart from the working
   screens: a headline at its own size, one line, one picture, at most three
   steps on one line, one action at a time with its live state, and one line
   on cost and privacy. The picture shows the shape of the result, never a
   sample of its content. While a step is under way elsewhere, the steps become
   a line of progress as wide as the picture, with one status line under it.
   Once the feature is set up the working screen takes its place; the two are
   never on screen together. */
export function Onboarding({ headline, line, picture, steps, current, progress, children, footnote, className }: {
  headline: ReactNode;
  line: ReactNode;
  picture?: ReactNode;
  /** At most three, in order. */
  steps: readonly ReactNode[];
  /** The index of the step the person is on, or the one the progress line leads to. */
  current: number;
  progress?: OnboardingProgress;
  /** The action, with its live state. */
  children?: ReactNode;
  footnote?: ReactNode;
  /** Names the screen for its own styles, such as the picture's width the
   *  progress line takes (`--onboard-picture-width`). */
  className?: string;
}) {
  const headingId = useId();
  return (
    <section className={`onboard${className ? ` ${className}` : ""}`} aria-labelledby={headingId}>
      <header className="onboard-head">
        <h2 id={headingId} className="onboard-headline">{headline}</h2>
        <p className="onboard-line">{line}</p>
      </header>
      {picture}
      {progress ? (
        <div className={`onboard-progress${progress.quiet ? " is-quiet" : ""}`}>
          <ol className="onboard-steps is-progress" aria-label={sharedOnboardSteps()}>
            {steps.map((step, i) => (
              <Fragment key={i}>
                {i === current && (
                  <li
                    className="onboard-track"
                    role="img"
                    aria-label={progress.label}
                    style={{ "--onboard-at": Math.min(Math.max(progress.at, 0), 1) } as CSSProperties}
                  >
                    <i className="onboard-track-fill" />
                    <span className="onboard-track-run">
                      <span className="onboard-track-mark">{progress.mark}</span>
                    </span>
                  </li>
                )}
                <li className={i < current ? "is-done" : undefined}>
                  <span className="onboard-step-mark" aria-hidden="true">
                    {i < current ? <Icon name="check" size={13} /> : i + 1}
                  </span>
                  {step}
                </li>
              </Fragment>
            ))}
          </ol>
          <p className="onboard-status" role="status">{progress.status}</p>
        </div>
      ) : (
        <ol className="onboard-steps" aria-label={sharedOnboardSteps()}>
          {steps.map((step, i) => (
            <li
              key={i}
              aria-current={i === current ? "step" : undefined}
              className={i < current ? "is-done" : undefined}
            >
              <span className="onboard-step-mark" aria-hidden="true">{i + 1}</span>
              {step}
            </li>
          ))}
        </ol>
      )}
      {Children.toArray(children).length > 0 && <div className="onboard-action">{children}</div>}
      {footnote && <p className="onboard-footnote">{footnote}</p>}
    </section>
  );
}
