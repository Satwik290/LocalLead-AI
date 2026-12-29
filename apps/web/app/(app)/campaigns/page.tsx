"use client";

import SplitText from "@/components/SplitText";
import Link from "next/link";
import { useState } from "react";
import { Choice, Field, Problem } from "@/components/field";
import { Button } from "@/components/ui/button";
import { api, type Schema } from "@/lib/api";
import { useLoad, words } from "@/lib/use-load";

export default function Campaigns() {
  const campaigns = useLoad<Schema<"CampaignOut">[]>("/campaigns");
  const services = useLoad<Schema<"ServiceOut">[]>("/service-profiles");
  const [problem, setProblem] = useState("");

  async function create(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const f = new FormData(form);
    try {
      await api("/campaigns", {
        method: "POST",
        body: {
          name: f.get("name"),
          objective: f.get("objective"),
          city: f.get("city"),
          categories: words(f.get("categories")),
          service_profile_id: f.get("service_profile_id"),
          target_count: Number(f.get("target_count")),
          min_score: Number(f.get("min_score")),
          budget_usd: f.get("budget_usd"),
        },
      });
      form.reset();
      setProblem("");
      campaigns.reload();
    } catch (e) {
      setProblem((e as Error).message);
    }
  }

  return (
    <>
      <SplitText tag="h1" text="Campaigns" textAlign="left" trigger="load" splitType="words, chars" delay={25} duration={0.6} />
      <Problem message={campaigns.error} />
      <div className="grid items-start gap-6 lg:grid-cols-[minmax(0,1fr)_26rem]">
      <ul className="grid gap-2">
        {campaigns.data?.map((c) => (
          <li key={c.id} className="panel">
            <Link className="font-medium underline" href={`/campaigns/${c.id}`}>
              {c.name}
            </Link>
            <span className="text-sm text-muted-foreground"> · {c.city}</span>
          </li>
        ))}
      </ul>
      {services.data?.length === 0 ? (
        <p>
          <Link className="underline" href="/services">
            Add a service
          </Link>{" "}
          before creating a campaign.
        </p>
      ) : (
        <form onSubmit={create} className="panel grid gap-3">
          <h2 className="text-xl font-extrabold">New campaign</h2>
          <Field label="Campaign name" name="name" required maxLength={200} />
          <Field label="Objective" name="objective" />
          <Field label="City" name="city" required maxLength={100} />
          <Field label="Categories (comma separated)" name="categories" required />
          <Choice label="Service offered" name="service_profile_id" required>
            {services.data?.map((s) => (
              <option key={s.id} value={s.id}>
                {s.name}
              </option>
            ))}
          </Choice>
          <Field label="Leads per run" name="target_count" type="number" min={1} max={100} defaultValue={25} />
          <Field label="Minimum score to qualify" name="min_score" type="number" min={0} max={100} defaultValue={70} />
          <Field label="AI budget (USD)" name="budget_usd" type="number" min={0.1} max={10} step={0.1} defaultValue={2} />
          <Problem message={problem} />
          <Button type="submit">Create campaign</Button>
        </form>
      )}
      </div>
    </>
  );
}
