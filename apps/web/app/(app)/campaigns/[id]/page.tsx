"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useState } from "react";
import { Field, Problem } from "@/components/field";
import { ImportLeads } from "@/components/import-leads";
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
    await api(`/duplicates/${flag}/resolve`, { method: "POST", body: { action } });
    reload();
  }

  if (!campaign.data) return <Problem message={campaign.error} />;
  return (
    <>
      <h1 className="text-2xl font-semibold">{campaign.data.name}</h1>
      <ImportLeads campaignId={id} onDone={reload} />

      <form onSubmit={add} className="grid gap-3 sm:grid-cols-2">
        <h2 className="text-lg font-semibold sm:col-span-2">Add one business</h2>
        <Field label="Business name" name="name" required maxLength={200} />
        <Field label="Business city" name="city" required maxLength={100} />
        <Field label="Website" name="website" />
        <Field label="Phone" name="phone" />
        <Field label="Business category" name="category" />
        <Field label="Business size" name="size" />
        <div className="grid gap-2 sm:col-span-2">
          <Problem message={problem} />
          {added && <p role="status" className="text-sm">{added}</p>}
          <Button type="submit" className="justify-self-start">Add lead</Button>
        </div>
      </form>

      {!!duplicates.data?.length && (
        <section className="grid gap-2">
          <h2 className="text-lg font-semibold">Possible duplicates</h2>
          {duplicates.data.map((d) => (
            <div key={d.id} className="flex flex-wrap items-center gap-2 rounded-md border p-3 text-sm">
              <span>
                Is <b>{d.lead.name}</b> ({d.lead.city}) the same business as <b>{d.other.name}</b> ({d.other.city})?
              </span>
              <Button size="sm" onClick={() => resolve(d.id, "merge")}>Merge</Button>
              <Button size="sm" variant="outline" onClick={() => resolve(d.id, "keep")}>Keep both</Button>
            </div>
          ))}
        </section>
      )}

      <section className="grid gap-2 overflow-x-auto">
        <h2 className="text-lg font-semibold">Leads</h2>
        <table className="w-full text-sm">
          <thead>
            <tr className="border-b text-left">
              <th className="p-2">Business</th>
              <th className="p-2">City</th>
              <th className="p-2">Status</th>
              <th className="p-2">Score</th>
            </tr>
          </thead>
          <tbody>
            {leads.data?.map((lead) => (
              <tr key={lead.id} className="border-b">
                <td className="p-2">
                  <Link className="underline" href={`/leads/${lead.id}`}>{lead.name}</Link>
                </td>
                <td className="p-2">{lead.city}</td>
                <td className="p-2">{lead.qualification.replace("_", " ")}</td>
                <td className="p-2">{lead.score ?? "—"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>
    </>
  );
}
