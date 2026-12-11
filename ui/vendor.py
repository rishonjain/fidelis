"""Copy the pipeline into the Vercel function folder. Run before every deploy:

    python3 vendor.py && npx vercel deploy --prod

Vercel only uploads the ui/ folder, so the Python code that lives one level up has to be copied in.
It also copies Tesseract's English data (eng.traineddata, ~4 MB): PyMuPDF has OCR built in and needs only that
file, so the hosted function can read scanned statements. Install it first (brew install tesseract, or
apt-get install tesseract-ocr-eng); without it the deploy still works and scans are refused.
"""
import os
import pathlib
import shutil

here = pathlib.Path(__file__).resolve().parent
dest = here / "api" / "_core"
shutil.rmtree(dest, ignore_errors=True)
for pkg in ("parsers", "pipeline"):
    shutil.copytree(here.parent / pkg, dest / pkg, ignore=shutil.ignore_patterns("__pycache__"))
print(f"copied parsers/ and pipeline/ into {dest.relative_to(here)}")

# same places parsers/pdf.py looks (not imported here: the deploy jobs don't install PyMuPDF)
dirs = [os.getenv("TESSDATA_PREFIX"), "/opt/homebrew/share/tessdata", "/usr/local/share/tessdata",
        "/usr/share/tesseract-ocr/5/tessdata", "/usr/share/tesseract-ocr/4.00/tessdata"]
eng = next((pathlib.Path(d) / "eng.traineddata" for d in dirs if d and (pathlib.Path(d) / "eng.traineddata").exists()), None)
if eng:
    (dest / "tessdata").mkdir()
    shutil.copy(eng, dest / "tessdata")
    print(f"copied {eng} for OCR")
else:
    print("WARNING: eng.traineddata not found, so the hosted Try it page will refuse scanned PDFs")
