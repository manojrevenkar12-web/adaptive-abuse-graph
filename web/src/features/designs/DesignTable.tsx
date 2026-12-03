import type { Study } from "../../shared/data/report";
import { int, millions, pct } from "../../shared/format";
import s from "./DesignTable.module.css";

const MAIN = ["rules", "model", "graph", "platform"];

export function DesignTable({ study, labels }: { study: Study; labels: Record<string, string> }) {
  const base = study.designs.rules;
  if (!base) return null;
  const names = Object.keys(study.designs);
  const groups = [
    { title: "", rows: names.filter((n) => MAIN.includes(n)) },
    { title: "Ablations: the platform with one part removed", rows: names.filter((n) => !MAIN.includes(n)) },
  ];
  const rel = (v: number, b: number) => (b ? v / b - 1 : 0);
  return (
    <div className={s.scroll}>
      <table className={s.table}>
        <caption className="sr-only">Every design on the same simulated traffic</caption>
        <thead>
          <tr>
            <th scope="col">Design</th>
            <th scope="col" className={s.num}>
              Spam delivered
            </th>
            <th scope="col" className={s.num}>
              vs status quo
            </th>
            <th scope="col" className={s.num}>
              Account takeovers
            </th>
            <th scope="col" className={s.num}>
              Real signups lost
            </th>
            <th scope="col" className={s.num}>
              VPN/Tor signups lost
            </th>
            <th scope="col" className={s.num}>
              Analyst hours
            </th>
          </tr>
        </thead>
        <tbody>
          {groups.map((g) => [
            g.title ? (
              <tr key={g.title} className={s.group}>
                <td colSpan={7}>{g.title}</td>
              </tr>
            ) : null,
            ...g.rows.map((n) => {
              const d = study.designs[n];
              if (!d) return null;
              const r = rel(d.totals.spam ?? 0, base.totals.spam ?? 0);
              return (
                <tr key={n} className={n === "platform" ? s.platform : undefined}>
                  <td>{labels[n] ?? n}</td>
                  <td className={s.num}>{millions(d.totals.spam ?? 0)}</td>
                  <td className={`${s.num} ${n === "rules" ? "" : r < 0 ? s.better : s.worse}`}>{n === "rules" ? "" : `${r > 0 ? "+" : ""}${Math.round(100 * r)}%`}</td>
                  <td className={s.num}>{int(d.totals.takeovers ?? 0)}</td>
                  <td className={s.num}>{pct(d.legit_loss_share)}</td>
                  <td className={s.num}>{pct(d.privacy_loss_share)}</td>
                  <td className={s.num}>{int(d.analyst_hours)}</td>
                </tr>
              );
            }),
          ])}
        </tbody>
      </table>
    </div>
  );
}
