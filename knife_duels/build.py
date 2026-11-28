#!/usr/bin/env python3
"""Embed the three GLBs into game.template.html -> knife_duels.html (single self-contained file)."""
import base64, json, sys
from pathlib import Path
here = Path(__file__).parent
src = {"player": sys.argv[1], "lobby": sys.argv[2], "sands": sys.argv[3]}
assets = {k: base64.b64encode(Path(v).read_bytes()).decode() for k, v in src.items()}
html = (here / "game.template.html").read_text().replace("__ASSETS__", json.dumps(assets))
(here / "knife_duels.html").write_text(html)
print("wrote", here / "knife_duels.html", len(html) // 1024, "KB")
