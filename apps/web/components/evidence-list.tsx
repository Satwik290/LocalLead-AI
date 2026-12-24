import type { Schema } from "@/lib/api";
import { day, label } from "@/lib/format";

type Evidence = Schema<"EvidenceOut">;

/** Everything here may come from a stranger's website, so it is only ever shown as text. */
export function EvidenceList({ items, numbers }: { items: Evidence[]; numbers: Map<string, number> }) {
  return (
    <ul className="grid gap-2 text-sm">
      {items.map((e) => (
        <li key={e.id} className="rounded-md border p-2 break-words">
          <p>
            <b>[{numbers.get(e.id)}]</b> {label(e.classification)} · {label(e.topic)} ·{" "}
            {day(e.created_at)}
          </p>
          <p>{e.claim}</p>
          {e.excerpt && <blockquote className="border-l-2 pl-2 italic">“{e.excerpt}”</blockquote>}
          <p className="text-muted-foreground">
            <Source url={e.source_url} fallback={e.source} />
            {e.pages_read.length > 0 && <> · pages read: {e.pages_read.join(", ")}</>}
            {e.based_on.length > 0 && (
              <> · based on {e.based_on.map((id) => `[${numbers.get(id) ?? "?"}]`).join(" ")}</>
            )}
          </p>
        </li>
      ))}
    </ul>
  );
}

function Source({ url, fallback }: { url: string | null; fallback: string }) {
  if (!url?.startsWith("https://") && !url?.startsWith("http://")) return <>{fallback}</>;
  return (
    <a className="underline" href={url} target="_blank" rel="noopener noreferrer">
      {url}
    </a>
  );
}
