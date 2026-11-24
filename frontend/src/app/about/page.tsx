import type { Metadata } from "next";

import { Card, CardBody, CardHeader } from "@/components/ui";

export const metadata: Metadata = { title: "Methodology" };

const SECTIONS: { title: string; body: string[] }[] = [
  {
    title: "What SpinEdge estimates",
    body: [
      "For every table tennis match, SpinEdge estimates the probability that each player wins and compares it with the bookmakers' odds once the bookmaker's margin is removed.",
      "These are probabilities, never certainties. A 70% favourite is expected to lose about 3 times in 10.",
    ],
  },
  {
    title: "Pre-match information only",
    body: [
      "Every input is computed from what was known before the match started: Elo ratings, recent form over the last 5, 10 and 20 matches, head-to-head record, matches already played that day, days of rest, the share of sets won, and the opening odds.",
      "Odds captured after the start are rejected at import, and automated tests check that changing or deleting future results never changes earlier predictions.",
    ],
  },
  {
    title: "The model",
    body: [
      "A gradient-boosted model (LightGBM) starts from the opening market's probability, or the Elo probability when there are no odds, and learns corrections from the other inputs. It is trained on both orientations of each match, so the two players' probabilities always add up to 100%.",
      "Its probabilities are calibrated (Platt scaling) on the most recent part of each training window, so a stated 60% should come true about 60% of the time.",
    ],
  },
  {
    title: "How it is tested",
    body: [
      "Walk-forward validation: each period is predicted by a model trained only on earlier matches, never with random splits. The track record shows those out-of-sample predictions against the outcomes, compared with Elo and with the opening and closing markets.",
      "The closing market is the toughest benchmark. Beating it consistently is rare, and the track record shows plainly whether the model does.",
    ],
  },
  {
    title: "The AI analyst view",
    body: [
      "On request, a large language model (Google Gemini or Anthropic Claude) writes a short analysis of a match: a summary, what the odds movement suggests, why the model and market might differ, key factors, risk flags and a confidence level.",
      "It may only use the data SpinEdge provides: no invented statistics, injuries or news. It can suggest an adjustment of at most 5 percentage points, but that adjustment is not applied to the displayed probability unless a backtest shows it improves accuracy and calibration.",
      "Analyses are AI-generated, are labelled as such, and can be wrong.",
    ],
  },
  {
    title: "Data and limits",
    body: [
      "Data is imported from files the operator is licensed to use; SpinEdge does not scrape websites. Some datasets are synthetic (simulated) for testing, and are labelled as such everywhere they appear.",
      "Past performance, simulated or real, does not predict future results.",
    ],
  },
];

export default function AboutPage() {
  return (
    <div className="mx-auto max-w-3xl space-y-5">
      <div>
        <h1 className="text-2xl font-semibold text-text">How SpinEdge works</h1>
        <p className="mt-1 text-sm text-text-2">The methodology behind the probabilities, in plain language.</p>
      </div>
      {SECTIONS.map((s) => (
        <Card key={s.title}>
          <CardHeader title={s.title} />
          <CardBody className="space-y-3 text-sm leading-relaxed text-text-2">
            {s.body.map((p, i) => (
              <p key={i}>{p}</p>
            ))}
          </CardBody>
        </Card>
      ))}
    </div>
  );
}
