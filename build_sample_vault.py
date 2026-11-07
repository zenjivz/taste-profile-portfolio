"""Write an Obsidian vault from the fictional library shared with the web preview."""

from __future__ import annotations

import argparse
import json
from datetime import datetime
from pathlib import Path

from vault_writer import ReelRecord, Taxonomy, write_all, write_dashboard
from vault_writer.models import SOURCE_SYNTHETIC

FIXTURE = Path(__file__).resolve().parent / "fixtures" / "reels.sample.json"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", nargs="?", type=Path, default=Path("demo-vault"))
    args = parser.parse_args(argv)
    output = args.output
    if output.exists() and (not output.is_dir() or any(output.iterdir())):
        parser.error(f"choose a new or empty output directory: {output}")
    output.mkdir(parents=True, exist_ok=True)

    taxonomy = Taxonomy()
    records = []
    for entry in json.loads(FIXTURE.read_text(encoding="utf-8")):
        record = ReelRecord(
            reel_video_id=entry["id"],
            url=entry["url"],
            shared_at=datetime.fromisoformat(entry["date"]),
            sender_id="synthetic-sample",
            title=entry["title"],
            headline=entry["title"],
            summary=entry["summary"],
            topics=taxonomy.resolve_all(entry["topics"]),
        )
        for field in ("title", "headline", "summary", "topics"):
            record.attribute(field, SOURCE_SYNTHETIC)
        records.append(record)

    paths = write_all(records, output, taxonomy=taxonomy)
    write_dashboard(output)
    print(f"Wrote {len(paths)} sample notes to {output.resolve()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
