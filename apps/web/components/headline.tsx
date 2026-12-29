import type { Schema } from "@/lib/api";

const many = (n: number, one: string) => `${n} ${one}${n === 1 ? "" : one.endsWith("s") ? "es" : "s"}`;

/** The state of the work in one sentence, over a ticker of the real businesses. */
export function Headline({ leads }: { leads: Schema<"LeadOut">[] }) {
  const waiting = leads.filter((l) => l.status === "DRAFTED").length;
  const names = leads.slice(0, 20);
  return (
    <>
      <p data-testid="headline" className="headline">
        {many(leads.length, "business")} on the line.{" "}
        <em>{waiting ? `${many(waiting, "draft")} waiting for you.` : "No drafts waiting."}</em>
      </p>
      {/* Decoration: every name here is also a link in the Pipeline below. */}
      <div className="ticker" aria-hidden>
        {[0, 1].map((copy) => (
          <ul key={copy}>
            {names.map((l) => (
              <li key={l.id}>
                {l.name} {l.score != null && <b>{Math.round(l.score)}</b>}
              </li>
            ))}
          </ul>
        ))}
      </div>
    </>
  );
}
