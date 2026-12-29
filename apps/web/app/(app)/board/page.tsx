"use client";

import { useGSAP } from "@gsap/react";
import { gsap } from "gsap";
import Link from "next/link";
import { useRef, useState } from "react";
import { drag, land, lift } from "@/components/drag-card";
import { Problem } from "@/components/field";
import SplitText from "@/components/SplitText";
import { STAGE_COLOURS, STAGES, StageSelect } from "@/components/stage-select";
import { api, type Schema } from "@/lib/api";
import { label } from "@/lib/format";
import { useLoad } from "@/lib/use-load";

gsap.registerPlugin(useGSAP);

export default function Board() {
  const leads = useLoad<Schema<"LeadOut">[]>("/leads");
  const [problem, setProblem] = useState("");
  const [moved, setMoved] = useState(""); // its card remounts in another lane
  const [over, setOver] = useState(""); // the lane a dragged card is above
  const board = useRef<HTMLDivElement>(null);

  // Cards deal themselves in when the board arrives.
  useGSAP(
    () => {
      if (!leads.data || window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
      gsap.from(".card", { y: 24, rotation: -3, autoAlpha: 0, duration: 0.5, ease: "back.out(1.7)", stagger: 0.035, clearProps: "transform,opacity,visibility" });
    },
    { scope: board, dependencies: [!!leads.data] },
  );

  const cardOf = (id: string) => board.current?.querySelector<HTMLElement>(`[data-id="${id}"]`) ?? null;

  async function move(id: string, stage: string, dragged?: HTMLElement) {
    setProblem("");
    const from = cardOf(id);
    const ghost = dragged ?? (from && lift(from));
    try {
      await api(`/leads/${id}/stage`, { method: "PUT", body: { stage } });
      setMoved(id);
    } catch (e) {
      setProblem((e as Error).message);
    }
    await leads.reload();
    // One tick for the new lane to draw its card, then fly there.
    if (ghost) setTimeout(() => land(ghost, cardOf(id)), 30);
  }

  return (
    <>
      <SplitText tag="h1" text="Board" textAlign="left" trigger="load" splitType="words, chars" delay={25} duration={0.6} />
      <p className="-mt-4 text-muted-foreground">
        <span className="max-md:hidden">Drag a card to another stage, or choose its stage and press Move.</span>
        <span className="md:hidden">Drag a card by its ⠿ handle, or use its stage menu.</span>
      </p>
      <Problem message={problem || leads.error} />
      <div ref={board} className="board">
        {STAGES.map((stage, i) => {
          const here = leads.data?.filter((lead) => lead.status === stage) ?? [];
          const title = `${label(stage)} (${here.length})`;
          return (
            <section
              key={stage}
              aria-label={title}
              data-stage={stage}
              data-over={over === stage || undefined}
              style={{ "--band": STAGE_COLOURS[i] } as React.CSSProperties}
            >
              <h2>
                <b key={here.length}>{here.length}</b> {label(stage)}
              </h2>
              <div className="cards">
                {!here.length && <p>Drop here</p>}
                {here.map((lead) => (
                  <article
                    key={lead.id}
                    data-id={lead.id}
                    className="card"
                    onPointerDown={(e) => drag(e, setOver, (next, ghost) => move(lead.id, next, ghost))}
                  >
                    <Link href={`/leads/${lead.id}`} draggable={false}>
                      {lead.name}
                    </Link>
                    <p>
                      <span className="grip" aria-hidden>⠿</span>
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
