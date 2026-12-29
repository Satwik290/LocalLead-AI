"use client";

import SplitText from "@/components/SplitText";
import Link from "next/link";
import { useState } from "react";
import { Problem } from "@/components/field";
import { STAGE_COLOURS, STAGES, StageSelect } from "@/components/stage-select";
import { api, type Schema } from "@/lib/api";
import { label } from "@/lib/format";
import { useLoad } from "@/lib/use-load";

export default function Board() {
  const leads = useLoad<Schema<"LeadOut">[]>("/leads");
  const [problem, setProblem] = useState("");
  const [moved, setMoved] = useState(""); // its card remounts in another column

  async function move(id: string, stage: string) {
    setProblem("");
    try {
      await api(`/leads/${id}/stage`, { method: "PUT", body: { stage } });
      setMoved(id);
    } catch (e) {
      setProblem((e as Error).message);
    }
    await leads.reload();
  }

  const count = (stage: string) => leads.data?.filter((lead) => lead.status === stage).length ?? 0;

  return (
    <>
      <SplitText tag="h1" text="Board" textAlign="left" trigger="load" splitType="words, chars" delay={25} duration={0.6} />
      <Problem message={problem || leads.error} />
      <nav aria-label="Stages" className="strip">
        {STAGES.map((stage, i) => (
          <button
            key={stage}
            type="button"
            style={{ "--band": STAGE_COLOURS[i] } as React.CSSProperties}
            onClick={() =>
              document.getElementById(stage)?.scrollIntoView({ behavior: "smooth", inline: "start", block: "nearest" })
            }
          >
            {label(stage)} <b>{count(stage)}</b>
          </button>
        ))}
      </nav>
      <div className="board">
        {STAGES.map((stage, i) => {
          const here = leads.data?.filter((lead) => lead.status === stage) ?? [];
          const title = `${label(stage)} (${here.length})`;
          return (
            <section
              key={stage}
              id={stage}
              aria-label={title}
              data-empty={!here.length || undefined}
              style={{ "--band": STAGE_COLOURS[i] } as React.CSSProperties}
            >
              <h2>{title}</h2>
              {!here.length && <p className="text-sm text-muted-foreground">Nothing here yet.</p>}
              {here.map((lead) => (
                <article key={lead.id}>
                  <Link href={`/leads/${lead.id}`}>{lead.name}</Link>
                  <p>
                    {lead.city}
                    {lead.score != null && <b>{Math.round(lead.score)}</b>}
                  </p>
                  <StageSelect
                    key={lead.status}
                    name={`Stage of ${lead.name}`}
                    moveName={`Move ${lead.name}`}
                    value={lead.status}
                    focus={moved === lead.id}
                    onMove={(next) => move(lead.id, next)}
                  />
                </article>
              ))}
            </section>
          );
        })}
      </div>
    </>
  );
}
