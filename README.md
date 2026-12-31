# subscription-aggregator

Merges several public Clash / V2Ray subscription sources into one deduped
set, refreshed every 3 hours by GitHub Actions.

## Subscribe

Clash Meta / Mihomo / Clash Verge:

```text
https://raw.githubusercontent.com/sszjt1007-design/subscription-aggregator/main/output/clash.yaml
https://cdn.jsdelivr.net/gh/sszjt1007-design/subscription-aggregator@main/output/clash.yaml
```

V2Ray / v2rayN / v2rayNG / Shadowrocket (base64):

```text
https://raw.githubusercontent.com/sszjt1007-design/subscription-aggregator/main/output/v2ray-base64.txt
https://cdn.jsdelivr.net/gh/sszjt1007-design/subscription-aggregator@main/output/v2ray-base64.txt
```

## How it works

`aggregate.py` fetches the upstreams listed at the top of the file, drops
ad/placeholder nodes, dedupes, caps the list (150 Clash / 300 V2Ray, max 3
per server), and writes `output/clash.yaml`, `output/v2ray.txt`,
`output/v2ray-base64.txt` plus `output/report.json`.

Nodes come from public sources and can disappear at any time. The Clash
config ships an `AUTO` url-test group so the client picks a working node.
Do not use free public nodes for banking or other sensitive accounts.
