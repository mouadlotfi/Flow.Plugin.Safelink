"""Generate Images/icon.png - run once, commit the result."""
import math
import struct
import zlib
from pathlib import Path

W = H = 64
BG = (59, 130, 246, 255)
FG = (255, 255, 255, 255)
R = 14


def inside_rounded(x, y):
    if R <= x <= W - R or R <= y <= H - R:
        return True
    cx = R if x < R else W - R - 1
    cy = R if y < R else H - R - 1
    return (x - cx) ** 2 + (y - cy) ** 2 <= R * R


def ring(x, y, cx, cy, radius, thickness):
    d = math.hypot(x - cx, y - cy)
    return radius - thickness / 2 <= d <= radius + thickness / 2


rows = []
for y in range(H):
    row = []
    for x in range(W):
        if not inside_rounded(x, y):
            row.append((0, 0, 0, 0))
        elif ring(x, y, 25, 39, 10, 6) or ring(x, y, 39, 25, 10, 6):
            row.append(FG)
        else:
            row.append(BG)
    rows.append(row)

raw = b"".join(b"\x00" + b"".join(bytes(p) for p in row) for row in rows)


def chunk(tag, data):
    return struct.pack(">I", len(data)) + tag + data + struct.pack(
        ">I", zlib.crc32(tag + data) & 0xFFFFFFFF
    )


png = (
    b"\x89PNG\r\n\x1a\n"
    + chunk(b"IHDR", struct.pack(">IIBBBBB", W, H, 8, 6, 0, 0, 0))
    + chunk(b"IDAT", zlib.compress(raw, 9))
    + chunk(b"IEND", b"")
)

Path("Images").mkdir(exist_ok=True)
Path("Images/icon.png").write_bytes(png)
print("wrote Images/icon.png", len(png), "bytes", W, "x", H)
