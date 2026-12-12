"""Render the bundled Script/MotionPack.anm2 with Lua 5.1 and Pillow."""

import argparse
import math
from pathlib import Path
import subprocess

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
EFFECT = ROOT / "Script/MotionPack.anm2"
DELAY_MS = 50
FRAME_COUNT = 43
CELL_W, CELL_H = 200, 124
PANEL = "#203143"
PAPER = (112, 224, 201)
INK = (23, 49, 62)
ENGLISH = ["Paper landing", "Subtitle slide", "Breathing", "Four ticks", "Shrink out", "Paper glide"]

# The generated effect is trusted build output. Load it once, reset the mock host
# for every sample, and use the same defaults as the effect's UI.
DRIVER = """
local effect = assert(loadfile(arg[1]))
speed, delay, stagger, playback = 100, 0, 0, 0
for f = 0, tonumber(arg[2]) - 1 do
    for i = 4, #arg do
        preset = tonumber(arg[i])
        obj = {time=f*tonumber(arg[3])/1000, index=0, ox=0, oy=0, rz=0, sx=1, sy=1, alpha=1}
        effect()
        print(obj.ox, obj.oy, obj.rz, obj.sx, obj.alpha)
    end
end
"""


def presets():
    lines = EFFECT.read_text(encoding="utf-8-sig").splitlines()
    line = next(s for s in lines if s.startswith("--select@preset:"))
    entries = [item.rsplit("=", 1) for item in line.split(",")[1:]]
    if len(entries) != 6:
        raise ValueError("The contact sheet expects six bundled presets")
    return entries


def font_for(size, japanese):
    if japanese:
        return ImageFont.truetype(str(japanese), size=size)
    return ImageFont.load_default(size=size)


def render_marker(draw, center, state):
    x, y, angle, scale, opacity = state
    cx = center[0] + 0.66 * x
    cy = center[1] + 0.66 * y
    radians = math.radians(angle)
    cs, sn = math.cos(radians) * scale, math.sin(radians) * scale

    def polygon(vertices, color):
        points = [(cx + a * cs - b * sn, cy + a * sn + b * cs) for a, b in vertices]
        draw.polygon(points, fill=(*color, round(opacity * 255)))

    polygon([(-27, -16), (14, -16), (27, -3), (27, 16), (-27, 16)], PAPER)
    polygon([(14, -16), (27, -3), (14, -3)], (219, 248, 238))
    polygon([(-18, 4), (-5, 4), (-5, 7), (-18, 7)], INK)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--lua", default="lua5.1")
    parser.add_argument("--font", type=Path, help="Japanese font file")
    parser.add_argument("--out", type=Path, default=ROOT / "docs/preview.gif")
    args = parser.parse_args()
    entries = presets()
    ids = [number for _, number in entries]
    run = subprocess.run([args.lua, "-", str(EFFECT), str(FRAME_COUNT), str(DELAY_MS), *ids],
                         input=DRIVER, text=True, capture_output=True, check=True)
    states = [tuple(map(float, line.split())) for line in run.stdout.splitlines()]
    if len(states) != FRAME_COUNT * len(entries) or any(len(row) != 5 for row in states):
        raise ValueError("Incomplete Lua output")

    title_font = font_for(20, args.font)
    label_font = font_for(14, args.font)
    minor_font = font_for(12, args.font)
    labels = [name for name, _ in entries] if args.font else ENGLISH
    title = "MotionPack"
    caption = "Luaシミュレーション" if args.font else "Lua simulation"
    background = Image.new("RGB", (624, 316), "#122131")
    draw = ImageDraw.Draw(background)
    draw.text((14, 8), title, font=title_font, fill="#eef4f3")
    draw.text((611, 20), caption, font=minor_font, fill="#a5b7c4", anchor="rm")
    centers = []
    for i, label in enumerate(labels):
        left = 6 + (i % 3) * 204
        top = 44 + (i // 3) * 130
        draw.rounded_rectangle((left, top, left + CELL_W, top + CELL_H), radius=8, fill=PANEL)
        draw.text((left + 12, top + 6), label, font=label_font, fill="#eff7fa")
        cx, cy = left + CELL_W / 2, top + 76
        draw.line((cx - 6, cy, cx + 6, cy), fill="#687b88")
        draw.line((cx, cy - 6, cx, cy + 6), fill="#687b88")
        centers.append((cx, cy))
    images = []
    for frame in range(FRAME_COUNT):
        canvas = background.copy()
        overlay = Image.new("RGBA", canvas.size)
        drawing = ImageDraw.Draw(overlay)
        for i, center in enumerate(centers):
            render_marker(drawing, center, states[frame * len(entries) + i])
        canvas.paste(overlay, mask=overlay.getchannel("A"))
        images.append(canvas)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    images[0].save(args.out, save_all=True, append_images=images[1:], loop=0,
                   duration=DELAY_MS, optimize=True, disposal=1)


if __name__ == "__main__":
    main()
