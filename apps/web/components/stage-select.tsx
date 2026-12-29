import { useState } from "react";
import { Button } from "@/components/ui/button";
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

export const STAGE_COLOURS = ["#fff6dc", "#7fb8ff", "#9cf06a", "#ff8fd0", "#ffd23f", "#c3a6ff", "#5fe0d0", "#ff9d5c", "#9cf06a", "#8d8a7e"];

/**
 * Nothing moves until the Move button: arrow keys change a select at every step.
 * Give it `key={value}` so it starts again from the saved stage.
 */
export function StageSelect({
  name,
  moveName,
  value,
  onMove,
  focus,
}: {
  name: string;
  moveName: string;
  value: string;
  onMove: (stage: string) => Promise<void>;
  focus?: boolean;
}) {
  const [chosen, setChosen] = useState(value);
  const [busy, setBusy] = useState(false);
  return (
    <form
      className="flex flex-wrap items-center gap-2"
      onSubmit={async (event) => {
        event.preventDefault();
        setBusy(true);
        await onMove(chosen);
        setChosen(value); // a refused move goes back; a saved one remounts with the new stage
        setBusy(false);
      }}
    >
      <select
        aria-label={name}
        autoFocus={focus}
        className="h-9 rounded-md border bg-card px-2 text-sm"
        value={chosen}
        onChange={(e) => setChosen(e.target.value)}
      >
        {STAGES.map((stage) => (
          <option key={stage} value={stage}>
            {label(stage)}
          </option>
        ))}
      </select>
      {chosen !== value && (
        <Button type="submit" size="sm" disabled={busy} aria-label={moveName}>
          Move
        </Button>
      )}
    </form>
  );
}
