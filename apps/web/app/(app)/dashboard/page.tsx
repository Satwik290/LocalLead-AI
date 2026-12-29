"use client";

import SplitText from "@/components/SplitText";
import Link from "next/link";
import { Problem } from "@/components/field";
import { Headline } from "@/components/headline";
import { Pipeline } from "@/components/pipeline";
import type { Schema } from "@/lib/api";
import { label } from "@/lib/format";
import { useLoad } from "@/lib/use-load";

export default function Dashboard() {
  const { data, error } = useLoad<Schema<"DashboardOut">>("/dashboard");
  const leads = useLoad<Schema<"LeadOut">[]>("/leads");
  if (!data) return <Problem message={error} />;
  const stats: [string, string | number][] = [
    ["Leads", data.leads],
    ["Businesses researched", data.researched],
    ["Average score", data.average_score?.toFixed(2) ?? "—"],
    ["Estimated AI cost", `$${Number(data.ai_cost_usd).toFixed(4)}`],
    ...Object.entries(data.by_status).map(([k, v]): [string, number] => [label(k), v]),
  ];
  return (
    <>
      <SplitText tag="h1" text="Dashboard" textAlign="left" trigger="load" splitType="words, chars" delay={25} duration={0.6} />
      {!!leads.data?.length && <Headline leads={leads.data} />}
      <dl className="panel grid grid-cols-2 gap-x-6 gap-y-5 md:grid-cols-3">
        {stats.map(([name, value]) => (
          <div key={name} data-testid={`stat-${name}`} className="min-w-0">
            <dt className="text-sm text-muted-foreground">{name}</dt>
            <dd className="stat">{value}</dd>
          </div>
        ))}
      </dl>
      {!!leads.data?.length && <Pipeline leads={leads.data} />}
      <section className="panel grid gap-2">
        <h2 className="text-xl font-extrabold">Recent campaigns</h2>
        {data.campaigns.length === 0 && (
          <Link className="underline" href="/services">
            Start by describing a service you sell
          </Link>
        )}
        {data.campaigns.map((c) => (
          <Link key={c.id} className="underline" href={`/campaigns/${c.id}`}>
            {c.name} · {c.city}
          </Link>
        ))}
      </section>
    </>
  );
}
