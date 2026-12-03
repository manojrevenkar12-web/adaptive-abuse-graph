import { useState } from "react";
import { AgentPanel } from "../features/agent/AgentPanel";
import { DesignTable } from "../features/designs/DesignTable";
import { PrivacyTable } from "../features/privacy/PrivacyTable";
import { RaceChart } from "../features/race/RaceChart";
import { TacticLane } from "../features/race/TacticLane";
import { type Report, type Study, useReport } from "../shared/data/report";
import { millions, pct } from "../shared/format";
import { Empty, ErrorState, Loading } from "../shared/ui/states";
import s from "./App.module.css";

type Split = "heldout" | "dev";
type Side = "rules" | "platform";

function Toggle<T extends string>({ label, value, options, onChange }: { label: string; value: T; options: { id: T; name: string; disabled?: boolean }[]; onChange: (v: T) => void }) {
  return (
    <div className={s.toggle} role="group" aria-label={label}>
      {options.map((o) => (
        <button key={o.id} type="button" aria-pressed={value === o.id} disabled={o.disabled} onClick={() => onChange(o.id)}>
          {o.name}
        </button>
      ))}
    </div>
  );
}

function Gates({ study }: { study: Study }) {
  return (
    <ul className={s.gates} aria-label="Release gates for the platform">
      {study.gates.rows.map((g) => (
        <li key={g.gate} className={s.gate}>
          <svg width="14" height="14" viewBox="0 0 14 14" aria-hidden="true" className={g.pass ? s.pass : s.fail}>
            {g.pass ? <path d="M2 7.5l3 3 7-7" fill="none" stroke="currentColor" strokeWidth="2" /> : <path d="M3 3l8 8M11 3l-8 8" fill="none" stroke="currentColor" strokeWidth="2" />}
          </svg>
          <span className={g.pass ? s.pass : s.fail}>{g.pass ? "Pass" : "Fail"}</span>
          <span>
            {g.gate}: {g.ci ? `${pct(g.value, 0)} less` : pct(g.value)} (limit {g.limit})
          </span>
        </li>
      ))}
    </ul>
  );
}

function Hero({ study }: { study: Study }) {
  const p = study.designs.platform;
  const r = study.designs.rules;
  if (!p || !r) return null;
  return (
    <section className={s.hero} aria-labelledby="claim">
      <h1 id="claim" className={s.claim}>
        Spam delivered fell from {millions(r.totals.spam ?? 0)} to <em>{millions(p.totals.spam ?? 0)}</em> without asking VPN and Tor users who they are.
      </h1>
      <p className={s.lede}>
        Real VPN and Tor signups lost: {pct(p.privacy_loss_share)} against {pct(r.privacy_loss_share)} under the status quo. Account takeovers: {p.totals.takeovers} against{" "}
        {r.totals.takeovers}. Attackers adapted to both.
      </p>
      <Gates study={study} />
    </section>
  );
}

function Console({ report }: { report: Report }) {
  const [split, setSplit] = useState<Split>(report.heldout ? "heldout" : "dev");
  const [side, setSide] = useState<Side>("platform");
  const study = report[split];
  const dev = report.dev;
  const daily = study?.daily ?? {};
  return (
    <main className={s.page}>
      <header className={s.top}>
        <div>
          <div className={s.title}>Adaptive abuse lab</div>
          <div className={s.sub}>A simulated privacy-first mail service: signups, spam and account takeovers, with attackers that adapt every day.</div>
        </div>
        <Toggle
          label="Split"
          value={split}
          onChange={setSplit}
          options={[
            { id: "heldout", name: "Held-out", disabled: !report.heldout },
            { id: "dev", name: "Development", disabled: !report.dev },
          ]}
        />
      </header>
      {!study ? (
        <Empty title="This split has not run yet">
          Run <code>aag run {split}</code>, then <code>aag report</code>.
        </Empty>
      ) : (
        <>
          <Hero study={study} />
          <section className={`${s.card}`} aria-labelledby="race">
            <h2 id="race" className="sr-only">
              Spam per day
            </h2>
            <RaceChart
              burnIn={6}
              series={[
                { key: "rules", name: "Status quo", color: "var(--status-quo)", rows: daily.rules ?? [] },
                { key: "platform", name: "Platform", color: "var(--platform)", rows: daily.platform ?? [] },
              ]}
            />
            <div className={s.laneHead}>
              <h3>What the attackers switched to (first seed)</h3>
              <Toggle
                label="Design"
                value={side}
                onChange={setSide}
                options={[
                  { id: "platform", name: "Against the platform" },
                  { id: "rules", name: "Against the status quo" },
                ]}
              />
            </div>
            <TacticLane key={side} rows={study.tactics[side] ?? []} />
          </section>
          <section className={s.section} aria-labelledby="designs">
            <h2 id="designs">Every design, same traffic</h2>
            <p className={s.note}>Seeds {study.seeds.join(", ")}, days after the burn-in. Real users are identical in every row; attackers differ because they adapt.</p>
            <DesignTable study={study} labels={report.labels} />
          </section>
          {study.designs.platform?.agent && (
            <section className={s.section} aria-labelledby="agent">
              <h2 id="agent">A model writes blocking rules; code decides</h2>
              <p className={s.note}>Every rule is checked for shared VPN, Tor and carrier-NAT prefixes, backtested on three days of traffic, run on a 10% canary and rolled back on real-looking hits.</p>
              <AgentPanel gated={study.designs.platform.agent} ungated={study.designs.platform_no_gate?.agent} />
            </section>
          )}
          {dev && dev.privacy_sweep.length > 0 && (
            <section className={s.section} aria-labelledby="privacy">
              <h2 id="privacy">What privacy costs detection</h2>
              <p className={s.note}>The platform on the first development seed, with the device salt and the noise on prefix counts changed one at a time.</p>
              <PrivacyTable rows={dev.privacy_sweep} />
            </section>
          )}
        </>
      )}
      <p className={s.limits}>
        Everything here is simulated: users, attackers, their costs and the content filter. Attackers choose tactics by probing each design; their economics are assumptions in config/attackers.yml. The
        agent's planner is simulated with known error rates. Laplace noise is applied per count; repeated releases compose and are not a formal privacy guarantee for the whole system.
      </p>
    </main>
  );
}

export function App() {
  const [load, retry] = useReport();
  if (load.state === "loading")
    return (
      <main className={s.page}>
        <Loading />
      </main>
    );
  if (load.state === "error")
    return (
      <main className={s.page}>
        <ErrorState message={load.message} onRetry={retry} />
      </main>
    );
  return <Console report={load.report} />;
}
