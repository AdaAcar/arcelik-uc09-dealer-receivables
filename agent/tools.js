// The agent's tools: they read the dashboard's own data (data.js, model.js) and run the phase 2 risk model.
// Every number in a chat answer comes from here. Definitions match dashboard.html; check_tools.js verifies that.
import { readFileSync } from "node:fs";
import { join } from "node:path";

const read = f => readFileSync(join(process.cwd(), f), "utf8");
const bundle = f => { const s = read(f); return JSON.parse(s.slice(s.indexOf("=") + 1).trim().replace(/;$/, "")); };
const D = bundle("data.js"), MD = bundle("model.js"), RM = JSON.parse(read("agent/risk_model.json"));
const S = D.series, LAST = D.months.length - 1, THR = MD.cost.thr;
const uniq = k => [...new Set(D.dealers.map(d => d[k]))];

// ---------- formatting: the model quotes these strings, so it never has to round ----------
const money = v => {
  const a = Math.abs(v), s = v < 0 ? "−" : "";
  return a >= 1e9 ? `${s}₺${(a / 1e9).toFixed(2)}bn` : a >= 1e6 ? `${s}₺${(a / 1e6).toFixed(a >= 1e8 ? 0 : 1)}M` : a >= 1e3 ? `${s}₺${Math.round(a / 1e3)}k` : `${s}₺${Math.round(a)}`;
};
const pct = (v, dp = 0) => `${(v * 100).toFixed(dp)}%`;
const chance = r => r == null ? "no score" : r === -1 ? "already 90+" : pct(r, 1);
const day = d => new Date(Date.UTC(2024, 0, 1) + d * 864e5).toISOString().slice(0, 10);

// ---------- measures, as in dashboard.html ----------
const g = (f, i, t) => S[f][i][t];
const out = (i, t) => g("outstanding", i, t);
const od = (i, t) => out(i, t) - g("not_due", i, t);
const use = (i, t) => out(i, t) / g("credit_limit", i, t);
const unsec = (i, t) => Math.max(0, out(i, t) - g("collateral", i, t));
const dso = (i, t) => g("sales_3m", i, t) ? out(i, t) / g("sales_3m", i, t) * g("days_3m", i, t) : 0;
const risk = (i, t) => MD.risk[i][t];                     // null: no score · -1: already 90+ · else chance
export function flags(i, t) {
  const o = t >= 3 ? [3, 2, 1, 0].map(k => od(i, t - k)) : null, f = [];
  if (o && o[3] >= 250000 && [0, 1, 2].every(j => o[j + 1] > o[j] && o[j + 1] >= o[j] * 1.05)) f.push("overdue rising 3 months in a row");
  if (use(i, t) > 0.9) f.push("credit limit use above 90%");
  if (out(i, t) > 0 && g("od_90p", i, t) / out(i, t) > 0.1) f.push("90+ days overdue above 10% of balance");
  return f;
}
const above = (i, t) => risk(i, t) != null && risk(i, t) >= THR;
const STATUS = {
  all: () => true, above_threshold: above, already_90p: (i, t) => risk(i, t) === -1,
  flagged: (i, t) => flags(i, t).length > 0, act: (i, t) => flags(i, t).length >= 2,
  needs_follow_up: (i, t) => flags(i, t).length > 0 || above(i, t) || risk(i, t) === -1,
};
const atStake = (i, t) => { const r = risk(i, t); return r == null ? 0 : (r === -1 ? 1 : r) * unsec(i, t); };
const SORT = { chance: risk, balance: out, overdue: od, overdue_90p: (i, t) => g("od_90p", i, t), limit_use: use, not_covered: unsec, bad_debt_at_stake: atStake };
const SRC = { data: "dealer_month data (data.js)", risk: "phase 2 risk model scores (model.js)", seg: "payment segments (model.js)", act: "action model (model.js)", log: "collections log (data.js)" };

