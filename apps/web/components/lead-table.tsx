import Link from "next/link";
import type { Schema } from "@/lib/api";
import { label } from "@/lib/format";

export function LeadTable({ leads }: { leads?: Schema<"LeadOut">[] }) {
  return (
    <div className="overflow-x-auto">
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
          {leads?.map((lead) => (
            <tr key={lead.id} className="border-b">
              <td className="p-2">
                <Link className="underline" href={`/leads/${lead.id}`}>
                  {lead.name}
                </Link>
              </td>
              <td className="p-2">{lead.city}</td>
              <td className="p-2">{label(lead.qualification)}</td>
              <td className="p-2">{lead.score?.toFixed(2) ?? "—"}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
