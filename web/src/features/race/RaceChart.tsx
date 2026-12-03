import { useState } from "react";
import type { Daily } from "../../shared/data/report";
import { int } from "../../shared/format";
import s from "./RaceChart.module.css";

const W = 760;
const H = 260;
const M = { l: 52, r: 96, t: 12, b: 34 };

interface Series {
  key: string;
  name: string;
  color: string;
  rows: Daily[];
}

export function RaceChart({ series, burnIn }: { series: Series[]; burnIn: number }) {
  const [hover, setHover] = useState<number | null>(null);
  const days = series[0]?.rows.length ?? 0;
  if (!days) return null;
  const x = (d: number) => M.l + (d * (W - M.l - M.r)) / Math.max(1, days - 1);
  const max = Math.max(...series.flatMap((se) => se.rows.map((r) => r.spam)));
  const step = max > 2e6 ? 1e6 : max > 4e5 ? 2e5 : 1e5;
  const top = Math.max(step, Math.ceil(max / step) * step);
  const y = (v: number) => M.t + (H - M.t - M.b) * (1 - v / top);
  const ticks = Array.from({ length: top / step + 1 }, (_, i) => i * step);
  const fmt = (v: number) => (v >= 1e6 ? `${v / 1e6}M` : `${v / 1e3}k`);
  return (
    <div className={s.wrap}>
      <div className={s.legend}>
        {series.map((se) => (
          <span key={se.key} className={s.key}>
            <span className={s.swatch} style={{ background: se.color }} />
            {se.name}
          </span>
        ))}
      </div>
      <svg
        className={s.svg}
        viewBox={`0 0 ${W} ${H}`}
        role="img"
        aria-label="Spam messages delivered per day, status quo against the platform"
        onMouseLeave={() => setHover(null)}
        onMouseMove={(e) => {
          const box = e.currentTarget.getBoundingClientRect();
          const px = ((e.clientX - box.left) / box.width) * W;
          setHover(Math.max(0, Math.min(days - 1, Math.round(((px - M.l) / (W - M.l - M.r)) * (days - 1)))));
        }}
      >
        <rect className={s.burn} x={M.l} y={M.t} width={x(burnIn) - M.l} height={H - M.t - M.b} />
        <text className={s.axis} x={M.l + 6} y={M.t + 14}>
          burn-in: rules only
        </text>
        {ticks.map((t) => (
          <g key={t}>
            <line className={s.grid} x1={M.l} x2={W - M.r} y1={y(t)} y2={y(t)} />
            <text className={s.axis} x={M.l - 8} y={y(t) + 4} textAnchor="end">
              {fmt(t)}
            </text>
          </g>
        ))}
        {Array.from({ length: days }, (_, d) => d)
          .filter((d) => d % 5 === 0)
          .map((d) => (
            <text key={d} className={s.axis} x={x(d)} y={H - M.b + 18} textAnchor="middle">
              day {d}
            </text>
          ))}
        {hover !== null && <line x1={x(hover)} x2={x(hover)} y1={M.t} y2={H - M.b} stroke="var(--ink-muted)" strokeDasharray="3 3" />}
        {series.map((se) => {
          const d = se.rows.map((r, i) => `${i ? "L" : "M"}${x(i)},${y(r.spam)}`).join(" ");
          const last = se.rows[se.rows.length - 1];
          return (
            <g key={se.key}>
              <path className={s.line} d={d} fill="none" stroke={se.color} strokeWidth={2} pathLength={1} />
              {hover !== null && se.rows[hover] && <circle cx={x(hover)} cy={y(se.rows[hover].spam)} r={4.5} fill={se.color} stroke="var(--panel)" strokeWidth={2} />}
              {last && (
                <text x={x(days - 1) + 8} y={y(last.spam) + 4} fontSize={12} fill="var(--ink)">
                  {se.name.split(" ")[0]}
                </text>
              )}
            </g>
          );
        })}
      </svg>
      {hover !== null && (
        <div className={s.tip} style={{ left: `${(x(hover) / W) * 100}%`, top: `${(M.t / H) * 100 + 8}%` }}>
          Day {hover}: {series.map((se) => `${se.name.split(" ")[0]} ${int(se.rows[hover]?.spam ?? 0)}`).join(" · ")} spam
        </div>
      )}
    </div>
  );
}
