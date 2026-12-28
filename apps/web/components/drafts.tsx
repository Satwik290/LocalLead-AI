"use client";

import { useState } from "react";
import { Field, Problem } from "@/components/field";
import { Button } from "@/components/ui/button";
import { api, type Schema } from "@/lib/api";
import { useLoad } from "@/lib/use-load";

type Draft = Schema<"DraftOut">;

export function Drafts({ leadId, numbers }: { leadId: string; numbers: Map<string, number> }) {
  const found = useLoad<Schema<"LeadDraftsOut">>(`/leads/${leadId}/drafts`);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState("");

  async function act(path: string, method: string, body?: unknown) {
    setBusy(true);
    setProblem("");
    try {
      await api(path, { method, body });
    } catch (e) {
      setProblem((e as Error).message);
    }
    // Also after a refusal: the reason may be that this screen is out of date.
    await found.reload();
    setBusy(false);
  }

  if (!found.data) return <Problem message={found.error} />;
  const { opportunity, drafts } = found.data;
  const cite = (ids: string[]) => ids.map((i) => `[${numbers.get(i) ?? "?"}]`).join(" ") || "none";
  const create = (channel: string) => act(`/leads/${leadId}/drafts`, "POST", { channel });
  return (
    <section className="grid gap-3">
      {opportunity && (
        <>
          <h2 className="text-lg font-semibold">Opportunity: {opportunity.service}</h2>
          <p className="text-sm">Observed on their website: {cite(opportunity.observed)}</p>
          <p className="text-sm">Inferred, not seen or concluded: {cite(opportunity.inferred)}</p>
        </>
      )}
      <div className="flex flex-wrap gap-2">
        <Button disabled={busy} onClick={() => create("email")}>
          Draft email
        </Button>
        <Button variant="outline" disabled={busy} onClick={() => create("message")}>
          Draft phone message
        </Button>
      </div>
      <Problem message={problem} />
      {drafts.map((d) => (
        <DraftCard key={d.id} draft={d} busy={busy} act={act} cites={cite(d.evidence_ids)} />
      ))}
    </section>
  );
}

function DraftCard({
  draft,
  busy,
  act,
  cites,
}: {
  draft: Draft;
  busy: boolean;
  act: (path: string, method: string, body?: unknown) => Promise<void>;
  cites: string;
}) {
  const [subject, setSubject] = useState(draft.subject ?? "");
  const [body, setBody] = useState(draft.body);
  const [recipient, setRecipient] = useState(draft.recipient ?? "");
  const changed =
    subject !== (draft.subject ?? "") ||
    body !== draft.body ||
    recipient !== (draft.recipient ?? "");
  const path = `/drafts/${draft.id}`;
  return (
    <div className="grid gap-2 rounded-md border p-3 text-sm">
      <p>
        <b>{draft.channel === "email" ? "Email" : "Phone message"}</b> · version {draft.version} ·
        uses evidence {cites}
      </p>
      <Field label="Recipient" value={recipient} onChange={(e) => setRecipient(e.target.value)} />
      {draft.channel === "email" && (
        <Field label="Subject" value={subject} onChange={(e) => setSubject(e.target.value)} />
      )}
      <Field
        label="Message"
        area
        value={body}
        onChange={(e) => setBody((e.target as unknown as HTMLTextAreaElement).value)}
      />
      <div className="flex flex-wrap items-center gap-2">
        {changed ? (
          <Button
            disabled={busy}
            onClick={() =>
              act(path, "PUT", { subject: subject || null, body, recipient: recipient || null })
            }
          >
            Save changes
          </Button>
        ) : draft.sent ? (
          <p role="status">Simulated send recorded. Nothing was sent to anyone.</p>
        ) : draft.approved ? (
          <>
            <p>Approved</p>
            <Button disabled={busy} onClick={() => act(`${path}/send`, "POST")}>
              Simulate send
            </Button>
          </>
        ) : (
          <>
            <Button
              disabled={busy || !draft.recipient}
              onClick={() => act(`${path}/approve`, "POST")}
            >
              Approve
            </Button>
            {!draft.recipient && <p>Add a recipient to approve.</p>}
          </>
        )}
      </div>
    </div>
  );
}
