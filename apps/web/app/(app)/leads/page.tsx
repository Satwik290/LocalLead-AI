"use client";

import { Problem } from "@/components/field";
import { LeadTable } from "@/components/lead-table";
import type { Schema } from "@/lib/api";
import { useLoad } from "@/lib/use-load";

export default function Leads() {
  const leads = useLoad<Schema<"LeadOut">[]>("/leads");
  return (
    <>
      <h1 className="text-3xl font-extrabold">Leads</h1>
      <Problem message={leads.error} />
      <LeadTable leads={leads.data} />
    </>
  );
}
