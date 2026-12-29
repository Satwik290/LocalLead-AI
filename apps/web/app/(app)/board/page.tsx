"use client";

import { gsap } from "gsap";
import { Flip } from "gsap/Flip";
import Link from "next/link";
import { useLayoutEffect, useRef, useState } from "react";
import { Problem } from "@/components/field";
import SplitText from "@/components/SplitText";
import { STAGE_COLOURS, STAGES, StageSelect } from "@/components/stage-select";
import { api, type Schema } from "@/lib/api";
import { label } from "@/lib/format";
import { useLoad } from "@/lib/use-load";

gsap.registerPlugin(Flip);

export default function Board() {
  const leads = useLoad<Schema<"LeadOut">[]>("/leads");
  const [problem, setProblem] = useState("");
  const [moved, setMoved] = useState(""); // its card remounts in another lane
  const [over, setOver] = useState(""); // the lane a dragged card is above
  const before = useRef<Flip.FlipState | null>(null);

  // Cards glide from where they were to where the saved stage puts them.
  useLayoutEffect(() => {
    if (!before.current) return;
    if (!window.matchMedia("(prefers-reduced-motion: reduce)").matches)
      Flip.from(before.current, { targets: "[data-flip-id]", duration: 0.7, ease: "expo.inOut" });
    before.current = null;
  }, [leads.data]);

  async function move(id: string, stage: string) {
    setProblem("");
    try {
      await api(`/leads/${id}/stage`, { method: "PUT", body: { stage } });
      setMoved(id);
    } catch (e) {
      setProblem((e as Error).message);
    }
    before.current = Flip.getState("[data-flip-id]");
    await leads.reload();
  }

  return (
    <>
      <SplitText tag="h1" text="Board" textAlign="left" trigger="load" splitType="words, chars" delay={25} duration={0.6} />
      <p className="-mt-4 text-muted-foreground">
        <span className="max-md:hidden">Drag a business to another stage, or choose</span>
        <span className="md:hidden">Choose</span> its stage and press Move.
      </p>
      <Problem message={problem || leads.error} />
      <div className="board">
        {STAGES.map((stage, i) => {
          const here = leads.data?.filter((lead) => lead.status === stage) ?? [];
          const title = `${label(stage)} (${here.length})`;
          return (
            <section
              key={stage}
              aria-label={title}
              data-empty={!here.length || undefined}
              data-over={over === stage || undefined}
              style={{ "--band": STAGE_COLOURS[i] } as React.CSSProperties}
              onDragOver={(e) => {
                e.preventDefault();
                setOver(stage);
              }}
              onDragLeave={(e) => !e.currentTarget.contains(e.relatedTarget as Node) && setOver("")}
              onDrop={(e) => {
                e.preventDefault();
                setOver("");
                const id = e.dataTransfer.getData("text/plain");
                if (leads.data?.some((lead) => lead.id === id && lead.status !== stage)) move(id, stage);
              }}
            >
              <h2>
                <b>{here.length}</b> {label(stage)}
              </h2>
              <div className="cards">
                {here.map((lead) => (
                  <article
                    key={lead.id}
                    data-flip-id={lead.id}
                    draggable
                    onDragStart={(e) => e.dataTransfer.setData("text/plain", lead.id)}
                  >
                    <Link href={`/leads/${lead.id}`} draggable={false}>
                      {lead.name}
                    </Link>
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
              </div>
            </section>
          );
        })}
      </div>
    </>
  );
}
