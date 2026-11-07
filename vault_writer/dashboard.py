"""Write vault/Dashboard.md - the entry point to the vault.

The vault is the product surface, so it needs a front door. This note is regenerated on
every ingest and is safe to delete; nothing else links to it.

It leads with the numbers that indicate whether the graph is working, not with a feed.
Labels-per-reel is the one to watch: as it climbs toward 1.00 the taxonomy is fragmenting
and the graph is becoming a list with extra steps.
"""

from __future__ import annotations

import json
import re
from collections import Counter
from pathlib import Path

_FM = re.compile(r"^---\n(.*?)\n---", re.DOTALL)
_LIST_ITEM = re.compile(r'^\s+-\s+"(.*)"$')
_NESTED = re.compile(r'^\s+(\w+):\s+"(.*)"$')
_SCALAR = re.compile(r'^(\w+):\s+"(.*)"$')
_EMPTY_LIST = re.compile(r"^(\w+):\s+\[\]$")


def _read_frontmatter(path: Path) -> dict:
    """Parse the narrow YAML subset writer.py emits. Not a general YAML parser.

    Handles the three shapes emitted: scalars, string lists, and one level of nested
    string->string mapping (provenance).
    """
    m = _FM.match(path.read_text("utf-8", errors="replace"))
    if not m:
        return {}
    out: dict = {}
    key: str | None = None
    for line in m.group(1).splitlines():
        if item := _LIST_ITEM.match(line):
            if key:
                out.setdefault(key, [])
                if isinstance(out[key], list):
                    out[key].append(item.group(1))
        elif nested := _NESTED.match(line):
            if key:
                if not isinstance(out.get(key), dict):
                    out[key] = {}
                out[key][nested.group(1)] = nested.group(2)
        elif scalar := _SCALAR.match(line):
            out[scalar.group(1)] = scalar.group(2)
            key = None
        elif empty := _EMPTY_LIST.match(line):
            out[empty.group(1)] = []
            key = None
        elif line.endswith(":"):
            key = line[:-1].strip()
            out.setdefault(key, [])
    return out


def write_dashboard(vault: Path) -> Path | None:
    reels_dir = vault / "reels"
    if not reels_dir.is_dir():
        return None

    records = [_read_frontmatter(p) for p in sorted(reels_dir.glob("*.md"))]
    records = [r for r in records if r]
    if not records:
        return None

    cluster_counts: Counter[str] = Counter()
    product_counts: Counter[str] = Counter()
    place_counts: Counter[str] = Counter()
    scraped = 0

    for r in records:
        cluster_counts.update(r.get("topics") or [])
        product_counts.update(r.get("products") or [])
        place_counts.update(r.get("places") or [])
        prov = r.get("provenance")
        if isinstance(prov, dict) and any(v.startswith("scraped.") for v in prov.values()):
            scraped += 1

    n = len(records)
    n_clusters = len(cluster_counts)
    ratio = n_clusters / n if n else 0.0

    drift_path = vault / "drift.jsonl"
    mints = 0
    recent_mints: list[str] = []
    if drift_path.exists():
        lines = drift_path.read_text("utf-8").splitlines()
        mints = len(lines)
        for line in lines[-5:]:
            try:
                e = json.loads(line)
                near = e.get("nearest_existing")
                score = e.get("nearest_score")
                near_txt = f" (nearest: {near} @ {score:.2f})" if near else ""
                recent_mints.append(f"- `{e['raw']}` → **{e['minted']}**{near_txt}")
            except Exception:  # noqa: BLE001
                continue

    unclassified = sum(1 for r in records if not r.get("topics"))

    health = "healthy"
    if ratio >= 0.8:
        health = "**fragmenting** - nearly one cluster per reel; the graph is a list"
    elif ratio >= 0.5:
        health = "watch this - clusters are outpacing reuse"

    lines = [
        "# Dashboard",
        "",
        "*Regenerated on every ingest. Safe to delete.*",
        "",
        "## Health",
        "",
        f"| | |",
        f"|---|---|",
        f"| Reels | {n} |",
        f"| Clusters | {n_clusters} |",
        f"| Labels per reel | **{ratio:.2f}** - {health} |",
        f"| New labels minted | {mints} |",
        f"| Reels with no cluster | {unclassified} |",
        f"| Reels depending on scraped data | {scraped} / {n} |",
        "",
    ]

    if cluster_counts:
        lines += ["## Clusters", ""]
        for label, count in cluster_counts.most_common():
            bar = "█" * min(count, 30)
            lines.append(f"- [[{label}]] - {count} {bar}")
        lines.append("")

    if product_counts:
        lines += ["## Products mentioned", ""]
        for prod, count in product_counts.most_common(20):
            lines.append(f"- {prod}" + (f" ×{count}" if count > 1 else ""))
        lines.append("")

    if place_counts:
        lines += ["## Places", ""]
        for place, count in place_counts.most_common(20):
            lines.append(f"- {place}" + (f" ×{count}" if count > 1 else ""))
        lines.append("")

    if recent_mints:
        lines += [
            "## Recent new labels",
            "",
            "Each of these failed to match anything existing. If one looks like a synonym "
            "of a cluster you already have, add it to `taxonomy-aliases.json`.",
            "",
            *recent_mints,
            "",
        ]

    lines += [
        "## Queries to try",
        "",
        "Point Claude Code at this vault, or use Obsidian search:",
        "",
        "- What coffee products have been recommended to me?",
        "- Every recipe I saved this week",
        "- What have I saved that is both fashion and food?",
        "- What did I save most in March?",
        "",
    ]

    path = vault / "Dashboard.md"
    path.write_text("\n".join(lines), encoding="utf-8")
    return path
