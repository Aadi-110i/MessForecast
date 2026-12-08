"""Check the kitchen CSS against the design system contract.

No screen may name a colour or a font stack directly: everything comes
from the token file. This looks for the colours that slip in by hand.
"""

import io
import os
import re

ROOT = r"D:\Projects\MessForecast"

FILES = [
    "static/css/kitchen.css",
    "static/css/app.css",
    "static/css/landing.css",
    "static/css/auth.css",
]

#: A hex colour, or a raw rgb()/hsl() with numbers in it.
COLOUR = re.compile(r"#[0-9a-fA-F]{3,8}\b|\brgba?\(\s*\d|\bhsla?\(\s*\d")
#: A font stack named directly rather than through a token.
FONT = re.compile(r"font-family:\s*(?!var\()[^;]+;")

for name in FILES:
    path = os.path.join(ROOT, name)
    if not os.path.exists(path):
        continue
    with io.open(path, encoding="utf-8") as handle:
        lines = handle.readlines()

    colours = []
    fonts = []
    for number, line in enumerate(lines, start=1):
        stripped = line.strip()
        if stripped.startswith("*") or stripped.startswith("/*"):
            continue
        if COLOUR.search(line):
            colours.append((number, stripped[:90]))
        if FONT.search(line):
            fonts.append((number, stripped[:90]))

    print(f"=== {name} ===")
    print(f"  raw colours : {len(colours)}")
    for number, text in colours[:8]:
        print(f"    {number}: {text}")
    print(f"  raw font stacks: {len(fonts)}")
    for number, text in fonts[:8]:
        print(f"    {number}: {text}")
