"""Exports docs/decision_memo.md to docs/decision_memo.pdf (A4) with headless Chrome.

Run:  python -m src.export_memo
"""
from __future__ import annotations

import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import markdown

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "docs" / "decision_memo.md"
OUT = ROOT / "docs" / "decision_memo.pdf"
CHROME_CANDIDATES = [
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    "google-chrome", "chromium", "chromium-browser",
]

CSS = """
@page { size: A4; margin: 14mm 16mm; }
body { font-family: -apple-system, "Helvetica Neue", Arial, sans-serif; font-size: 9.6pt;
       line-height: 1.38; color: #191919; }
h1 { font-size: 15pt; margin: 0 0 4pt; }
h2 { font-size: 10.8pt; margin: 9pt 0 3pt; color: #191919; border-bottom: 1px solid #e6e6e6;
     padding-bottom: 2pt; }
p, ul, ol { margin: 3pt 0; }
li { margin: 1.5pt 0; }
table { border-collapse: collapse; width: 100%; margin: 5pt 0 2pt; font-size: 9pt; }
th, td { border-bottom: 1px solid #e6e6e6; padding: 3pt 5pt; text-align: left; }
th { color: #666666; font-weight: 600; }
small { color: #666666; font-size: 8pt; }
code { font-size: 8.5pt; }
"""


def find_chrome() -> str:
    for c in CHROME_CANDIDATES:
        if Path(c).exists() or shutil.which(c):
            return c
    raise SystemExit("Chrome/Chromium not found: install it or print docs/decision_memo.md manually")


def page_count(pdf: Path) -> int:
    return len(re.findall(rb"/Type\s*/Page[^s]", pdf.read_bytes()))


def main() -> int:
    html = markdown.markdown(SRC.read_text(), extensions=["tables"])
    doc = f"<!DOCTYPE html><html><head><meta charset='utf-8'>" \
          f"<title>Decision memo: Pay in 3 at checkout</title><style>{CSS}</style></head>" \
          f"<body>{html}</body></html>"
    with tempfile.TemporaryDirectory() as tmp:
        page = Path(tmp) / "memo.html"
        page.write_text(doc)
        subprocess.run([find_chrome(), "--headless", "--disable-gpu", "--no-pdf-header-footer",
                        f"--print-to-pdf={OUT}", page.as_uri()],
                       check=True, capture_output=True)
    n = page_count(OUT)
    print(f"Wrote {OUT.relative_to(ROOT)} ({n} page{'s' if n != 1 else ''})")
    return 0 if n == 1 else 1


if __name__ == "__main__":
    sys.exit(main())
