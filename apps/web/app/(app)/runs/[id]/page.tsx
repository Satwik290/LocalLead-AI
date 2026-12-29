"use client";

import SplitText from "@/components/SplitText";
import Link from "next/link";
import { useParams } from "next/navigation";
import { Problem } from "@/components/field";
import type { Schema } from "@/lib/api";
import { label } from "@/lib/format";
import { useLoad } from "@/lib/use-load";

export default function RunHistory() {
  const { id } = useParams<{ id: string }>();
  const run = useLoad<Schema<"ExecutionOut">>(`/executions/${id}`);
  const leads = useLoad<Schema<"LeadRunOut">[]>(`/executions/${id}/history`);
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
            {lead.steps.map((step, i) => (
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
