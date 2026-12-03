import { motion } from "framer-motion";
import type { Tactic } from "../../shared/data/report";
import { dur, ease } from "../../shared/theme/motion";
import s from "./TacticLane.module.css";

/** Each campaign's tactic changes, in order: what the attackers tried against this design. */
export function TacticLane({ rows }: { rows: Tactic[] }) {
  const byCampaign = new Map<number, Tactic[]>();
  for (const r of rows) {
    const list = byCampaign.get(r.campaign) ?? [];
    const prev = list[list.length - 1];
    if (!prev || prev.tactic !== r.tactic || prev.paused !== r.paused) list.push(r);
    byCampaign.set(r.campaign, list);
  }
  if (!byCampaign.size) return <p>No campaigns ran in this season.</p>;
  return (
    <ul className={s.lane}>
      {[...byCampaign.entries()].map(([cid, steps]) => (
        <motion.li key={cid} className={s.row} initial={{ opacity: 0, y: 6 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: dur.quick, ease, delay: Math.min(cid, 8) * 0.03 }}>
          <span className={s.who}>
            Campaign {cid}, {steps[0]?.kind === "takeover" ? "takeover" : "spam signups"}
          </span>
          <span className={s.steps}>
            {steps.map((st, i) => (
              <span key={st.day} className={s.step}>
                {i > 0 && <span className={s.arrow}>→ </span>}
                <span className={s.day}>day {st.day}</span>
                {st.paused ? <span className={s.paused}>paused, not profitable</span> : st.tactic}
              </span>
            ))}
          </span>
        </motion.li>
      ))}
    </ul>
  );
}
