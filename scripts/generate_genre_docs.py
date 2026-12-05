"""Generate or verify genre playbooks and mixing-targets.md from src/ableton_agent/genres/data/*.yaml."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from ableton_agent.genres.docs_gen import sync_genre_docs


def main() -> int:
    parser = argparse.ArgumentParser(description="Sync genre markdown references from YAML source of truth.")
    parser.add_argument("--check", action="store_true", help="Exit non-zero if docs are out of sync.")
    args = parser.parse_args()

    repo_root = Path(__file__).resolve().parents[1]
    in_sync, changed = sync_genre_docs(repo_root, check_only=args.check)
    if args.check:
        if in_sync:
            print("[OK] All genre docs are in sync with YAML source of truth.")
            return 0
        print("[FAIL] Out-of-sync genre docs:", ", ".join(changed), file=sys.stderr)
        return 1
    if changed:
        print(f"[OK] Updated {len(changed)} generated doc(s): {', '.join(changed)}")
    else:
        print("[OK] Genre docs already up to date.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
