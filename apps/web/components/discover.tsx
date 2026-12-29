"use client";

import { useState } from "react";
import { Problem } from "@/components/field";
import { Button } from "@/components/ui/button";
import { api, type Schema } from "@/lib/api";

export function Discover({ campaignId, onDone }: { campaignId: string; onDone: () => void }) {
  const [result, setResult] = useState<Schema<"DiscoverOut">>();
  const [problem, setProblem] = useState("");
  const [busy, setBusy] = useState(false);

  async function find() {
    setBusy(true);
    setResult(undefined);
    try {
      setResult(await api<Schema<"DiscoverOut">>(`/campaigns/${campaignId}/discover`, { method: "POST" }));
      setProblem("");
      onDone();
    } catch (e) {
      setProblem((e as Error).message);
    }
    setBusy(false);
  }

  return (
    <section className="panel grid gap-2">
      <h2 className="text-xl font-extrabold">Find on OpenStreetMap</h2>
      <Button variant="outline" className="justify-self-start" onClick={find} disabled={busy}>
        Find businesses
      </Button>
      <Problem message={problem} />
      {result && (
        <p role="status" className="text-sm">
          {result.found === 0 ? (
            "No OpenStreetMap data for this campaign's city and categories. It searches for: hotel, restaurant, clinic, education, salon, retail, professional services. Or use CSV import."
          ) : result.full ? (
            "Enough leads are already waiting for research. Press Start research, then find more."
          ) : (
            <>
              {result.added} leads added
              {result.merged > 0 && `, ${result.merged} already there`}
              {result.flagged > 0 && `, ${result.flagged} possible duplicates to check`}
            </>
          )}
        </p>
      )}
    </section>
  );
}
