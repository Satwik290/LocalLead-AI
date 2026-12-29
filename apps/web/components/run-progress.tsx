"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { AgentGraph } from "@/components/agent-graph";
import { Field, Problem } from "@/components/field";
import { Button } from "@/components/ui/button";
import { api, type Schema } from "@/lib/api";
import { day, label } from "@/lib/format";
import { useLoad } from "@/lib/use-load";

const EVENTS = ["lead_started", "page_read", "evidence_rejected", "lead_scored", "lead_failed",
  "lead_retry", "run_paused", "run_resumed", "run_cancelled", "run_finished"]; // prettier-ignore

type Props = { campaignId: string; budget: string; onChange: () => void };

export function RunProgress({ campaignId, budget, onChange }: Props) {
  const [raised, setRaised] = useState(String(Number(budget)));
  const runs = useLoad<Schema<"ExecutionOut">[]>(`/executions?campaign_id=${campaignId}`);
  const run = runs.data?.[0];
  const [log, setLog] = useState<{ event: string; text: string; at: string }[]>([]);
  const [problem, setProblem] = useState("");
  const { reload } = runs;
  const running = run?.status === "QUEUED" || run?.status === "RUNNING";
  const runId = run?.id;

  useEffect(() => {
    if (!running || !runId) return;
    const refresh = () => {
      reload();
      onChange();
    };
    const source = new EventSource(`/api/v1/executions/${runId}/events`);
    const seen = (event: MessageEvent) => {
      const data = JSON.parse(event.data);
      const text = data.name ? `${label(event.type)}: ${data.name}` : label(event.type);
      const entry = { event: event.type, text, at: new Date().toLocaleTimeString() };
      setLog((lines) => [...lines.slice(-5), entry]);
      refresh();
    };
    for (const name of EVENTS) source.addEventListener(name, seen);
    source.addEventListener("end", () => {
      source.close();
      refresh();
    });
    // The browser reconnects by itself, but not after the login has expired: this reload
    // renews the login, and the slow poll keeps the numbers moving either way.
    const poll = setInterval(refresh, 10_000);
    return () => {
      source.close();
      clearInterval(poll);
    };
    // onChange is left out: a new function each render must not reopen the stream.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [running, runId, reload]);

  async function act(action: "execute" | "resume" | "pause" | "cancel") {
    const question = "Cancel this run? Leads not yet researched stay unscored.";
    if (action === "cancel" && !window.confirm(question)) return;
    try {
      if (action === "resume") {
        await api(`/campaigns/${campaignId}`, { method: "PATCH", body: { budget_usd: raised } });
      }
      await api(`/campaigns/${campaignId}/${action}`, { method: "POST" });
      setProblem("");
      reload();
      onChange();
    } catch (e) {
      setProblem((e as Error).message);
    }
  }

  return (
    <section className="panel grid gap-2">
      <h2 className="text-xl font-extrabold">Research</h2>
      {run && (
        <div data-testid="run-progress" aria-live="polite" className="text-sm">
          <p>
            {label(run.status)} · {run.done} of {run.total} done
            {run.failed > 0 && `, ${run.failed} failed`}
            {run.cancelled > 0 && `, ${run.cancelled} cancelled`} · AI cost so far $
            {Number(run.spent_usd).toFixed(4)}
          </p>
          {run.pause_reason && <p>{run.pause_reason}</p>}
        </div>
      )}
      <AgentGraph event={log.at(-1)?.event ?? (running ? "lead_started" : "")} finished={run?.status === "COMPLETED"} />
      {log.length > 0 && (
        <ul aria-label="Agent log" className="grid gap-1 font-mono text-xs text-muted-foreground">
          {log.map((line, i) => (
            <li key={i}>
              {line.at} · {line.text}
            </li>
          ))}
        </ul>
      )}
      <Problem message={problem || runs.error} />
      <div className="flex flex-wrap items-end gap-2">
        {run?.status === "PAUSED" ? (
          <>
            <Field label="AI budget (USD)" type="number" min={0.1} max={10} step={0.1} value={raised}
              onChange={(e) => setRaised(e.target.value)} /> {/* prettier-ignore */}
            <Button onClick={() => act("resume")}>Resume research</Button>
          </>
        ) : (
          <Button disabled={running} onClick={() => act("execute")}>
            Start research
          </Button>
        )}
        {running && (
          <Button variant="outline" onClick={() => act("pause")}>
            Pause
          </Button>
        )}
        {(running || run?.status === "PAUSED") && (
          <Button variant="destructive" onClick={() => act("cancel")}>
            Cancel
          </Button>
        )}
      </div>
      {runs.data?.map((r) => (
        <Link key={r.id} className="text-sm underline" href={`/runs/${r.id}`}>
          Run history · {day(r.created_at)} · {label(r.status)}
        </Link>
      ))}
    </section>
  );
}
