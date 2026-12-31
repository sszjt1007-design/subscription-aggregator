// Cloudflare Worker: one stable subscription address with upstream fallback.
// Deploy, then set env var TOKEN to a long random string.
//   https://<your-worker>.workers.dev/<TOKEN>/clash.yaml
//   https://<your-worker>.workers.dev/<TOKEN>/v2ray.txt   (base64)
// Clash: returns first healthy upstream (verified batch first).
// V2Ray: merges all upstreams, dedupes, returns base64.

const CLASH_UPSTREAMS = [
  "https://jiedianshouce.com/free-nodes/latest.yaml",
  "https://github.com/Au1rxx/free-vpn-subscriptions/raw/main/output/clash.yaml",
];

const V2RAY_UPSTREAMS = [
  "https://cdn.jsdelivr.net/gh/morpheusadam/v2ray-config@main/subs/bundles/verified.txt",
  "https://cdn.jsdelivr.net/gh/Pawdroid/Free-servers@main/sub",
  "https://github.com/Au1rxx/free-vpn-subscriptions/raw/main/output/v2ray-base64.txt",
];

const LINK_RE = /^(ss|ssr|vmess|vless|trojan|hysteria2|hy2|tuic):\/\/\S+$/i;

async function fetchText(url) {
  const r = await fetch(url, {
    headers: { "User-Agent": "clash.meta/1.18 (subscription-worker)" },
    cf: { cacheTtl: 1800, cacheEverything: true },
  });
  if (!r.ok) throw new Error(`${url} -> ${r.status}`);
  return r.text();
}

function maybeDecode(text) {
  if (text.includes("://")) return text;
  try {
    const decoded = atob(text.replace(/\s+/g, ""));
    return decoded.includes("://") ? decoded : text;
  } catch {
    return text;
  }
}

export default {
  async fetch(request, env) {
    const { pathname } = new URL(request.url);
    const parts = pathname.split("/").filter(Boolean);
    if (!env.TOKEN || parts[0] !== env.TOKEN) {
      return new Response("not found", { status: 404 });
    }
    const kind = parts[1];

    if (kind === "clash.yaml") {
      for (const url of CLASH_UPSTREAMS) {
        try {
          const body = await fetchText(url);
          if (body.includes("proxies:")) {
            return new Response(body, {
              headers: { "content-type": "text/yaml; charset=utf-8" },
            });
          }
        } catch {}
      }
      return new Response("all clash upstreams down", { status: 502 });
    }

    if (kind === "v2ray.txt") {
      const seen = new Set();
      const links = [];
      const results = await Promise.allSettled(V2RAY_UPSTREAMS.map(fetchText));
      for (const r of results) {
        if (r.status !== "fulfilled") continue;
        for (const line of maybeDecode(r.value).split(/\r?\n/)) {
          const link = line.trim();
          if (!LINK_RE.test(link)) continue;
          const key = link.split("#")[0];
          if (seen.has(key)) continue;
          seen.add(key);
          links.push(link);
          if (links.length >= 300) break;
        }
      }
      if (!links.length) return new Response("all v2ray upstreams down", { status: 502 });
      return new Response(btoa(links.join("\n") + "\n"), {
        headers: { "content-type": "text/plain; charset=utf-8" },
      });
    }

    return new Response("not found", { status: 404 });
  },
};
