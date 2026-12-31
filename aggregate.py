#!/usr/bin/env python3
"""Merge public Clash/V2Ray subscription sources into one deduped set.

Outputs (output/):
  clash.yaml      Clash Meta / Mihomo config with url-test group
  v2ray.txt       plain share-link list
  v2ray-base64.txt base64 subscription (v2rayN / Shadowrocket style)
  report.json     per-source fetch status and counts
"""
import base64
import concurrent.futures
import json
import re
import socket
import sys
import time
import urllib.parse
import urllib.request
from collections import Counter
from pathlib import Path

import yaml

UA = {"User-Agent": "clash.meta/1.18 (subscription-aggregator)"}
TIMEOUT = 25

CLASH_SOURCES = [
    ("jiedianshouce", "https://jiedianshouce.com/free-nodes/latest.yaml"),
    ("au1rxx", "https://github.com/Au1rxx/free-vpn-subscriptions/raw/main/output/clash.yaml"),
    ("free18", "https://raw.githubusercontent.com/free18/v2ray/refs/heads/main/c.yaml"),
]

V2RAY_SOURCES = [
    ("morpheusadam", "https://cdn.jsdelivr.net/gh/morpheusadam/v2ray-config@main/subs/bundles/verified.txt"),
    ("pawdroid", "https://cdn.jsdelivr.net/gh/Pawdroid/Free-servers@main/sub"),
    ("au1rxx", "https://github.com/Au1rxx/free-vpn-subscriptions/raw/main/output/v2ray-base64.txt"),
    ("free18", "https://raw.githubusercontent.com/free18/v2ray/refs/heads/main/v.txt"),
]

LINK_RE = re.compile(r"^(ss|ssr|vmess|vless|trojan|hysteria2|hy2|tuic)://\S+$", re.I)


def fetch(url: str) -> str:
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
        return r.read().decode("utf-8", "replace")


def maybe_b64_decode(text: str) -> str:
    t = "".join(text.split())
    if "://" in text:
        return text
    try:
        pad = "=" * (-len(t) % 4)
        decoded = base64.b64decode(t + pad, validate=False).decode("utf-8", "replace")
        return decoded if "://" in decoded else text
    except Exception:
        return text


def proxy_key(p: dict) -> tuple:
    return (
        str(p.get("type", "")).lower(),
        str(p.get("server", "")).lower(),
        p.get("port"),
        str(p.get("uuid") or p.get("password") or p.get("psk") or ""),
    )


AD_RE = re.compile(r"停止更新|进群|电报群|t\.me/|免费VPN|重新获取订阅|官网|机场推荐", re.I)


def tcp_latency_ms(server: str, port, timeout: float = 3.0):
    start = time.monotonic()
    try:
        with socket.create_connection((server, int(port)), timeout=timeout):
            return (time.monotonic() - start) * 1000
    except Exception:
        return None


def link_host_port(link: str):
    scheme = link.split("://")[0].lower()
    try:
        if scheme == "vmess":
            raw = link[len("vmess://"):].split("#")[0]
            doc = json.loads(base64.b64decode(raw + "=" * (-len(raw) % 4)))
            return str(doc["add"]), int(doc["port"])
        if scheme == "ssr":
            raw = link[len("ssr://"):].split("#")[0]
            decoded = base64.urlsafe_b64decode(raw + "=" * (-len(raw) % 4)).decode()
            host, port = decoded.split(":")[:2]
            return host, int(port)
        u = urllib.parse.urlparse(link)
        return u.hostname, u.port
    except Exception:
        return None, None


