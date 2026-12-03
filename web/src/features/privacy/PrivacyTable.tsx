import type { Study } from "../../shared/data/report";
import { int, pct } from "../../shared/format";
import s from "../designs/DesignTable.module.css";

export function PrivacyTable({ rows }: { rows: Study["privacy_sweep"] }) {
  if (!rows.length) return null;
  return (
    <div className={s.scroll}>
      <table className={s.table}>
        <caption className="sr-only">Detection under different privacy settings</caption>
        <thead>
          <tr>
            <th scope="col">Device fingerprint salt rotates every</th>
            <th scope="col">Noise on prefix counts (ε per count)</th>
            <th scope="col" className={s.num}>
              Abusive accounts opened
            </th>
            <th scope="col" className={s.num}>
              Real signups lost
            </th>
            <th scope="col" className={s.num}>
              VPN/Tor signups lost
            </th>
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={`${r.device_salt_days}-${r.dp_epsilon}`} className={r.deployed ? s.platform : undefined}>
              <td>
                {r.device_salt_days} days{r.deployed ? " (deployed)" : ""}
              </td>
              <td>{r.dp_epsilon === null ? "none, exact counts" : r.dp_epsilon}</td>
              <td className={s.num}>{int(r.abuse_created)}</td>
              <td className={s.num}>{pct(r.legit_loss_share, 2)}</td>
              <td className={s.num}>{pct(r.privacy_loss_share, 2)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
