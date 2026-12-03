import { useCallback, useEffect, useState } from "react";

export interface Daily {
  day: number;
  legit: number;
  legit_lost: number;
  abuse_attempts: number;
  abuse_created: number;
  spam: number;
  takeovers: number;
}

export interface Agent {
  proposed: number;
  rejected: number;
  rolled_back: number;
  live: number;
  legit_blocked: number;
  hits: number;
  by_kind: Record<string, number>;
  stopped_by_kind: Record<string, number>;
  examples: { source: string; state: string; reason: string; hits: number; legit_blocked: number }[];
}

export interface DesignResult {
  totals: Record<string, number>;
  legit_loss_share: number;
  privacy_loss_share: number;
  legit_challenge_share: number;
  abuse_created_share: number;
  spam_millions: number;
  eur_per_abusive_account: number;
  analyst_hours: number;
  takedown_accounts: number;
  takedown_legit: number;
  retrains: { scheduled: number; drift: number };
  latency_us_per_signup_p50: number;
  agent?: Agent;
}

export interface Gate {
  gate: string;
  value: number;
  ci?: [number, number];
  limit: string;
  pass: boolean;
}

export interface Tactic {
  day: number;
  campaign: number;
  kind: string;
  tactic: string;
  attempts: number;
  won: number;
  paused: boolean;
}

export interface Study {
  split: "dev" | "heldout";
  seeds: number[];
  machine: { cpu: string; python: string };
  designs: Record<string, DesignResult>;
  gates: { rows: Gate[]; pass: boolean };
  privacy_sweep: { device_salt_days: number; dp_epsilon: number | null; deployed: boolean; abuse_created: number; legit_loss_share: number; privacy_loss_share: number }[];
  daily: Record<string, Daily[]>;
  tactics: Record<string, Tactic[]>;
}

export interface Report {
  dev: Study | null;
  heldout: Study | null;
  labels: Record<string, string>;
}

export type Load = { state: "loading" } | { state: "error"; message: string } | { state: "ready"; report: Report };

export function useReport(url = "./data/report.json"): [Load, () => void] {
  const [load, setLoad] = useState<Load>({ state: "loading" });
  const [attempt, setAttempt] = useState(0);
  const retry = useCallback(() => {
    setLoad({ state: "loading" });
    setAttempt((a) => a + 1);
  }, []);
  useEffect(() => {
    let live = true;
    fetch(url)
      .then((r) => {
        if (!r.ok) throw new Error(`${url} answered ${r.status}`);
        return r.json() as Promise<Report>;
      })
      .then((report) => live && setLoad({ state: "ready", report }))
      .catch((e: unknown) => live && setLoad({ state: "error", message: e instanceof Error ? e.message : String(e) }));
    return () => {
      live = false;
    };
  }, [url, attempt]);
  return [load, retry];
}