def main() -> int:
    out = Path(__file__).parent / "output"
    out.mkdir(exist_ok=True)
    report = {"clash_sources": [], "v2ray_sources": []}

    # ---- Clash ----
    proxies: dict[tuple, dict] = {}
    for name, url in CLASH_SOURCES:
        entry = {"name": name, "url": url, "ok": False, "proxies": 0}
        try:
            doc = yaml.safe_load(fetch(url)) or {}
            lst = doc.get("proxies") or []
            entry["ok"] = True
            entry["proxies"] = len(lst)
            for p in lst:
                if not isinstance(p, dict) or not p.get("server") or not p.get("port"):
                    continue
                if AD_RE.search(str(p.get("name", ""))):
                    continue
                proxies.setdefault(proxy_key(p), p)
        except Exception as e:  # noqa: BLE001
            entry["error"] = f"{type(e).__name__}: {e}"[:200]
        report["clash_sources"].append(entry)

    all_proxies = list(proxies.values())
    report["clash_unique_before_tcp"] = len(all_proxies)

    # NOTE: this VM's network intercepts outbound TCP (even TEST-NET IPs
    # "connect" in ~0ms), so local TCP/latency probing is meaningless here.
    # Selection = source priority order + per-server cap + overall cap.
    # Real latency selection happens in the client via the url-test group.
    per_server: Counter = Counter()
    chosen = []
    for p in all_proxies:
        srv = str(p["server"]).lower()
        if per_server[srv] >= 3:
            continue
        per_server[srv] += 1
        chosen.append(p)
        if len(chosen) >= 150:
            break
    report["clash_used"] = len(chosen)

    # unique names
    seen: Counter = Counter()
    for i, p in enumerate(chosen, 1):
        base = str(p.get("name") or f"node-{i}").strip() or f"node-{i}"
        seen[base] += 1
        p["name"] = base if seen[base] == 1 else f"{base}-{seen[base]}"
    names = [p["name"] for p in chosen]
    report["clash_protocols"] = dict(Counter(str(p.get("type", "?")).lower() for p in chosen))

    config = {
        "mixed-port": 7890,
        "allow-lan": False,
        "mode": "rule",
        "log-level": "info",
        "ipv6": True,
        "proxies": chosen,
        "proxy-groups": [
            {
                "name": "AUTO",
                "type": "url-test",
                "proxies": names,
                "url": "https://www.gstatic.com/generate_204",
                "interval": 300,
                "tolerance": 50,
            },
            {"name": "PROXY", "type": "select", "proxies": ["AUTO"] + names},
        ],
        "rules": ["GEOIP,CN,DIRECT", "MATCH,PROXY"],
    }
    (out / "clash.yaml").write_text(
        yaml.safe_dump(config, allow_unicode=True, sort_keys=False), encoding="utf-8"
    )

    # ---- V2Ray share links ----
    links: dict[str, str] = {}
    for name, url in V2RAY_SOURCES:
        entry = {"name": name, "url": url, "ok": False, "links": 0}
        try:
            text = maybe_b64_decode(fetch(url))
            found = [ln.strip() for ln in text.splitlines() if LINK_RE.match(ln.strip())]
            entry["ok"] = True
            entry["links"] = len(found)
            for ln in found:
                links.setdefault(ln.split("#")[0], ln)
        except Exception as e:  # noqa: BLE001
            entry["error"] = f"{type(e).__name__}: {e}"[:200]
        report["v2ray_sources"].append(entry)

    candidates = [
        ln
        for ln in links.values()
        if not AD_RE.search(urllib.parse.unquote(ln.split("#", 1)[-1]))
    ]
    report["v2ray_unique"] = len(candidates)

    per_host: Counter = Counter()
    link_list = []
    for ln in candidates:
        host, _port = link_host_port(ln)
        key = (host or ln).lower()
        if per_host[key] >= 3:
            continue
        per_host[key] += 1
        link_list.append(ln)
        if len(link_list) >= 300:
            break
    report["v2ray_used"] = len(link_list)
    report["v2ray_protocols"] = dict(
        Counter(ln.split("://")[0].lower() for ln in link_list)
    )
    plain = "\n".join(link_list) + "\n"
    (out / "v2ray.txt").write_text(plain, encoding="utf-8")
    (out / "v2ray-base64.txt").write_text(
        base64.b64encode(plain.encode()).decode() + "\n", encoding="utf-8"
    )

    (out / "report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if chosen and link_list else 1


if __name__ == "__main__":
    sys.exit(main())
