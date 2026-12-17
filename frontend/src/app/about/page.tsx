import { AlertTriangle, ArrowRight, BarChart3, Brain, Globe, Percent, Scale, ShieldCheck, TrendingUp } from "lucide-react";
import type { Metadata } from "next";
import type { ReactNode } from "react";

import { Card, LinkButton, PageHeader } from "@/components/ui";

export const metadata: Metadata = { title: "How it works" };

function Section({ icon, title, children }: { icon: ReactNode; title: string; children: ReactNode }) {
  return (
    <Card className="p-5 sm:p-6">
      <div className="flex items-start gap-4">
        <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-accent/12 text-accent">{icon}</span>
        <div className="min-w-0 flex-1 space-y-2 text-sm leading-relaxed text-text-2">
          <h2 className="text-base font-semibold text-text">{title}</h2>
          {children}
        </div>
      </div>
    </Card>
  );
}

function Example({ rows, result, tone }: { rows: [string, string][]; result: string; tone: "good" | "bad" }) {
  return (
    <div className="rounded-xl bg-surface-2 p-3">
      <dl className="tabular space-y-1">
        {rows.map(([k, v]) => (
          <div key={k} className="flex justify-between gap-3">
            <dt>{k}</dt>
            <dd className="text-text">{v}</dd>
          </div>
        ))}
      </dl>
      <p className={`mt-2 border-t border-border pt-2 font-medium ${tone === "good" ? "text-good-text" : "text-critical"}`}>{result}</p>
    </div>
  );
}

export default function AboutPage() {
  return (
    <div className="mx-auto max-w-3xl space-y-6">
      <PageHeader
        title="How SpinEdge works"
        description="Why picking winners isn't enough, what a value bet is, and how SpinEdge earns (or loses) your trust."
      />

      <Section icon={<Percent className="h-5 w-5" aria-hidden />} title="1. Odds are a probability in disguise">
        <p>
          Decimal odds tell you the bookmaker&apos;s view of the chance: <strong className="text-text">implied chance = 1 ÷ odds</strong>.
          Odds of 2.00 mean 50%; 1.40 means 71%; 3.00 means 33%.
        </p>
      </Section>

      <Section icon={<Scale className="h-5 w-5" aria-hidden />} title="2. The bookmaker's margin">
        <p>
          An example price for a WTT match: 1.75 vs 2.09. That&apos;s 57.1% + 47.8% = 104.9%. The extra 4.9% is the margin: both
          players are priced slightly worse than their real chances, so the bookmaker profits whoever wins. SpinEdge removes the
          margin before comparing, so &ldquo;market&rdquo; chances always add up to 100%.
        </p>
      </Section>

      <Section icon={<AlertTriangle className="h-5 w-5" aria-hidden />} title="3. Why backing favourites loses money">
        <p>A favourite who really wins 70% of the time, offered at 1.40 (implying 71%). Bet 10 on each of 100 such matches:</p>
        <Example
          rows={[
            ["70 wins × 4 profit", "+280"],
            ["30 losses × 10", "−300"],
          ]}
          result="−20, despite winning 70% of bets"
          tone="bad"
        />
        <p>Winning often isn&apos;t the goal. Being paid more than the risk deserves is.</p>
      </Section>

      <Section icon={<TrendingUp className="h-5 w-5" aria-hidden />} title="4. Value: when the price is wrong">
        <p>
          A bet has value when the <strong className="text-text">real chance × the odds is above 1</strong>. If a player really wins
          60% and is offered at 2.00 (implying 50%), 0.60 × 2.00 = 1.20: an expected return of +20% over many such bets.
        </p>
        <Example
          rows={[
            ["60 wins × 10 profit", "+600"],
            ["40 losses × 10", "−400"],
          ]}
          result="+200, while losing 40% of bets"
          tone="good"
        />
        <p>
          SpinEdge flags a <strong className="text-text">value spot</strong> when it rates a player at least 3 points above the
          market (margin removed) and the best available price still has a positive expected return.
        </p>
      </Section>

      <Section icon={<Brain className="h-5 w-5" aria-hidden />} title="5. Where SpinEdge's chances come from">
        <p>
          A machine-learning model, trained on past WTT men&apos;s singles results, combines everything known before the first
          serve: both players&apos; ratings, recent form over
          5, 10 and 20 matches, sets won, matches already played that day, rest, head-to-head and the opening odds. Its outputs are
          calibrated, so a stated 60% should win about 60% of the time.
        </p>
        <p>
          When the model hasn&apos;t seen enough results yet (for example a player new to the tour), SpinEdge shows a{" "}
          <strong className="text-text">rating estimate</strong> instead, labels it, and doesn&apos;t flag value on it.
        </p>
      </Section>

      <Section icon={<Globe className="h-5 w-5" aria-hidden />} title="6. AI analysis and web research">
        <p>
          For any match you can run an AI analysis (Google Gemini). It reads the odds and line movement, both players&apos; last 10
          matches and their meetings, and for upcoming live matches it first searches the web for news (injuries, withdrawals,
          schedule changes, world ranking) and cites its sources.
        </p>
        <p>
          It must not invent anything, it&apos;s labelled AI-generated, and it never changes SpinEdge&apos;s number. Coverage of
          early rounds and qualifying is thin, and betting-tip sites are ignored. Treat web findings as leads to check, not facts.
        </p>
      </Section>

      <Section icon={<ShieldCheck className="h-5 w-5" aria-hidden />} title="7. Proof, not promises">
        <p>
          Every live prediction is logged before its match and frozen at the start. The track record then shows how often the
          favourite won, whether the percentages come true, and what happened to every flagged bet: profit, ROI with its
          uncertainty range, and whether SpinEdge beat the closing price. Beating the closing price consistently is the most
          reliable early sign of a real edge.
        </p>
        <p>
          If the record shows SpinEdge isn&apos;t beating the market, the honest conclusion is that its value flags aren&apos;t worth
          following, and the record will say so.
        </p>
      </Section>

      <Section icon={<BarChart3 className="h-5 w-5" aria-hidden />} title="8. Data, privacy and risk">
        <p>
          Match data and odds come from licensed APIs or openly published datasets; SpinEdge doesn&apos;t scrape websites. SpinEdge covers WTT men&apos;s singles only; demo data
          is labelled &ldquo;not WTT&rdquo;. Tracked bets and follows are stored in your browser; there are no accounts.
        </p>
        <p>
          Sharp, unexplained line moves are flagged, even on the WTT tour: be extra careful with those matches, and with
          early rounds and qualifying, where markets are thinner. Gamble responsibly, only with money you can afford to lose. 18+.
        </p>
      </Section>

      <div className="flex justify-center pt-2">
        <LinkButton href="/matches?view=value" size="lg">
          See today&apos;s value spots <ArrowRight className="h-4 w-4" aria-hidden />
        </LinkButton>
      </div>
    </div>
  );
}
