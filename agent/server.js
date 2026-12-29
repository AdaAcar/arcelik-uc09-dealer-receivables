// The whole web app: dashboard and Çelik's chat endpoint. api/index.js runs it on Vercel, dev.js on this computer.
// The API key lives in an environment variable on the server, never in the page.
import { readFileSync } from "node:fs";
import Anthropic from "@anthropic-ai/sdk";
import { ask } from "./agent.js";

const PAGE = readFileSync("Dealer_Receivables_Watch.html", "utf8");
const SAFE = { "cache-control": "no-store", "x-frame-options": "DENY", "x-content-type-options": "nosniff", "referrer-policy": "no-referrer" };
const json = (status, body) => Response.json(body, { status, headers: SAFE });

async function chat(req) {
  let msgs;
  try { msgs = (await req.json()).messages; } catch { return json(400, { error: "Invalid request." }); }
  const ok = Array.isArray(msgs) && msgs.length > 0 && msgs.length <= 13 && msgs[0]?.role === "user" && msgs.at(-1)?.role === "user" &&
    msgs.every(m => m && ["user", "assistant"].includes(m.role) && typeof m.content === "string" && m.content.trim() && m.content.length <= (m.role === "user" ? 1000 : 6000));
  if (!ok) return json(400, { error: "Questions can be up to 1,000 characters." });
  try {
    return json(200, await ask(msgs.map(({ role, content }) => ({ role, content }))));
  } catch (e) {
    console.error(e);
    if (e instanceof Anthropic.RateLimitError) return json(503, { error: "I'm busy right now. Try again in a minute." });
    return json(502, { error: "I can't answer right now. The rest of the dashboard still works." });
  }
}

export async function handle(req) {
  const path = new URL(req.url).pathname;
  if (path === "/api/chat" && req.method === "POST") return chat(req);
  if (path !== "/") return new Response("Not found", { status: 404, headers: SAFE });
  return new Response(PAGE, { headers: { ...SAFE, "content-type": "text/html; charset=utf-8" } });
}