const monthIdx = m => {
  if (m == null) return LAST;
  const t = D.months.indexOf(m);
  if (t < 0) throw new Error(`No data for month ${m}. The data covers ${D.months[0]} to ${D.months[LAST]}.`);
  return t;
};
const idsFor = a => D.dealers.map((_, i) => i).filter(i => {
  const d = D.dealers[i];
  return (!a.region || d.region === a.region) && (!a.brand || d.brand === a.brand) && (!a.tier || d.tier === a.tier) &&
    (!a.terms_days || d.payment_terms_days === a.terms_days) && (!a.segment || MD.seg.of[i] === a.segment);
});
const totals = (I, t) => {
  const sum = f => I.reduce((s, i) => s + f(i, t), 0), b = sum(out), o = sum(od), n90 = sum((i, k) => g("od_90p", i, k));
  return { dealers: I.length, balance: money(b), overdue: money(o), overdue_share: pct(b ? o / b : 0, 1), overdue_90p: money(n90), overdue_90p_share: pct(b ? n90 / b : 0, 1),
    not_covered_by_collateral: money(sum(unsec)), dealers_above_risk_threshold: I.filter(i => above(i, t)).length, dealers_already_90p: I.filter(i => risk(i, t) === -1).length,
    dealers_flagged_by_rules: I.filter(i => flags(i, t).length).length, dealers_marked_act: I.filter(i => flags(i, t).length >= 2).length };
};
const fold = s => s.toLocaleLowerCase("tr").replace(/ı/g, "i").normalize("NFD").replace(/[\u0300-\u036f]/g, "");
function findDealer(q) {
  const k = fold(q.trim()), names = D.dealers.map(d => fold(d.dealer_name));
  let hit = D.dealers.flatMap((d, i) => fold(d.dealer_id) === k || names[i] === k ? [i] : []);
  if (!hit.length && k) hit = names.flatMap((n, i) => n.includes(k) ? [i] : []);
  if (hit.length === 1) return hit[0];
  if (!hit.length) throw new Error(`No dealer matches "${q}". There are ${D.dealers.length} dealers, D001 to D${D.dealers.length}.`);
  throw new Error(`"${q}" matches ${hit.length} dealers; ask which one: ${hit.slice(0, 10).map(i => `${D.dealers[i].dealer_id} ${D.dealers[i].dealer_name} (${D.dealers[i].city})`).join("; ")}`);
}

// ---------- the phase 2 risk model itself ----------
function score(x) {
  const logit = x.reduce((s, v, j) => s + (v - RM.mean[j]) / RM.scale[j] * RM.coef[j], RM.intercept);
  if (!RM.platt) return 1 / (1 + Math.exp(-logit));
  const p = Math.min(1 - 1e-4, Math.max(1e-4, 1 / (1 + Math.exp(-logit))));
  return 1 / (1 + Math.exp(-(RM.platt[0] * Math.log(p / (1 - p)) + RM.platt[1])));
}
const BUCKETS = ["od_90p", "od_61_90", "od_31_60", "od_0_30", "not_due"];    // a payment clears the oldest debt first
export function whatIf(i, { payment_try = 0, credit_limit_try, extra_collateral_try = 0, days_late_change = 0 } = {}) {
  const t = LAST, b = Object.fromEntries(BUCKETS.map(k => [k, g(k, i, t)]));
  let left = payment_try;
  for (const k of BUCKETS) { const p = Math.min(left, b[k]); b[k] -= p; left -= p; }
  const o = Math.max(0, out(i, t) - payment_try), lim = credit_limit_try ?? g("credit_limit", i, t), coll = g("collateral", i, t) + extra_collateral_try;
  const x = [...RM.x[D.dealers[i].dealer_id]], set = (f, v) => { x[RM.features.indexOf(f)] = v; }, d = Math.max(o, 1);
  const s3 = g("sales_3m", i, t);
  set("limit_use", o / lim); set("limit_use_chg3", o / lim - use(i, t - 3));
  set("dso_chg3", Math.max(-120, Math.min(120, (s3 ? o / s3 * g("days_3m", i, t) : 0) - dso(i, t - 3))));
  set("share_31_90", (b.od_31_60 + b.od_61_90) / d); set("share_61_90", b.od_61_90 / d); set("collateral_cover", Math.min(2, coll / d));
  if (days_late_change) for (const f of ["pay_late_3m", "pay_late_chg"]) x[RM.features.indexOf(f)] += days_late_change;
  return { risk: b.od_90p > 0.02 * o ? -1 : score(x), balance: o, overdue: o - b.not_due, limit_use: o / lim, not_covered: Math.max(0, o - coll), od_90p: b.od_90p };
}

// ---------- tools ----------
const E = (description, values) => ({ type: "string", enum: values, description });
const FILTERS = {
  region: E("Only this region", uniq("region")), brand: E("Only this brand", uniq("brand")), tier: E("Dealer size: A large, B medium, C small", ["A", "B", "C"]),
  terms_days: { type: "integer", enum: [60, 90, 120], description: "Agreed payment terms in days" }, segment: E("Payment-behaviour segment", MD.seg.segs.map(s => s.name)),
};
const MONTH = { type: "string", description: `Month-end as YYYY-MM, ${D.months[0]} to ${D.months[LAST]}. Omit for the latest, ${D.months[LAST]}.` };
const DEALER = { type: "string", description: "Dealer id (D001 to D140) or trading name" };
const amount = description => ({ type: "number", minimum: 0, description });

