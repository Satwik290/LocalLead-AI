import type { Schema } from "@/lib/api";
import { day, label } from "@/lib/format";

type Evidence = Schema<"EvidenceOut">;

/** Everything here may come from a stranger's website, so it is only ever shown as text. */
export function EvidenceList({
  items,
  numbers,
  gaps = [],
}: {
  items: Evidence[];
  numbers: Map<string, number>;
  gaps?: string[];
}) {
  return (
    <ul className="stops text-sm">
      {items.map((e) => (
        <li key={e.id} data-kind={e.classification.toLowerCase()} className="break-words">
          <p className="text-muted-foreground">
            <b>[{numbers.get(e.id)}]</b> {label(e.classification)} · {label(e.topic)} ·{" "}
            {day(e.created_at)}
          </p>
          <p className="text-base font-bold">{e.claim}</p>
          {e.excerpt && <blockquote className="my-1 rounded-md border border-border bg-muted px-3 py-1.5 italic">“{e.excerpt}”</blockquote>}
          <p className="text-muted-foreground">
            <Source url={e.source_url} fallback={e.source} />
            {e.pages_read.length > 0 && <> · pages read: {e.pages_read.join(", ")}</>}
            {e.based_on.length > 0 && (
              <> · based on {e.based_on.map((id) => `[${numbers.get(id) ?? "?"}]`).join(" ")}</>
            )}
          </p>
        </li>
      ))}
      {gaps.map((gap) => (
        <li key={gap} data-kind="missing" className="text-muted-foreground">
          <p>Not found</p>
          <p className="text-base font-bold">{gap}</p>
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
