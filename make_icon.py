"""Generate a crisp multi-resolution glowing Arc Reactor .ico for N.O.V.A."""

from __future__ import annotations

import math
from pathlib import Path

from PIL import Image, ImageDraw


def generate_icon(out_path: Path) -> None:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    size = 512
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    cx = cy = size // 2

    # Dark obsidian circular core
    draw.ellipse((16, 16, size - 16, size - 16), fill=(4, 12, 24, 255))

    # Soft cyan outer glow rings
    for r, alpha, width in ((228, 70, 14), (210, 140, 10), (192, 235, 16)):
        draw.ellipse(
            (cx - r, cy - r, cx + r, cy + r),
            outline=(0, 229, 255, alpha),
            width=width,
        )

    # Segmented turbine arc wedges
    for i in range(6):
        a0 = i * 60 + 8
        a1 = a0 + 44
        draw.arc((98, 98, size - 98, size - 98), a0, a1, fill=(56, 189, 248, 220), width=18)

    # Glowing inner energy core
    for r, col in (
        (106, (0, 180, 255, 110)),
        (82, (0, 229, 255, 210)),
        (56, (186, 245, 255, 245)),
        (34, (245, 254, 255, 255)),
    ):
        draw.ellipse((cx - r, cy - r, cx + r, cy + r), fill=col)

    # Stark triangular inner coil
    pts = []
    for i in range(3):
        ang = math.radians(90 + i * 120)
        pts.append((cx + math.cos(ang) * 72, cy + math.sin(ang) * 72))
    draw.polygon(pts, outline=(255, 255, 255, 220), width=7)

    sizes = [(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)]
    img.save(str(out_path), format="ICO", sizes=sizes)


if __name__ == "__main__":
    target = Path(__file__).resolve().parent / "assets" / "nova.ico"
    generate_icon(target)
    print("Generated:", target)
