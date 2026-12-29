"use client";

import SplitText from "@/components/SplitText";
import { Problem } from "@/components/field";
import { LeadTable } from "@/components/lead-table";
import type { Schema } from "@/lib/api";
import { useLoad } from "@/lib/use-load";

export default function Leads() {
  const leads = useLoad<Schema<"LeadOut">[]>("/leads");
  return (
    <>
      <SplitText tag="h1" text="Leads" textAlign="left" trigger="load" splitType="words, chars" delay={25} duration={0.6} />
      <Problem message={leads.error} />
      <LeadTable leads={leads.data} />
    </>
  );
}
