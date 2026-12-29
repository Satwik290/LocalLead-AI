"use client";

import Link from "next/link";
import { useSyncExternalStore } from "react";
import type { Schema } from "@/lib/api";
import { label } from "@/lib/format";

const never = () => () => {};

export function LeadTable({ leads }: { leads?: Schema<"LeadOut">[] }) {
  const last = useSyncExternalStore(never, () => sessionStorage.getItem("lead"), () => null);
  if (leads?.length === 0) {
    return <p className="panel text-muted-foreground">No leads yet. Add them from a campaign.</p>;
  }
  return (
    <div className="panel overflow-x-auto">
      <table className="w-full">
        <thead>
          <tr className="border-b-2 text-left text-sm text-muted-foreground">
            <th className="p-2 font-semibold">Business</th>
            <th className="hidden p-2 font-semibold sm:table-cell">City</th>
            <th className="p-2 font-semibold">Status</th>
            <th className="p-2 text-right font-semibold">Score</th>
          </tr>
        </thead>
        <tbody>
          {leads?.map((lead) => (
            <tr key={lead.id} aria-current={lead.id === last ? "true" : undefined} className="border-b last:border-0 hover:bg-accent aria-current:bg-accent aria-current:font-bold">
              <td className="p-2">
                <span className="flex items-center gap-3">
                  <Dot score={lead.score} />
                  <span>
                    <Link className="font-bold hover:underline" href={`/leads/${lead.id}`}>
                      {lead.name}
                    </Link>
                    <span className="block text-xs font-normal text-muted-foreground sm:hidden">{lead.city}</span>
                  </span>
                </span>
              </td>
              <td className="hidden p-2 sm:table-cell">{lead.city}</td>
              <td className="p-2">{label(lead.qualification)}</td>
              <td className="p-2 text-right text-lg font-extrabold">{lead.score?.toFixed(2) ?? "—"}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function Dot({ score }: { score?: number | null }) {
  const size = score == null ? 16 : 8 + (score / 100) ** 3 * 18;
  return (
    <span aria-hidden className="grid w-7 shrink-0 place-items-center">
      <span
        style={{ width: size, height: size }}
        className={`rounded-full ${score == null ? "border-2 border-dashed border-muted-foreground" : "bg-primary"}`}
      />
    </span>
  );
}
