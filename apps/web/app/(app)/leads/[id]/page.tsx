"use client";

import { useParams } from "next/navigation";
import { useEffect, useState } from "react";
import { Drafts } from "@/components/drafts";
import { EvidenceList } from "@/components/evidence-list";
import { Problem } from "@/components/field";
import { StageLine } from "@/components/stage-line";
import { StageSelect } from "@/components/stage-select";
import { Timeline } from "@/components/timeline";
import { Button } from "@/components/ui/button";
import { api, type Schema } from "@/lib/api";
import { label } from "@/lib/format";
import { useLoad } from "@/lib/use-load";

export default function LeadPage() {
  const { id } = useParams<{ id: string }>();
  const lead = useLoad<Schema<"LeadOut">>(`/leads/${id}`);
  const research = useLoad<Schema<"ResearchOut">>(`/leads/${id}/research`);
  const [open, setOpen] = useState("");
  const [problem, setProblem] = useState("");
  const [moveProblem, setMoveProblem] = useState("");
  // The list keeps this lead marked when the person goes back to it.
  useEffect(() => sessionStorage.setItem("lead", id), [id]);

  if (!lead.data || !research.data) return <Problem message={lead.error || research.error} />;
  const { score, evidence } = research.data;
  const numbers = new Map(evidence.map((e, i) => [e.id, i + 1]));
  const reason = score?.reasons.find((r) => r.question === open);
  const canConfirm = score?.website_status === "none_listed";

  async function move(stage: string) {
    setMoveProblem("");
    try {
      await api(`/leads/${id}/stage`, { method: "PUT", body: { stage } });
      await lead.reload();
    } catch (e) {
      setMoveProblem((e as Error).message);
    }
  }

  async function confirm() {
    try {
      await api(`/leads/${id}/confirm-no-website`, { method: "POST" });
      lead.reload();
      research.reload();
    } catch (e) {
      setProblem((e as Error).message);
    }
  }

  return (
    <>
      <header className="grid gap-3">
        <h1 className="text-3xl font-extrabold">
          {lead.data.name} · {lead.data.city}
        </h1>
        {score && (
          <p className="flex flex-wrap items-center gap-x-3">
            Score <b data-testid="score" className="text-5xl font-black">{score.total.toFixed(2)}</b>{" "}
            <b key={score.status} data-testid="qualification" className="stamp" data-verdict={score.status}>{label(score.status)}</b>
          </p>
        )}
      </header>
      <div className="panel grid gap-3">
        <StageLine stage={lead.data.status} />
        <div className="flex items-center gap-2 text-sm">
        <span aria-hidden>Stage</span>
        <StageSelect
          key={lead.data.status}
          name="Stage"
          moveName="Move Stage"
          value={lead.data.status}
          onMove={move}
        />
        </div>
      </div>
      <Problem message={moveProblem} />
      {!score && <p>Not researched yet. Start research from its campaign.</p>}
      {score && (
        <>
          <p className="text-sm text-muted-foreground">Scored for: {score.campaign_name}</p>
          <p className="text-sm">
            Fit {score.fit} · Opportunity {score.opportunity} · Relevance {score.relevance} ·
            Confidence {score.confidence}
          </p>
          <Drafts key={score.revision} leadId={id} numbers={numbers} />
          {canConfirm && (
            <div className="panel grid justify-items-start gap-2 text-sm">
              <p>No website is listed. If you have checked that there is none, say so.</p>
              <Button onClick={confirm}>Confirm there is no website</Button>
              <Problem message={problem} />
            </div>
          )}
          <div className="grid gap-4 md:grid-cols-2">
            <section className="panel grid content-start gap-3">
              <h2 className="text-xl font-extrabold">Why this score</h2>
              <ul className="grid gap-1">
                {score.reasons.map((r) => (
                  <li key={r.question}>
                    <button
                      type="button"
                      aria-expanded={open === r.question}
                      className="w-full rounded-md border p-3 text-left text-sm hover:bg-accent aria-expanded:border-ring aria-expanded:bg-accent"
                      onClick={() => setOpen(open === r.question ? "" : r.question)}
                    >
                      <b>{label(r.question)}:</b> {r.choice}. {r.reason}{" "}
                      {r.evidence_ids.map((i) => `[${numbers.get(i) ?? "?"}]`).join(" ")}
                    </button>
                  </li>
                ))}
              </ul>
              {score.missing.length > 0 && (
                <p className="text-sm">Missing: {score.missing.join(", ")}</p>
              )}
              {reason && (
                <div data-testid="open-evidence" className="grid gap-1">
                  <h3 className="font-semibold">Evidence for {reason.question}</h3>
                  <EvidenceList
                    items={evidence.filter((e) => reason.evidence_ids.includes(e.id))}
                    numbers={numbers}
                  />
                </div>
              )}
            </section>
            <section className="panel grid content-start gap-3">
              <h2 className="text-xl font-extrabold">All evidence</h2>
              <EvidenceList items={evidence} numbers={numbers} gaps={score.missing} />
            </section>
          </div>
        </>
      )}
      <Timeline leadId={id} stamp={lead.data.status} />
    </>
  );
}
