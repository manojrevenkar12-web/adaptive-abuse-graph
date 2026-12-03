export const pct = (x: number, d = 1) => `${(100 * x).toFixed(d)}%`;
export const int = (x: number) => Math.round(x).toLocaleString("en");
export const millions = (x: number) => `${(x / 1e6).toFixed(1)}\u00a0M`;
