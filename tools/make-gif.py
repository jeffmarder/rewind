# SPDX-FileCopyrightText: 2026 Jeff Marder
# SPDX-License-Identifier: GPL-3.0-or-later
"""Assemble frames recorded with REWIND_RECORD_FLIP into an animated GIF.

Frame durations come from the recorded timestamps, so the animation plays
at its real speed; the first and last frames are held a little longer.
"""

import json
import os
import sys

from PIL import Image

frames_dir, out = sys.argv[1], sys.argv[2]
width = int(os.environ.get("GIF_WIDTH", "900"))
with open(os.path.join(frames_dir, "frames.json")) as f:
    frames = json.load(f)

images, durations = [], []
for i, fr in enumerate(frames):
    im = Image.open(os.path.join(frames_dir, fr["file"])).convert("RGB")
    im = im.resize((width, round(im.height * width / im.width)), Image.LANCZOS)
    images.append(im.quantize(colors=256, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE))
    nxt = frames[i + 1]["t"] if i + 1 < len(frames) else fr["t"] + 1.2
    durations.append(max(20, round((nxt - fr["t"]) * 1000)))
durations[0] = max(durations[0], 900)
images[0].save(out, save_all=True, append_images=images[1:], duration=durations, loop=0,
               optimize=True, disposal=1)
print(f"{len(images)} frames, {os.path.getsize(out) // 1024} KB")
