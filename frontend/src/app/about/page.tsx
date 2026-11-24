import { ArrowRight, BarChart3, Brain, Eye, ShieldCheck, Sparkles, Star, Target, Trophy } from "lucide-react";
import type { Metadata } from "next";
import type { ReactNode } from "react";

import { Card, LinkButton, PageHeader } from "@/components/ui";

export const metadata: Metadata = { title: "How it works" };

function Section({ icon, title, children }: { icon: ReactNode; title: string; children: ReactNode }) {
  return (
    <Card className="p-5 sm:p-6">
      <div className="flex items-start gap-4">
        <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-accent/12 text-accent">{icon}</span>
        <div className="min-w-0 space-y-2 text-sm leading-relaxed text-text-2">
          <h2 className="text-base font-semibold text-text">{title}</h2>
          {children}
        </div>
      </div>
    </Card>
  );
}

export default function AboutPage() {
  return (
    <div className="mx-auto max-w-3xl space-y-6">
      <PageHeader
        title="How SpinEdge works"
        description="What the numbers mean, where they come from, and how your picks are scored."
      />

      <Section icon={<Target className="h-5 w-5" aria-hidden />} title="The game">
        <p>
          Pick who you think will win upcoming matches. Picks lock when a match starts. SpinEdge&apos;s own prediction is
          hidden until you pick, so it doesn&apos;t sway you. You can turn that off in your settings.
        </p>
        <ul className="space-y-1.5">
          <li className="flex gap-2">
            <Trophy className="mt-0.5 h-4 w-4 shrink-0 text-good" aria-hidden />
            <span>
              <strong className="font-medium text-text">10 points</strong> for every correct pick.
            </span>
          </li>
          <li className="flex gap-2">
            <Sparkles className="mt-0.5 h-4 w-4 shrink-0 text-ai" aria-hidden />
            <span>
              <strong className="font-medium text-text">20 points</strong> when you&apos;re right and SpinEdge wasn&apos;t: you
              backed the player it rated as the underdog.
            </span>
          </li>
          <li className="flex gap-2">
            <Star className="mt-0.5 h-4 w-4 shrink-0 text-warning" aria-hidden />
            <span>Cancelled matches don&apos;t count. Your picks, points and followed players stay on this device.</span>
          </li>
        </ul>
      </Section>

      <Section icon={<BarChart3 className="h-5 w-5" aria-hidden />} title="Ratings">
        <p>
          Every player has a rating, starting at 1,500. Beating someone moves your rating up and losing moves it down. Beating
          a much stronger player is worth more than beating a weaker one. Players with five or more results get a ranking
          position.
        </p>
      </Section>

      <Section icon={<Brain className="h-5 w-5" aria-hidden />} title="SpinEdge's prediction">
        <p>
          For each match, SpinEdge combines what was known before the first serve: both players&apos; ratings, recent form over
          their last 5, 10 and 20 matches, the share of sets they won, how many matches they&apos;ve already played that day,
          how long they&apos;ve rested, and their head-to-head record.
        </p>
        <p>
          A machine-learning model turns that into a probability, like &ldquo;62% for player A&rdquo;. A 62% favourite is
          expected to lose about 4 times in 10, so upsets aren&apos;t failures: they&apos;re part of what a probability means.
        </p>
        <p>
          When the model hasn&apos;t seen enough results yet, for example with a new league, SpinEdge shows a{" "}
          <strong className="font-medium text-text">rating estimate</strong> instead, and labels it as such.
        </p>
      </Section>

      <Section icon={<ShieldCheck className="h-5 w-5" aria-hidden />} title="Honest accuracy">
        <p>
          SpinEdge is only graded on predictions it made <em>before</em> a match, with a model trained on earlier results
          only. Automated tests check that no future information can leak into a prediction. The accuracy page shows how often
          the favourite won and whether a stated 70% really comes true about 70% of the time.
        </p>
      </Section>

      <Section icon={<Sparkles className="h-5 w-5" aria-hidden />} title="AI match previews">
        <p>
          On any match page you can ask for a short preview written by an AI model (Google Gemini). It may use only SpinEdge&apos;s
          numbers for that match: no invented news, injuries or rumours. Previews are labelled as AI-generated, can be wrong,
          and never change SpinEdge&apos;s prediction.
        </p>
      </Section>

      <Section icon={<Eye className="h-5 w-5" aria-hidden />} title="Data and privacy">
        <p>
          Match data comes from licensed sources or openly published datasets; SpinEdge doesn&apos;t scrape websites. Demo data
          is simulated and labelled &ldquo;Demo data&rdquo; in the header.
        </p>
        <p>
          There are no accounts. Your picks and follows are stored in your browser. The only thing sent to the server is an
          anonymous count of picks per match, so results for picked matches are fetched first.
        </p>
      </Section>

      <div className="flex justify-center pt-2">
        <LinkButton href="/matches" size="lg">
          Start picking <ArrowRight className="h-4 w-4" aria-hidden />
        </LinkButton>
      </div>
    </div>
  );
}
