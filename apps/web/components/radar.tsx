import Link from "next/link";
import { STAGES } from "@/components/stage-select";
import type { Schema } from "@/lib/api";
import { label } from "@/lib/format";

const LINE = STAGES.filter((s) => s !== "LOST");

/** Every live lead as a target: the further along it is, the nearer the centre. */
export function Radar({ leads }: { leads: Schema<"LeadOut">[] }) {
  // ponytail: names only fit for a few targets; the rest show theirs on hover and focus.
  const live = leads.filter((l) => l.status !== "LOST").slice(0, 40);
  return (
    <section aria-label="Lead radar" className="panel grid gap-3">
      <h2 className="text-xl font-extrabold">Lead radar</h2>
      <p className="-mt-2 text-sm text-muted-foreground">
        Nearer the centre means further along. Amber is waiting for your approval.
      </p>
      <div className="radar">
        {live.map((l, i) => {
          // The golden angle keeps neighbours apart however many there are.
          const angle = (i * 137.5 * Math.PI) / 180;
          const far = 46 - (LINE.indexOf(l.status as (typeof LINE)[number]) * 40) / (LINE.length - 1);
          const x = 50 + far * Math.cos(angle);
          return (
            <Link
              key={l.id}
              href={`/leads/${l.id}`}
              className="blip"
              data-waiting={l.status === "DRAFTED" || undefined}
              data-side={x > 50 ? "left" : undefined}
              data-quiet={live.length > 12 || undefined}
              aria-label={`${l.name}, ${label(l.status)}`}
              style={{ left: `${x}%`, top: `${50 + far * Math.sin(angle)}%` }}
            >
              <span>{l.name}</span>
            </Link>
          );
        })}
      </div>
    </section>
  );
}
