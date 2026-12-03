import type { Agent } from "../../shared/data/report";
import { int } from "../../shared/format";
import s from "./AgentPanel.module.css";

const STATE: Record<string, string> = { rejected: "Rejected", rolled_back: "Rolled back", live: "Live", canary: "Canary" };

export function AgentPanel({ gated, ungated }: { gated: Agent; ungated?: Agent }) {
  return (
    <>
      <div className={s.grid}>
        {ungated && (
          <div className={s.figure}>
            <div className={s.n}>{int(ungated.legit_blocked)}</div>
            <div className={s.l}>real signups blocked when every rule the model wrote went live</div>
          </div>
        )}
        <div className={s.figure}>
          <div className={s.n}>{int(gated.legit_blocked)}</div>
          <div className={s.l}>real signups blocked behind the checks</div>
          <div className={s.funnel}>
            {gated.proposed} rules proposed, {gated.rejected} rejected, {gated.rolled_back} rolled back, {gated.live} live
          </div>
        </div>
      </div>
      <ul className={s.log} aria-label="Rules the agent proposed, with the code's decision">
        {gated.examples.slice(0, 8).map((e, i) => (
          <li key={i}>
            <span className={`${s.state} ${s[e.state] ?? ""}`}>{STATE[e.state] ?? e.state}</span>
            <span>
              {e.source}
              {e.reason ? `: ${e.reason}` : e.hits ? `: blocked ${int(e.hits)} signups` : ""}
            </span>
          </li>
        ))}
      </ul>
    </>
  );
}
