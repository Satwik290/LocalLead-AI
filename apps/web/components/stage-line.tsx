import { useEffect, useRef } from "react";
import { STAGES } from "@/components/stage-select";
import { label } from "@/lib/format";

/** Where a lead has got to. LOST is off the line: it joins only when the lead is lost. */
export function StageLine({ stage }: { stage: string }) {
  const line = stage === "LOST" ? ["NEW", "LOST"] : STAGES.filter((s) => s !== "LOST");
  const at = line.indexOf(stage);
  const list = useRef<HTMLOListElement>(null);
  // On a narrow screen the line scrolls: start where the lead is.
  useEffect(() => {
    const box = list.current;
    const here = box?.querySelector<HTMLElement>("[aria-current]");
    if (box && here) box.scrollLeft = here.offsetLeft - (box.clientWidth - here.clientWidth) / 2;
  }, [stage]);
  return (
    <ol ref={list} aria-label="Progress" className="stage-line relative">
      {line.map((s, i) => (
        <li key={s} aria-current={i === at ? "step" : undefined} data-state={i < at ? "done" : undefined}>
          {label(s)}
        </li>
      ))}
    </ol>
  );
}
