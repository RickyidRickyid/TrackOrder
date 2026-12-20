"""曲序：黑胶唱片与三轨封套。标准库绘制，按目标尺寸调整细节。"""

import math
import os
import struct
import zlib

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "assets", "app.ico")


def mix(a, b, ratio):
    k = min(1, max(0, ratio))
    return tuple(round(u + (v - u) * k) for u, v in zip(a, b))


def artwork(x, y, size):
    # Coordinates use a 100-unit square. Small icons omit the fine grooves.
    small = size <= 24
    dx, dy = x - 62, y - 50
    r = math.hypot(dx, dy)
    disc = (0, 0, 0, 0)
    if r < 37:
        gloss = abs((0.54 * dx - 0.84 * dy) / max(r, .01)) ** 9
        grey = int(43 * gloss)
        if not small and 16 < r < 34:
            grey += int(11 * (1 + math.cos(3.45 * r)))
        disc = (22 + grey, 22 + grey, 28 + grey, 255)
        if r > (35.5 if small else 36.2):
            disc = (99, 95, 97, 255)
        if r < 14:
            disc = (255, 173, 89, 255)
        if r < 9 and not small:
            disc = (255, 128, 65, 255)
        if r < 3.3:
            disc = (42, 29, 29, 255)

    # Die-cut sleeve with a small thumb notch.
    edge = math.hypot(max(abs(x - 30) - 18, 0), max(abs(y - 50) - 30, 0))
    if edge > 11 or (not small and math.hypot(x - 62, y - 50) < 9):
        return disc
    ink = mix((255, 158, 83), (237, 57, 29), (y + .24*x - 10)/90)
    if edge > 10.2 and y < 44 and not small:
        ink = mix(ink, (255, 222, 174), .6)
    if x > 57 and not small:
        ink = mix(ink, (177, 47, 20), .3)
    # The final track curls into the bowl of a single eighth note.
    cream = (255, 248, 227, 255)
    def stroke(x1, x2, cy):
        return math.hypot(x - min(x2, max(x1, x)), y - cy) < (4.4 if small else 3.9)
    if stroke(15, 42, 30) or stroke(15, 28, 46) or stroke(15, 21, 62):
        return cream
    if 38 < x < 46 and 30 <= y <= 64:
        return cream
    if ((x - 35.5) / 10.6) ** 2 + ((y - 65.5 + .23 * (x - 35.5)) / 8.6) ** 2 < 1:
        return cream
    return (*ink, 255)


def render(size, ss=4):
    scale = 100 / (size * ss)
    canvas = [[artwork((x + .5)*scale, (y + .5)*scale, size)
               for x in range(size * ss)] for y in range(size * ss)]
    # 盒式降采样
    out = [[(0, 0, 0, 0)] * size for _ in range(size)]
    n = ss * ss
    for oy in range(size):
        for ox in range(size):
            ar = ag = ab = aa = 0
            for dy in range(ss):
                row = canvas[oy * ss + dy]
                for dx in range(ss):
                    p = row[ox * ss + dx]
                    ar += p[0] * p[3]
                    ag += p[1] * p[3]
                    ab += p[2] * p[3]
                    aa += p[3]
            if aa == 0:
                out[oy][ox] = (0, 0, 0, 0)
            else:
                out[oy][ox] = (ar // aa, ag // aa, ab // aa, aa // n)
    return out


def png_bytes(pixels) -> bytes:
    size = len(pixels)
    raw = bytearray()
    for row in pixels:
        raw.append(0)
        for r, g, b, a in row:
            raw += bytes((r, g, b, a))

    def chunk(tag, data):
        return (struct.pack(">I", len(data)) + tag + data
                + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF))

    ihdr = struct.pack(">IIBBBBB", size, size, 8, 6, 0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr)
            + chunk(b"IDAT", zlib.compress(bytes(raw), 9)) + chunk(b"IEND", b""))


def bmp_bytes(pixels) -> bytes:
    size = len(pixels)
    hdr = struct.pack("<IiiHHIIiiII", 40, size, size * 2, 1, 32, 0, 0, 0, 0, 0, 0)
    body = bytearray()
    for y in range(size - 1, -1, -1):          # BMP 自下而上
        for x in range(size):
            r, g, b, a = pixels[y][x]
            body += bytes((b, g, r, a))
    mask_row = ((size + 31) // 32) * 4
    return hdr + bytes(body) + bytes(mask_row * size)


def main():
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    sizes = [256, 128, 96, 64, 48, 40, 32, 24, 20, 16]
    blobs = []
    for s in sizes:
        px = render(s)
        blobs.append(png_bytes(px) if s >= 256 else bmp_bytes(px))

    count = len(sizes)
    header = struct.pack("<HHH", 0, 1, count)
    offset = 6 + 16 * count
    entries = b""
    for s, blob in zip(sizes, blobs):
        entries += struct.pack("<BBBBHHII", 0 if s >= 256 else s, 0 if s >= 256 else s,
                               0, 0, 1, 32, len(blob), offset)
        offset += len(blob)
    with open(OUT, "wb") as f:
        f.write(header + entries + b"".join(blobs))
    with open(os.path.join(ROOT, "web", "app.ico"), "wb") as f:
        f.write(header + entries + b"".join(blobs))
    with open(os.path.join(ROOT, "web", "brand.png"), "wb") as f:
        f.write(blobs[0])
    print(f"icon -> {OUT}  ({os.path.getsize(OUT)} bytes, {count} sizes)")


if __name__ == "__main__":
    main()
