"use client";

import { useState } from "react";
import { Choice, Field, Problem } from "@/components/field";
import { Button } from "@/components/ui/button";
import { api, type Schema } from "@/lib/api";

const FIELDS = ["name", "city", "website", "phone", "email", "category", "address", "size"];

export function ImportLeads({ campaignId, onDone }: { campaignId: string; onDone: () => void }) {
  const [file, setFile] = useState<File>();
  const [preview, setPreview] = useState<Schema<"PreviewOut">>();
  const [mapping, setMapping] = useState<Record<string, string>>({});
  const [result, setResult] = useState<Schema<"ImportOut">>();
  const [problem, setProblem] = useState("");

  async function choose(chosen?: File) {
    setFile(chosen);
    setPreview(undefined);
    setResult(undefined);
    setProblem("");
    if (!chosen) return;
    const body = new FormData();
    body.set("file", chosen);
    try {
      const found = await api<Schema<"PreviewOut">>("/leads/import/preview", { method: "POST", body });
      setPreview(found);
      setMapping(found.mapping);
    } catch (e) {
      setProblem((e as Error).message);
    }
  }

  async function run() {
    if (!file) return;
    const body = new FormData();
    body.set("file", file);
    body.set("campaign_id", campaignId);
    body.set("mapping", JSON.stringify(mapping));
    try {
      setResult(await api<Schema<"ImportOut">>("/leads/import", { method: "POST", body }));
      setPreview(undefined);
      setProblem("");
      onDone();
    } catch (e) {
      setProblem((e as Error).message);
    }
  }

  return (
    <section className="panel grid gap-3">
      <h2 className="text-xl font-extrabold">Import from CSV</h2>
      <Field label="CSV file" type="file" accept=".csv,text/csv" onChange={(e) => choose(e.target.files?.[0])} />
      {preview && (
        <>
          <p className="text-sm">{preview.total} rows found. Match the columns, then import.</p>
          <div className="grid grid-cols-2 gap-3">
            {FIELDS.map((field) => (
              <Choice
                key={field}
                label={`Column for ${field}`}
                value={mapping[field] ?? ""}
                onChange={(e) => setMapping({ ...mapping, [field]: e.target.value })}
              >
                <option value="">—</option>
                {preview.columns.map((c) => (
                  <option key={c}>{c}</option>
                ))}
              </Choice>
            ))}
          </div>
          <div className="overflow-x-auto">
            <table className="text-xs">
              <thead>
                <tr>
                  {preview.columns.map((c) => (
                    <th key={c} className="border px-2 text-left">{c}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {preview.rows.map((row, i) => (
                  <tr key={i}>
                    {preview.columns.map((c) => (
                      <td key={c} className="border px-2">{row[c]}</td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <Button className="justify-self-start" onClick={run}>Import</Button>
        </>
      )}
      <Problem message={problem} />
      {result && (
        <div role="status" className="text-sm">
          <p>
            {result.created + result.flagged} leads added
            {result.merged > 0 && `, ${result.merged} already there`}
            {result.flagged > 0 && `, ${result.flagged} possible duplicates to check`}
          </p>
          <ul>
            {result.errors.map((e) => (
              <li key={`${e.row}-${e.field}`} className="text-destructive">
                Row {e.row}: {e.message}
              </li>
            ))}
          </ul>
        </div>
      )}
    </section>
  );
}
