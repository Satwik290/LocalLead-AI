"use client";

import SplitText from "@/components/SplitText";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useEffect, useState } from "react";
import { Problem } from "@/components/field";
import { Button } from "@/components/ui/button";
import type { Schema } from "@/lib/api";
import { label } from "@/lib/format";
import { useLoad } from "@/lib/use-load";

export default function RunHistory() {
  const { id } = useParams<{ id: string }>();
  const run = useLoad<Schema<"ExecutionOut">>(`/executions/${id}`);
  const leads = useLoad<Schema<"LeadRunOut">[]>(`/executions/${id}/history`);
  // Replay: show the recorded steps again, one at a time, in the order they happened.
  const [shown, setShown] = useState<number | null>(null);
  const times = (leads.data ?? []).flatMap((l) => l.steps.map((s) => Date.parse(s.at))).sort((a, b) => a - b);
  const until = shown === null ? Infinity : (times[shown - 1] ?? 0);
  const replaying = shown !== null && shown < times.length;
  useEffect(() => {
    if (!replaying) return;
    const timer = setInterval(() => setShown((n) => (n ?? 0) + 1), 400);
    return () => clearInterval(timer);
  }, [replaying]);
  if (!run.data || !leads.data) return <Problem message={run.error || leads.error} />;
  return (
    <>
      <SplitText tag="h1" text="Run history" textAlign="left" trigger="load" splitType="words, chars" delay={25} duration={0.6} />
      <p className="text-sm">
        {label(run.data.status)} · {run.data.done} of {run.data.total} done ·{" "}
        <Link className="underline" href={`/campaigns/${run.data.campaign_id}`}>
          Back to the campaign
        </Link>
      </p>
      <Button variant="outline" className="justify-self-start" disabled={replaying} onClick={() => setShown(0)}>
        Replay run
      </Button>
      {leads.data.map((lead) => (
        <section key={lead.lead_id} className="panel grid gap-1 text-sm break-words">
          <h2 className="text-xl font-extrabold">
            <Link className="underline" href={`/leads/${lead.lead_id}`}>
              {lead.name}
            </Link>
          </h2>
          <p>
            {label(lead.status)} · {lead.attempts} {lead.attempts === 1 ? "attempt" : "attempts"}
            {lead.error && ` · ${lead.error}`}
          </p>
          <p>
            {lead.input_tokens + lead.output_tokens} tokens · ${Number(lead.cost_usd).toFixed(4)} ·{" "}
            {lead.ai_seconds.toFixed(1)}s of AI time
            {lead.ai_failures > 0 && ` · ${lead.ai_failures} AI calls failed`}
          </p>
          <ol className="grid gap-1 text-muted-foreground">
            {lead.steps.filter((step) => Date.parse(step.at) <= until).map((step, i) => (
              <li key={i}>
                {new Date(step.at).toLocaleTimeString()} · {label(step.type)}
                {step.detail && ` · ${step.detail}`}
              </li>
            ))}
          </ol>
        </section>
      ))}
    </>
  );
}
