"""Copy the pipeline into the Vercel function folder. Run before every deploy:

    python3 vendor.py && npx vercel deploy --prod

Vercel only uploads the ui/ folder, so the Python code that lives one level up has to be copied in.
"""
import pathlib
import shutil

here = pathlib.Path(__file__).resolve().parent
dest = here / "api" / "_core"
shutil.rmtree(dest, ignore_errors=True)
for pkg in ("parsers", "pipeline"):
    shutil.copytree(here.parent / pkg, dest / pkg, ignore=shutil.ignore_patterns("__pycache__"))
print(f"copied parsers/ and pipeline/ into {dest.relative_to(here)}")
