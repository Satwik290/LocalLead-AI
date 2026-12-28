import { label } from "@/lib/format";

/** The ten stages, in order; the server refuses any other. */
export const STAGES = [
  "NEW",
  "RESEARCHED",
  "QUALIFIED",
  "DRAFTED",
  "APPROVED",
  "CONTACTED",
  "REPLIED",
  "MEETING",
  "WON",
  "LOST",
];

export function StageSelect({
  name,
  value,
  onChange,
}: {
  name: string;
  value: string;
  onChange: (stage: string) => void;
}) {
  return (
    <select
      aria-label={name}
      className="h-9 rounded-md border bg-background px-2 text-sm"
      value={value}
      onChange={(e) => onChange(e.target.value)}
    >
      {STAGES.map((stage) => (
        <option key={stage} value={stage}>
          {label(stage)}
        </option>
      ))}
    </select>
  );
}
