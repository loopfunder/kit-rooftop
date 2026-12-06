#!/usr/bin/env python3
"""Make the small gallery previews of the 4-view check sheets.

Reads renders/contact-rNNN.png (1600 px wide, about 2.4 MB each) and writes
renders/previews/contact-rNNN.jpg, 640 px wide, at the highest JPEG quality that keeps the file
at or under about 60 KB. The page shows these previews and opens the full sheet only when a
visitor asks for it.

    python3 tools/make-sheet-previews.py           write every preview
    python3 tools/make-sheet-previews.py --check   fail if a preview is missing or out of date

Uses Pillow, like tools/render_gauntlet.py and tools/generate-materials.py. Output is the same
bytes for the same input and Pillow version.
"""
import io
import re
import sys
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
RENDERS = ROOT / "renders"
OUT = RENDERS / "previews"
WIDTH = 640
TARGET_BYTES = 60 * 1024
QUALITIES = range(88, 39, -2)


def preview_bytes(src: Path) -> bytes:
    with Image.open(src) as im:
        im = im.convert("RGB")
        height = round(im.height * WIDTH / im.width)
        small = im.resize((WIDTH, height), Image.LANCZOS)
    best = None
    for q in QUALITIES:
        buf = io.BytesIO()
        small.save(buf, format="JPEG", quality=q, optimize=True, progressive=True, subsampling=2)
        data = buf.getvalue()
        best = data
        if len(data) <= TARGET_BYTES:
            break
    return best


def main() -> int:
    check = "--check" in sys.argv[1:]
    sheets = sorted(p for p in RENDERS.iterdir() if re.fullmatch(r"contact-r\d{3}\.png", p.name))
    if not sheets:
        print("no check sheets found in renders/", file=sys.stderr)
        return 1
    OUT.mkdir(exist_ok=True)
    stale = []
    for src in sheets:
        dest = OUT / (src.stem + ".jpg")
        data = preview_bytes(src)
        if check:
            if not dest.exists() or dest.read_bytes() != data:
                stale.append(dest.relative_to(ROOT).as_posix())
            continue
        dest.write_bytes(data)
        print(f"{dest.relative_to(ROOT).as_posix()}: {len(data)} bytes")
    if stale:
        print("out of date, run: python3 tools/make-sheet-previews.py\n" + "\n".join(stale), file=sys.stderr)
        return 1
    if check:
        print(f"{len(sheets)} previews up to date")
    return 0


if __name__ == "__main__":
    sys.exit(main())
