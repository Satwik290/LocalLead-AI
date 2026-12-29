import SplitText from "@/components/SplitText";
import results from "./results.json";

// Totals only, written by `python -m app.quality`. No business is named here.
type Totals = {
  date: string;
  pass_mark: number | null;
  businesses: number;
  scored: number;
  status_agreement: number;
  fit_agreement: number;
  opportunity_agreement: number;
  valid_output: number | null;
  cost_per_lead_usd: number;
  seconds_per_lead: number;
  models: string[];
  duplicates_left: number;
  claims_checked: number;
  claims_backed: number | null;
  confusion: Record<string, Record<string, number>>;
};

const SPLITS = [
  ["tune", "Tuning set"],
  ["final", "Final set"],
] as const;

const percent = (value: number) => `${Math.round(value * 100)}%`;
const words = (status: string) => status.toLowerCase().replaceAll("_", " ");

function Split({ totals }: { totals: Totals }) {
  const rows = [
    ["Status matches the person", percent(totals.status_agreement),
      totals.pass_mark === null ? "No pass mark" : `At least ${percent(totals.pass_mark)}`],
    ["Fit level matches", percent(totals.fit_agreement), "Reported"],
    ["Opportunity level matches", percent(totals.opportunity_agreement), "Reported"],
    ["Valid AI output after retries",
      totals.valid_output === null ? "—" : percent(totals.valid_output), "At least 99%"],
    ["Claims backed by evidence, checked by a person",
      totals.claims_backed === null
        ? "Not checked"
        : `${percent(totals.claims_backed)} of ${totals.claims_checked}`,
      "At least 95%"],
    ["Duplicates left in a made-up test set", percent(totals.duplicates_left), "Under 2%"],
    ["Estimated cost per business", `$${totals.cost_per_lead_usd.toFixed(4)}`, "Reported"],
    ["AI call time per business, with the pacing wait", `${Math.round(totals.seconds_per_lead)}s`, "Reported"],
  ];
  return (
    <>
      <p className="text-sm">
        {totals.scored} of {totals.businesses} businesses scored · {totals.date} ·{" "}
        {totals.models.join(", ")}
      </p>
      <table className="w-full text-left text-sm">
        <thead>
          <tr>
            <th>Measure</th>
            <th>Result</th>
            <th>Target</th>
          </tr>
        </thead>
        <tbody>
          {rows.map(([measure, result, target]) => (
            <tr key={measure} className="border-t">
              <td className="py-1">{measure}</td>
              <td>{result}</td>
              <td>{target}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <ul className="text-sm text-muted-foreground">
        {Object.entries(totals.confusion).flatMap(([person, app]) =>
          Object.entries(app).map(([status, count]) => (
            <li key={person + status}>
              Person said {words(person)}, app said {words(status)}: {count}
            </li>
          )),
        )}
      </ul>
    </>
  );
}

export default function Quality() {
  const saved = results as Partial<Record<"tune" | "final", Totals>>;
  return (
    <>
      <SplitText tag="h1" text="Quality" textAlign="left" trigger="load" splitType="words, chars" delay={25} duration={0.6} />
      <p className="text-sm">
        How often the app agrees with one person on real businesses. The sets are small, one person
        labelled them and one AI model is used, so read the figures with care. The app is told that every
        industry and city in the set is a target, so it almost never rates fit as low.
      </p>
      <div className="grid items-start gap-6 lg:grid-cols-2">
      {SPLITS.map(([split, title]) => (
        <section key={split} className="panel grid gap-2 overflow-x-auto">
          <h2 className="text-xl font-extrabold">{title}</h2>
          {saved[split] ? (
            <Split totals={saved[split]} />
          ) : (
            <p className="text-sm">No quality run yet</p>
          )}
        </section>
      ))}
      </div>
    </>
  );
}
