"""Builds a throw-away copy of the site with test articles, so the real _insights/ folder stays as it is.

Run from the repo root:  python tools/preview_insights.py [target folder] [--data folder]
  target folder  where the copy goes (default: a new temporary folder); it must not exist yet or be empty
  --data folder  the article data files to use (default: tools/fixtures, including sample-insight-visuals.json)
Then look at it with:  python -m http.server 8000 --directory <target folder>
and open http://localhost:8000/insights/ or http://localhost:8000/insights/sample-insight-visuals/
"""
import sys

sys.dont_write_bytecode = True  # keep tools/__pycache__ out of the repo

import shutil
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def main(argv):
    data = ROOT / "tools" / "fixtures"
    if "--data" in argv:
        i = argv.index("--data")
        data = Path(argv[i + 1]).resolve()
        argv = argv[:i] + argv[i + 2:]
    target = Path(argv[0]).resolve() if argv else Path(tempfile.mkdtemp(prefix="bombridge-preview-"))
    if target.exists() and any(target.iterdir()):
        sys.exit(f"{target} is not empty")
    shutil.copytree(ROOT, target, dirs_exist_ok=True, ignore=shutil.ignore_patterns(".git", "__pycache__"))
    for f in (target / "_insights").glob("*.json"):
        f.unlink()
    (target / "_insights").mkdir(exist_ok=True)
    for f in sorted(data.glob("*.json")):
        shutil.copy(f, target / "_insights" / f.name)
    subprocess.run([sys.executable, "-B", str(target / "tools" / "build_insights.py")], cwd=target, check=True)
    print(f"\nPreview built in {target}\nServe it with:  python -m http.server 8000 --directory \"{target}\"")


if __name__ == "__main__":
    main(sys.argv[1:])
