"use client";

import SplitText from "@/components/SplitText";
import Link from "next/link";
import { useState } from "react";
import { Problem } from "@/components/field";
import { STAGES, StageSelect } from "@/components/stage-select";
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

  return (
    <>
      <SplitText tag="h1" text="Board" textAlign="left" trigger="load" splitType="words, chars" delay={25} duration={0.6} />
      <Problem message={problem || leads.error} />
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-5">
        {STAGES.map((stage) => {
          const here = leads.data?.filter((lead) => lead.status === stage) ?? [];
          const title = `${label(stage)} (${here.length})`;
          return (
            <section
              key={stage}
              aria-label={title}
              className="grid content-start gap-2 rounded-md bg-muted p-2 text-sm break-words"
            >
              <h2 className="flex items-center gap-2 font-extrabold">
                <span aria-hidden className={`size-3 rounded-full border-4 bg-card ${here.length ? "border-[var(--line)]" : "border-[var(--track)]"}`} />
                {title}
              </h2>
              {here.map((lead) => (
                <div key={lead.id} className="grid gap-2 rounded-md border bg-card p-2">
                  <Link className="underline" href={`/leads/${lead.id}`}>
                    {lead.name}
                  </Link>
                  <StageSelect
                    key={lead.status}
                    name={`Stage of ${lead.name}`}
                    moveName={`Move ${lead.name}`}
                    value={lead.status}
                    focus={moved === lead.id}
                    onMove={(next) => move(lead.id, next)}
                  />
                </div>
              ))}
            </section>
          );
        })}
      </div>
    </>
  );
}
