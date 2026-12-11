"""Write an image-only (scanned-looking) copy of a demo statement, for testing OCR on the Try it function.

    python -m evals.scan_sample out.pdf [source.pdf]
"""
import pathlib
import sys

import fitz

root = pathlib.Path(__file__).resolve().parent.parent
src = sys.argv[2] if len(sys.argv) > 2 else root / "ui/public/demo/pdfs/21.pdf"
scan = fitz.open()
for p in fitz.open(src):
    page = scan.new_page(width=p.rect.width, height=p.rect.height)
    page.insert_image(page.rect, stream=p.get_pixmap(dpi=200).tobytes("jpg", jpg_quality=80))  # JPEG, like a real scan
scan.save(sys.argv[1], deflate=True)
