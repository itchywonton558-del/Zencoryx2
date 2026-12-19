#!/usr/bin/env python3
"""Apply the repository's static HTTPS-row rule to every published HTML page.

Stdlib only; no network and no writes unless --out is supplied. Use --root with
a disposable git-archive copy to measure an exact commit without test side effects.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

DEFAULT_ROOT = Path(__file__).resolve().parents[2]


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, default=DEFAULT_ROOT)
    parser.add_argument("--snapshot", default="unknown")
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    root = args.root.resolve()
    sys.path.insert(0, str(root))

    from scripts.validate_site import AuditParser  # noqa: E402
    from tools.build_directory import scan_html_files  # noqa: E402

    pages, _excluded = scan_html_files()
    details = []
    for relative in pages:
        page = root / relative
        audit = AuditParser()
        audit.feed(page.read_text(encoding="utf-8"))
        rows = [
            index
            for index, row in enumerate(audit.rows, 1)
            if row["cells"] > 1
            and not row["span"]
            and not any(href.startswith("https://") for href in row["hrefs"])
        ]
        if rows:
            details.append({"path": relative, "parser_rows": rows, "count": len(rows)})
    result = {
        "snapshot": args.snapshot,
        "rule": (
            "Existing scripts.validate_site.AuditParser rule: a static row with "
            "multiple cells, no colspan, and no HTTPS link is flagged. Parser row "
            "indices are table-row ordinals, not source line numbers. Dynamic "
            "JavaScript rows and the truth of existing links are out of scope."
        ),
        "published_pages_scanned": len(pages),
        "pages_with_unsourced_static_rows": len(details),
        "unsourced_static_rows": sum(row["count"] for row in details),
        "details": details,
    }
    rendered = json.dumps(result, indent=2, ensure_ascii=False) + "\n"
    if args.out:
        args.out.write_text(rendered, encoding="utf-8")
    print(rendered, end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
