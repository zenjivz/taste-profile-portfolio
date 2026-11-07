"""Run the local-file ingestion pipeline."""

from __future__ import annotations

import argparse
from pathlib import Path

from .config import Config, load_dotenv
from .pipeline import ingest


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Write local media or JSON manifests to an Obsidian vault.")
    parser.add_argument("sources", nargs="+", help="local JSON manifests, media files, or image directories")
    parser.add_argument("--vault-dir", type=Path, help="where to write Obsidian notes")
    parser.add_argument("--work-dir", type=Path, help="where to store intermediate files")
    args = parser.parse_args(argv)

    load_dotenv()
    cfg = Config()
    if args.vault_dir is not None:
        cfg.vault_dir = args.vault_dir.resolve()
    if args.work_dir is not None:
        cfg.work_dir = args.work_dir.resolve()
    cfg.resolve_paths()

    failed = False
    for source in args.sources:
        result = ingest(source, cfg)
        if result.error:
            failed = True
            print(f"{result.shortcode}: {result.error}")
        else:
            print(f"{result.shortcode}: {result.note_path or 'processed'}")
    return int(failed)


if __name__ == "__main__":
    raise SystemExit(main())
