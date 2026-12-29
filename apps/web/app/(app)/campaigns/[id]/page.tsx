"use client";

import SplitText from "@/components/SplitText";
import { useParams } from "next/navigation";
import { useState } from "react";
import { Discover } from "@/components/discover";
import { Field, Problem } from "@/components/field";
import { ImportLeads } from "@/components/import-leads";
import { LeadTable } from "@/components/lead-table";
import { RunProgress } from "@/components/run-progress";
import { Button } from "@/components/ui/button";
import { api, type Schema } from "@/lib/api";
import { useLoad } from "@/lib/use-load";

export default function CampaignPage() {
  const { id } = useParams<{ id: string }>();
  const campaign = useLoad<Schema<"CampaignOut">>(`/campaigns/${id}`);
  const leads = useLoad<Schema<"LeadOut">[]>(`/leads?campaign_id=${id}`);
  const duplicates = useLoad<Schema<"DuplicateOut">[]>("/duplicates");
  const [problem, setProblem] = useState("");
  const [added, setAdded] = useState("");
  const [mergeProblem, setMergeProblem] = useState("");

  const reload = () => {
    leads.reload();
    duplicates.reload();
  };

  async function add(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    try {
      const body = { campaign_id: id, ...Object.fromEntries(new FormData(form)) };
      const r = await api<Schema<"AddOut">>("/leads", { method: "POST", body });
      setAdded(r.outcome === "merged" ? "Lead already there; details merged" : "Lead added");
      setProblem("");
      form.reset();
      reload();
    } catch (e) {
      setProblem((e as Error).message);
    }
  }

  async function resolve(flag: string, action: "merge" | "keep") {
    try {
      await api(`/duplicates/${flag}/resolve`, { method: "POST", body: { action } });
      setMergeProblem("");
      reload();
    } catch (e) {
      setMergeProblem((e as Error).message);
    }
  }

  if (!campaign.data) return <Problem message={campaign.error} />;
  return (
    <>
      <SplitText tag="h1" text={campaign.data.name} textAlign="left" trigger="load" splitType="words, chars" delay={25} duration={0.6} />
      <p className="-mt-4 text-muted-foreground">
        {campaign.data.city} · {campaign.data.categories.join(", ")}
      </p>
      <div className="grid items-start gap-6 lg:grid-cols-[minmax(0,1fr)_22rem]">
        <div className="grid min-w-0 gap-6">
      <RunProgress campaignId={id} budget={campaign.data.budget_usd} onChange={leads.reload} />

      <section className="grid gap-2">
        <h2 className="text-xl font-extrabold">Leads</h2>
        <LeadTable leads={leads.data} />
      </section>
      {!!duplicates.data?.length && (
        <section className="grid gap-2">
          <h2 className="text-xl font-extrabold">Possible duplicates</h2>
          <Problem message={mergeProblem} />
          {duplicates.data.map((d) => (
            <div key={d.id} className="panel flex flex-wrap items-center gap-2 text-sm">
              <span>
                Is <b>{d.lead.name}</b> ({d.lead.city}) the same business as <b>{d.other.name}</b> ({d.other.city})?
              </span>
              <Button size="sm" onClick={() => resolve(d.id, "merge")}>Merge</Button>
              <Button size="sm" variant="outline" onClick={() => resolve(d.id, "keep")}>Keep both</Button>
            </div>
          ))}
        </section>
      )}

        </div>
        <aside aria-label="Add businesses" className="grid gap-6">
      <ImportLeads campaignId={id} onDone={reload} />
      <Discover campaignId={id} onDone={reload} />

      <form onSubmit={add} className="panel grid gap-3">
        <h2 className="text-xl font-extrabold">Add one business</h2>
        <Field label="Business name" name="name" required maxLength={200} />
        <Field label="Business city" name="city" required maxLength={100} />
        <Field label="Website" name="website" />
        <Field label="Phone" name="phone" />
        <Field label="Business category" name="category" />
        <Field label="Business size" name="size" />
        <div className="grid gap-2">
          <Problem message={problem} />
          {added && <p role="status" className="text-sm">{added}</p>}
          <Button type="submit" variant="outline" className="justify-self-start">Add lead</Button>
        </div>
      </form>

        </aside>
      </div>
    </>
  );
}
