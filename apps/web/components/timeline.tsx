"use client";

import { useState } from "react";
import { Field, Problem } from "@/components/field";
import { Button } from "@/components/ui/button";
import { api, type Schema } from "@/lib/api";
import { day, label } from "@/lib/format";
import { useLoad } from "@/lib/use-load";

/** "NEW → MEETING" -> "New → Meeting"; notes are shown exactly as typed. */
function shown(entry: Schema<"EntryOut">) {
  return entry.kind === "stage" ? entry.text.split(" → ").map(label).join(" → ") : entry.text;
}

export function Timeline({ leadId, stamp }: { leadId: string; stamp: string }) {
  // `stamp` changes when the stage does, so the history is read again.
  const entries = useLoad<Schema<"EntryOut">[]>(`/leads/${leadId}/timeline?at=${stamp}`);
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState("");

  async function add(event: React.FormEvent) {
    event.preventDefault();
    setBusy(true);
    setProblem("");
    try {
      await api(`/leads/${leadId}/notes`, { method: "POST", body: { body: note } });
      setNote("");
      await entries.reload();
    } catch (e) {
      setProblem((e as Error).message);
    }
    setBusy(false);
  }

  return (
    <section className="grid gap-2">
      <h2 className="text-xl font-extrabold">Notes and history</h2>
      <form onSubmit={add} className="grid justify-items-start gap-2">
        <div className="w-full">
          <Field
            label="Note"
            area
            value={note}
            maxLength={2000}
            required
            onChange={(e) => setNote((e.target as unknown as HTMLTextAreaElement).value)}
          />
        </div>
        <Button type="submit" disabled={busy}>
          Add note
        </Button>
      </form>
      <Problem message={problem || entries.error} />
      <ul className="grid gap-1 text-sm">
        {entries.data?.map((entry) => (
          <li key={entry.id} className="rounded-md border bg-card p-3 break-words whitespace-pre-wrap">
            <span className="text-muted-foreground">{day(entry.created_at)} · </span>
            {shown(entry)}
          </li>
        ))}
      </ul>
    </section>
  );
}
