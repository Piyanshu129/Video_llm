"""Pick, preview and create themes.

  python theme_tool.py --list                              # show presets + your saved themes
  python theme_tool.py --preview neon                      # preview image of a theme
  python theme_tool.py reference.jpg --name mystyle        # copy the look of an image
  python theme_tool.py reference.mp4 --name mystyle --llm  # + local vision LLM (Ollama) reads the style

Then use it:  python make_short.py --topic "..." --theme mystyle
(or set THEME=mystyle as an environment variable / GitHub variable)
"""
import argparse
import glob
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from render import render_preview  # noqa: E402
from themes import PRESETS, THEME_DIR, load_theme, save_theme, theme_from_reference  # noqa: E402

PREVIEW_DIR = os.path.join(HERE, "theme_previews")
SAMPLE = os.path.join(HERE, "examples", "day01_ai_ml_dl.json")


def preview(theme, name):
    os.makedirs(PREVIEW_DIR, exist_ok=True)
    with open(SAMPLE) as f:
        script = json.load(f)
    out = render_preview(script, 1, os.path.join(PREVIEW_DIR, f"{name}.png"), theme=theme)
    print(f"Preview saved: {out}")
    if sys.platform == "darwin":
        subprocess.run(["open", out], check=False)  # opens in Preview on a Mac
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("reference", nargs="?", help="image or video to copy the style from")
    ap.add_argument("--name", help="name to save the new theme as")
    ap.add_argument("--llm", action="store_true", help="also ask a local Ollama vision model to read the style")
    ap.add_argument("--preview", metavar="THEME", help="preview an existing preset or saved theme")
    ap.add_argument("--list", action="store_true")
    args = ap.parse_args()

    if args.list:
        print("Presets:", ", ".join(PRESETS))
        saved = [os.path.splitext(os.path.basename(p))[0] for p in glob.glob(os.path.join(THEME_DIR, "*.json"))]
        print("Saved:  ", ", ".join(saved) or "(none yet)")
        return
    if args.preview:
        preview(load_theme(args.preview), args.preview)
        return
    if not args.reference:
        ap.print_help()
        return

    name = args.name or os.path.splitext(os.path.basename(args.reference))[0]
    print(f"Reading style from {args.reference} ...")
    theme = theme_from_reference(args.reference, use_llm=args.llm)
    path = save_theme(theme, name)
    print(json.dumps(theme, indent=2))
    print(f"Theme saved: {path}")
    preview(theme, name)
    print(f'\nUse it:  python make_short.py --topic "..." --theme {name}')


if __name__ == "__main__":
    main()
