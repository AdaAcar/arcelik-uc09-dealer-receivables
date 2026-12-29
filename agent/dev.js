// The same app on this computer: npm run dev → http://localhost:3000 (needs .env, see .env.example)
import { createServer } from "node:http";
import { handle } from "./server.js";

createServer(async (req, res) => {
  const chunks = []; for await (const c of req) chunks.push(c);
  const r = await handle(new Request(`http://localhost:3000${req.url}`, { method: req.method, headers: { cookie: req.headers.cookie ?? "" }, ...(req.method === "POST" ? { body: Buffer.concat(chunks) } : {}) }));
  res.writeHead(r.status, Object.fromEntries(r.headers)).end(Buffer.from(await r.arrayBuffer()));
}).listen(3000, "127.0.0.1", () => console.log("http://localhost:3000"));
