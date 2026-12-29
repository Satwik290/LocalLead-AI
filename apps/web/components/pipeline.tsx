import Link from "next/link";
import { STAGES } from "@/components/stage-select";
import type { Schema } from "@/lib/api";
import { label } from "@/lib/format";

const COLOURS = ["#fff6dc", "#7fb8ff", "#9cf06a", "#ff8fd0", "#ffd23f", "#c3a6ff", "#5fe0d0", "#ff9d5c", "#9cf06a", "#8d8a7e"];

/** One band per stage that has leads: the count in huge type, the businesses beside it. */
export function Pipeline({ leads }: { leads: Schema<"LeadOut">[] }) {
  return (
    <section aria-label="Pipeline" className="panel grid gap-2">
      <h2>Pipeline</h2>
      {STAGES.map((stage, i) => {
        const here = leads.filter((l) => l.status === stage);
        if (!here.length) return null;
        return (
          <div key={stage} className="band" style={{ "--band": COLOURS[i] } as React.CSSProperties}>
            <strong>{here.length}</strong>
            <h3>{label(stage)}</h3>
            <ul>
              {/* ponytail: twelve names a band; the Leads screen has them all. */}
              {here.slice(0, 12).map((l) => (
                <li key={l.id}>
                  <Link href={`/leads/${l.id}`} aria-label={`${l.name}, ${label(stage)}`}>
                    {l.name}
                  </Link>
                </li>
              ))}
              {here.length > 12 && <li>and {here.length - 12} more</li>}
            </ul>
          </div>
        );
      })}
    </section>
  );
}
