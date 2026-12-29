/** The research agent's work on one business, lit from the events it really sent. */
const NODES = ["Pick a business", "Read the website", "Check the proof", "Score it", "You approve"];
// The node each event shows the agent working on.
const WORKING: Record<string, number> = {
  lead_started: 1,
  lead_retry: 1,
  page_read: 1,
  evidence_rejected: 2,
  lead_scored: 4,
};

export function AgentGraph({ event, finished }: { event: string; finished: boolean }) {
  const at = finished ? 4 : (WORKING[event] ?? -1);
  return (
    <ol aria-label="Agent steps" className="agent-graph">
      {NODES.map((name, i) => {
        const state = i < at ? "done" : i > at ? "waiting" : i === 4 ? "your turn" : "working";
        return (
          <li key={name} data-state={state}>
            <b>{name}</b>
            <span>{state}</span>
          </li>
        );
      })}
    </ol>
  );
}
