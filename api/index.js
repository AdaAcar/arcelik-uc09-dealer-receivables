// Vercel entry point: vercel.json sends every request here.
import { handle } from "../agent/server.js";
export const GET = handle, POST = handle;
