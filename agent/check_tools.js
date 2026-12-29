// npm run check: the agent's numbers must equal the CSVs and the phase 2 scores. No API key needed.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { flags, whatIf, runTool, _test } from "./tools.js";
const { D, risk, LAST } = _test;

const [head, ...rows] = readFileSync("data/dealer_month.csv", "utf8").trim().split(/\r?\n/).map(l => l.split(","));
const csv = rows.map(r => Object.fromEntries(head.map((h, j) => [h, r[j]])));
const idx = Object.fromEntries(D.dealers.map((d, i) => [d.dealer_id, i]));
let scored = 0, worst = 0;
for (const r of csv) {
  const i = idx[r.dealer_id], t = D.months.indexOf(r.month);
  // the CSV rounds limit use to 4 decimals, so a dealer at 90.002% shows as exactly 0.9 there; the dashboard and agent use the unrounded value
  if (+r.limit_use !== 0.9) assert.equal(flags(i, t).length, +r.flag_overdue_rising_3m + +r.flag_limit_use_90 + +r.flag_90p_share_10, `flags ${r.dealer_id} ${r.month}`);
  if (r.risk_90p_3m) assert.equal(risk(i, t), +r.risk_90p_3m);
}
D.dealers.forEach((d, i) => {                             // the live model with nothing changed = the published score
  const p = risk(i, LAST), w = whatIf(i).risk;
  if (p === -1) return assert.equal(w, -1, d.dealer_id);
  scored++; worst = Math.max(worst, Math.abs(w - p));
});
assert.ok(worst < 6e-4, `live score differs from the published one by ${worst}`);

const last = csv.filter(r => r.month === D.months[LAST]), hi = last.filter(r => r.model_flag === "1");
const got = runTool("list_dealers", { status: "above_threshold" });
assert.equal(got.matching.dealers, hi.length);
assert.equal(got.matching.balance, `₺${(hi.reduce((s, r) => s + +r.outstanding, 0) / 1e6).toFixed(hi.reduce((s, r) => s + +r.outstanding, 0) >= 1e8 ? 0 : 1)}M`);
const top = idx[got.rows[0].id];
assert.ok(whatIf(top, { days_late_change: -30 }).risk < whatIf(top).risk);
assert.throws(() => runTool("list_dealers", { region: "Mars" }), /must be one of/);
assert.throws(() => runTool("list_dealers", { month: "2027-06" }), /No data/);
assert.throws(() => runTool("get_dealer", { dealer: "Nobody" }), /No dealer/);
assert.throws(() => runTool("what_if", { dealer: "D001", payment_try: -5 }), /range/);
assert.throws(() => runTool("list_dealers", { constructor: "x" }), /Unknown input/);
console.log(`ok: ${csv.length} dealer-months match the CSV; ${scored} live scores within ${worst.toExponential(1)} of the published ones`);
