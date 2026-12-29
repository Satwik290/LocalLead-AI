"use client";

import SplitText from "@/components/SplitText";
import Link from "next/link";
import { Problem } from "@/components/field";
import type { Schema } from "@/lib/api";
import { useLoad } from "@/lib/use-load";

export default function DraftsPage() {
  const found = useLoad<Schema<"DraftOut">[]>("/drafts");
  if (!found.data) return <Problem message={found.error} />;
  return (
    <>
      <SplitText tag="h1" text="Drafts and approvals" textAlign="left" trigger="load" splitType="words, chars" delay={25} duration={0.6} />
      <p className="text-sm">Sending is simulated: nothing is ever delivered.</p>
      {found.data.length === 0 && <p>No drafts yet. Open a researched lead to write one.</p>}
      {found.data.map((d) => (
        <section key={d.id} className="panel grid gap-1 text-sm break-words">
          <h2 className="font-semibold">
            <Link className="underline" href={`/leads/${d.lead_id}`}>
              {d.lead_name}
            </Link>
          </h2>
          <p>
            {d.channel === "email" ? "Email" : "Phone message"} · version {d.version} ·{" "}
            {d.sent ? "Send simulated" : d.approved ? "Approved" : "Not approved"}
          </p>
          <p>{d.recipient ?? "No recipient"}</p>
          {d.subject && <p>{d.subject}</p>}
          <p className="whitespace-pre-wrap">{d.body}</p>
        </section>
      ))}
    </>
  );
}
