// npm run questions: asks the live agent the 10 test questions (uses API credit), marks each answer against
// questions.json, writes agent/test_results.md with the full answers and fills the one-page note/agent_note.html.
import { readFileSync, writeFileSync } from "node:fs";

const URL_ = process.argv[2] ?? "https://dealer-receivables-watch.vercel.app";
async function ask(messages) {
  const r = await fetch(`${URL_}/api/chat`, { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ messages }) }), b = await r.json();
  if (!r.ok) throw new Error(b.error);
  return b;
}
const Q = JSON.parse(readFileSync("agent/questions.json", "utf8"));
const res = await Promise.all(Q.map(async q => {
  try {
    const { answer, sources } = await ask([{ role: "user", content: q.q }]), used = sources.map(s => s.tool);
    const bad = [...q.must.filter(m => !new RegExp(m, "i").test(answer)).map(m => `missing ${m}`), ...(q.mustNot ?? []).filter(m => new RegExp(m, "i").test(answer)).map(m => `should not contain ${m}`),
      ...q.tools.filter(t => !t.split("|").some(x => used.includes(x))).map(t => `did not call ${t}`)];
    return { ...q, answer, used, bad };
  } catch (e) { console.error(e.message); process.exit(1); }          // no key, no credit: do not write a half-run as results
}));
const right = res.filter(r => !r.bad.length).length, esc = s => s.replace(/[&<>]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;" }[c]));
const clip = s => { const x = s.replace(/\s+/g, " "); return x.length > 165 ? x.slice(0, 163) + "…" : x; };
writeFileSync("agent/test_results.md", `# Agent test: ${right} of ${res.length} right\n\n` + res.map((r, k) => `## ${k + 1}. ${r.q}\n\n**Result:** ${r.bad.length ? "wrong: " + r.bad.join("; ") : "right"}  \n**Expected:** ${r.expected}  \n**Tools used:** ${r.used.join(", ") || "none"}\n\n${r.answer}\n`).join("\n"));
const N = { right, total: res.length, rows: res.map((r, k) => `<tr><td>${k + 1}</td><td>${esc(r.q)}</td><td>${esc(r.expected)}</td><td>${esc(clip(r.answer))}</td><td>${r.bad.length ? "✗" : "✓"}</td></tr>`).join("\n") };
writeFileSync("note/agent_note.html", readFileSync("note/agent_note.tmpl.html", "utf8").replace(/\{\{(\w+)\}\}/g, (_, k) => N[k]));
for (const [k, r] of res.entries()) console.log(`${r.bad.length ? "WRONG" : "right"}  ${k + 1}. ${r.q}${r.bad.length ? "\n       " + r.bad.join("; ") : ""}`);
console.log(`${right} of ${res.length} right`);