const TOOLS = [
  { name: "list_dealers",
    description: "Filter and rank dealers. Returns how many match, their combined balance, overdue and uncovered amounts, and the top rows. Use for 'which dealers', 'how many dealers' and 'how much do they hold'. Totals cover every match, not only the rows shown. Ranking by chance leaves out dealers that are already 90+ days overdue, because the model does not forecast them; their number is returned separately.",
    props: { status: E("all; above_threshold = model risk at or above the cost threshold; already_90p; flagged = at least 1 warning rule; act = 2+ warning rules; needs_follow_up = flagged, above threshold or already 90+. Default all.", Object.keys(STATUS)),
      ...FILTERS, month: MONTH, sort_by: E("Ranking, highest first. chance = model chance of going 90+ days overdue in the next 3 months; bad_debt_at_stake = chance × uncovered balance. Default chance.", Object.keys(SORT)),
      limit: { type: "integer", minimum: 1, maximum: 25, description: "Rows to return, default 10" } },
    run(a) {
      const t = monthIdx(a.month), by = a.sort_by ?? "chance", st = a.status ?? "all", all = idsFor(a).filter(i => STATUS[st](i, t));
      const ranked = by === "chance" && st !== "already_90p", I = ranked ? all.filter(i => risk(i, t) != null && risk(i, t) !== -1) : all;
      I.sort((x, y) => SORT[by](y, t) - SORT[by](x, t));
      const n90 = all.filter(i => risk(i, t) === -1).length;
      return { month: D.months[t], matching: totals(I, t), ...(ranked && n90 ? { left_out_already_90p: n90 } : {}), risk_threshold: pct(THR, 1),
        rows: I.slice(0, a.limit ?? 10).map(i => ({ id: D.dealers[i].dealer_id, name: D.dealers[i].dealer_name, region: D.dealers[i].region, chance_90p_3m: chance(risk(i, t)),
          balance: money(out(i, t)), overdue: money(od(i, t)), overdue_90p: money(g("od_90p", i, t)), limit_use: pct(use(i, t)), not_covered: money(unsec(i, t)), bad_debt_at_stake: money(atStake(i, t)), rules_tripped: flags(i, t).length, segment: MD.seg.of[i] })),
        source: `${SRC.data}; ${SRC.risk}; ${SRC.seg}` };
    } },
  { name: "get_dealer",
    description: "Everything about one dealer at a month-end: balance by days overdue, limit, collateral, model risk with the factors pushing it up, warning rules, segment, best collection action with expected effect, collections log, and the last 6 months. Use for 'why is this dealer's risk high', 'what should we do about dealer X'.",
    props: { dealer: DEALER, month: MONTH }, required: ["dealer"],
    run(a) {
      const t = monthIdx(a.month), i = findDealer(a.dealer), d = D.dealers[i], r = risk(i, t), rec = MD.act.rec[i][t], log = t === D.actionsAsOf ? D.actions[i] : null;
      const why = (MD.why[i][t] || []).map(([j, v]) => { const f = MD.features[j], m = MD.drivers.find(x => x.f === f.f), show = SHOW[f.f]; return { factor: f.label, this_dealer: show(v), typical_dealer_that_stayed_fine: show(m.stayed), typical_dealer_that_went_90p: show(m.went) }; });
      const E0 = D.monthEnds[t];
      return { id: d.dealer_id, name: d.dealer_name, city: d.city, region: d.region, brand: d.brand, tier: d.tier, payment_terms_days: d.payment_terms_days, month: D.months[t],
        chance_90p_3m: chance(r), risk_threshold: pct(THR, 1), above_threshold: r === -1 ? "not forecast: already more than 2% of balance over 90 days overdue" : above(i, t), factors_pushing_risk_up: why,
        balance: money(out(i, t)), overdue: money(od(i, t)), by_days_overdue: { not_due: money(g("not_due", i, t)), "0-30": money(g("od_0_30", i, t)), "31-60": money(g("od_31_60", i, t)), "61-90": money(g("od_61_90", i, t)), "90+": money(g("od_90p", i, t)) },
        credit_limit: money(g("credit_limit", i, t)), limit_use: pct(use(i, t)), collateral: money(g("collateral", i, t)), not_covered: money(unsec(i, t)), dso_days: Math.round(dso(i, t)),
        collateral_in_force: D.collateral[i].filter(c => c[2] <= E0 && (c[3] == null || c[3] >= E0)).map(c => ({ type: c[0], amount: money(c[1]), valid_to: c[3] == null ? "open-ended" : day(c[3]) })),
        warning_rules_tripped: flags(i, t), segment: MD.seg.of[i], segment_strategy: MD.seg.segs.find(s => s.name === MD.seg.of[i]).action,
        best_action: rec ? { action: MD.act.labels[rec[0]], chance_90p_at_quarter_end: Object.fromEntries(MD.act.labels.map((l, k) => [l, pct(rec[1 + k], 1)])), expected_saving_vs_no_action: money(rec[5]) } : "none suggested: no debt more than 30 days overdue",
        collections_log: log ? { owner: log.owner, next_step: log.step, status: log.status, last_contact: day(log.contact), promise_to_pay: log.ptp ? `${money(log.ptpAmt)} by ${day(log.ptp)}` : "none" } : "no entry",
        history: Array.from({ length: Math.min(6, t + 1) }, (_, k) => t - Math.min(5, t) + k).map(k => ({ month: D.months[k], balance: money(out(i, k)), overdue: money(od(i, k)), limit_use: pct(use(i, k)), chance_90p_3m: chance(risk(i, k)) })),
        source: [SRC.data, SRC.risk, SRC.seg, SRC.act, SRC.log].join("; ") };
    } },
  { name: "what_if",
    description: `Run the phase 2 risk model for one dealer with changed inputs, as of ${D.months[LAST]}. Use for 'what if dealer X pays ₺5M', 'what if we raise its limit', 'what if it pays 20 days later'. A payment clears the oldest debt first. Give at least one change. The model finds patterns, not causes: the result is how the score would move, not a promised effect. For the effect of a reminder call, limit freeze or payment plan use get_dealer's best_action instead.`,
    props: { dealer: DEALER, payment_try: amount("Payment received now, in TRY"), credit_limit_try: { type: "number", exclusiveMinimum: 0, description: "New credit limit, in TRY" }, extra_collateral_try: amount("Additional collateral, in TRY"),
      days_late_change: { type: "number", minimum: -120, maximum: 120, description: "Pays this many days later (+) or earlier (−) than in the last 3 months" } }, required: ["dealer"],
    run({ dealer, ...ch }) {
      const i = findDealer(dealer);
      if (!Object.keys(ch).length) throw new Error("Give at least one change: payment_try, credit_limit_try, extra_collateral_try or days_late_change.");
      if (ch.payment_try > out(i, LAST)) throw new Error(`The payment is larger than the dealer's balance of ${money(out(i, LAST))}.`);
      const show = w => ({ chance_90p_3m: chance(w.risk), above_threshold: w.risk === -1 ? "already 90+" : w.risk >= THR, balance: money(w.balance), overdue: money(w.overdue), overdue_90p: money(w.od_90p), limit_use: pct(w.limit_use), not_covered: money(w.not_covered) });
      return { id: D.dealers[i].dealer_id, name: D.dealers[i].dealer_name, month: D.months[LAST], change: ch, before: show(whatIf(i)), after: show(whatIf(i, ch)), risk_threshold: pct(THR, 1),
        source: "phase 2 risk model run live (agent/risk_model.json) on dealer_month data (data.js)" };
    } },
  { name: "portfolio_summary",
    description: "Totals for the whole portfolio or a filtered part, optionally split into groups and compared with an earlier month. Use for 'how much is overdue', 'which region is worst', 'how did it change since July'.",
    props: { group_by: E("Split into groups, largest overdue first", ["region", "brand", "tier", "terms_days", "segment"]), ...FILTERS, month: MONTH, compare_month: { ...MONTH, description: "Earlier month-end to compare with, YYYY-MM" } },
    run(a) {
      const t = monthIdx(a.month), t0 = a.compare_month ? monthIdx(a.compare_month) : null, I = idsFor(a);
      const key = i => a.group_by === "segment" ? MD.seg.of[i] : D.dealers[i][a.group_by === "terms_days" ? "payment_terms_days" : a.group_by];
      const sum = (J, f, k) => J.reduce((s, i) => s + f(i, k), 0), share = (J, k) => sum(J, od, k) / Math.max(1, sum(J, out, k));
      const block = J => ({ ...totals(J, t), ...(t0 != null ? { [`in_${D.months[t0]}`]: totals(J, t0), change: { balance: money(sum(J, out, t) - sum(J, out, t0)), overdue: money(sum(J, od, t) - sum(J, od, t0)), overdue_share: `${((share(J, t) - share(J, t0)) * 100).toFixed(1)} pp` } } : {}) });
      return { month: D.months[t], total: block(I), ...(a.group_by ? { groups: [...new Set(I.map(key))].map(k => [k, I.filter(i => key(i) === k)]).sort((x, y) => sum(y[1], od, t) - sum(x[1], od, t)).map(([k, J]) => ({ [a.group_by]: k, ...block(J) })) } : {}),
        source: `${SRC.data}; ${SRC.risk}; ${SRC.seg}` };
    } },
  { name: "model_info",
    description: "How the models work and how good they are: target definition, threshold and the costs behind it, test results against the warning rules, main drivers, segments, and what the data does and does not contain. Use for 'how accurate is the model', 'why is the threshold 28%', 'what does 90+ mean'.",
    props: {},
    run: () => ({
      target: MD.target, model: MD.chosen, threshold: { value: pct(THR, 1), cost_of_a_missed_dealer: money(MD.cost.miss), cost_of_a_false_alarm: money(MD.cost.false), rule: "false alarm cost ÷ (false alarm cost + miss cost)" },
      test: { months: MD.split.test.join(" to "), dealer_months: MD.split.nTest, went_90p: MD.split.posTest, roc_auc: { model: MD.auc.model.toFixed(2), warning_rules: MD.auc.rule.toFixed(2) },
        results: Object.fromEntries(Object.entries(MD.results).map(([n, r]) => [n, { caught: `${r.tp} of ${MD.split.posTest}`, false_alarms: r.fp, cost: money(r.cost) }])) },
      drivers_most_important_first: MD.drivers.slice(0, 6).map(d => ({ factor: d.label, stayed_fine: SHOW[d.f](d.stayed), went_90p: SHOW[d.f](d.went) })),
      segments: MD.seg.segs.map(s => ({ name: s.name, dealers: s.n, balance: money(s.balance), strategy: s.action })),
      data: { what: "invented course dataset, not real Arçelik figures", dealers: D.dealers.length, months: `${D.months[0]} to ${D.months[LAST]}`, contains: "monthly balances, overdue buckets, credit limits, collateral, sales, risk scores, segments, collection actions", does_not_contain: "anything after the last month except the 3-month risk forecast, end customers, products' profitability, dealer contacts, other companies, the wider economy" },
      source: "phase 2 model evaluation (model.js)" }) },
];
const p0 = v => pct(v), p1 = v => pct(v, 1), dy = v => `${Math.round(v)} days`, sd = v => `${Math.round(v) >= 0 ? "+" : "−"}${Math.abs(Math.round(v))} days`;
const SHOW = { limit_use: p0, limit_use_chg3: v => `${(v * 100).toFixed(0)} pp`, dso_chg3: sd, share_31_90: p1, share_61_90: p1, had_90p_6m: v => v ? "yes" : "no", sales_chg3: p0, orders_blocked_share: p0, collateral_cover: p0, pay_late_3m: dy, pay_late_chg: sd, partial_share_6m: p0 };

export const definitions = TOOLS.map(({ name, description, props, required = [] }) => ({ name, description, input_schema: { type: "object", properties: props, required, additionalProperties: false } }));

// inputs come from a language model, so check them against the schema before running anything
export function runTool(name, input) {
  const tool = TOOLS.find(x => x.name === name);
  if (!tool) throw new Error(`Unknown tool ${name}`);
  for (const k of tool.required ?? []) if (input[k] == null) throw new Error(`${k} is required`);
  for (const [k, v] of Object.entries(input)) {
    const p = Object.hasOwn(tool.props, k) ? tool.props[k] : null;
    if (!p) throw new Error(`Unknown input ${k}`);
    if (p.type === "string" ? typeof v !== "string" : p.type === "integer" ? !Number.isInteger(v) : !Number.isFinite(v)) throw new Error(`${k} must be a ${p.type}`);
    if (p.enum && !p.enum.includes(v)) throw new Error(`${k} must be one of: ${p.enum.join(", ")}`);
    if (v < p.minimum || v > p.maximum || v <= p.exclusiveMinimum) throw new Error(`${k} is out of range`);
  }
  return tool.run(input);
}
export const LATEST = D.months[LAST];
export const _test = { D, MD, risk, LAST };
