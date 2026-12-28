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
    ["Estimated cost per business", `$${totals.cost_per_lead_usd.toFixed(4)}`, "Reported"],
    ["AI time per business", `${Math.round(totals.seconds_per_lead)}s`, "Reported"],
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
      <h1 className="text-2xl font-semibold">Quality</h1>
      <p className="text-sm">
        How often the app agrees with one person on real businesses. The sets are small, one person
        labelled them and one AI model is used, so read the figures with care.
      </p>
      {SPLITS.map(([split, title]) => (
        <section key={split} className="grid gap-2">
          <h2 className="text-lg font-semibold">{title}</h2>
          {saved[split] ? (
            <Split totals={saved[split]} />
          ) : (
            <p className="text-sm">No quality run yet</p>
          )}
        </section>
      ))}
    </>
  );
}
