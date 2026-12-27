// The real site, plus a way for the tests to run one check at a chosen time.
import site from "../src/index.js";
import { check } from "../src/checker.js";
import { setUp } from "../src/db.js";
export default {
  async fetch(request, env, ctx) {
    const url = new URL(request.url);
    if (url.pathname === "/test/expire") { await env.DB.exec("UPDATE links SET expires_at = 1"); return new Response("ok"); }
    if (url.pathname !== "/test/check") return site.fetch(request, env, ctx);
    await setUp(env.DB);
    return new Response(await check({ ...env, WAITWHILE_AGREED: url.searchParams.get("agreed") || "yes" }, new Date(url.searchParams.get("at"))));
  },
};
