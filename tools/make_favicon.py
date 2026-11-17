#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
生成站点图标（纯标准库，无第三方依赖）
======================================

产出：
    public/favicon.svg           门户图标（房子 = 导航中心）
    public/favicon-notices.svg   通知中心图标（铃铛），两个页面的标签页因此可区分
    public/favicon.ico           32×32 + 16×16，给不认 SVG 的旧浏览器/书签用

为什么自己画一版而不是直接抓官网 logo：
    官网是彩色位图，缩到 16×16 会糊成一团；标签页图标要的是「小尺寸下的辨识度」。
    这里用的是和站内品牌块一致的观感——深蓝圆角方块 + 白色符号，
    颜色取自 common.css 的 --side-bg（#1e3a8a），所以和页面是一套的。
    想换成官方 logo 的话，替换 public/favicon.svg 即可，不用动代码。

用法：
    python3 tools/make_favicon.py            # 重新生成全部图标
"""

from __future__ import annotations

import os
import struct
import zlib

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PUBLIC = os.path.join(BASE, "public")

BG = (0x1e, 0x3a, 0x8a)      # 与 common.css --side-bg 一致
FG = (0xff, 0xff, 0xff)


# ---------------------------------------------------------------- SVG

SVG_HOUSE = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32" role="img" aria-label="导航中心">
  <rect width="32" height="32" rx="7" fill="#1e3a8a"/>
  <path d="M16 5.6 3.4 16.4h4.1V27h17V16.4h4.1z" fill="#ffffff"/>
</svg>
"""

SVG_BELL = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32" role="img" aria-label="重要通知中心">
  <rect width="32" height="32" rx="7" fill="#1e3a8a"/>
  <path d="M16 5.4c-3.9 0-7 3.2-7 7.1 0 4.7-1.5 7.6-2.7 9.4-.3.4 0 .9.5.9h18.4c.5 0 .8-.5.5-.9-1.2-1.8-2.7-4.7-2.7-9.4 0-3.9-3.1-7.1-7-7.1z" fill="#ffffff"/>
  <circle cx="16" cy="25.8" r="2.5" fill="#ffffff"/>
</svg>
"""


# ---------------------------------------------------------------- 光栅化

def _in_rounded_rect(x, y, w, h, r) -> bool:
    """点是否落在圆角矩形内（图标底色）。"""
    if x < 0 or y < 0 or x >= w or y >= h:
        return False
    cx = min(max(x, r), w - r)
    cy = min(max(y, r), h - r)
    if x in (cx,) or y in (cy,):
        return True
    dx, dy = x - cx, y - cy
    return dx * dx + dy * dy <= r * r


def _in_polygon(x, y, pts) -> bool:
    """射线法判断点在多边形内。"""
    inside = False
    n = len(pts)
    for i in range(n):
        x1, y1 = pts[i]
        x2, y2 = pts[(i + 1) % n]
        if (y1 > y) != (y2 > y):
            xin = (x2 - x1) * (y - y1) / (y2 - y1) + x1
            if x < xin:
                inside = not inside
    return inside


def _house_polygon(size):
    """房子轮廓（按 32 单位坐标设计，再按 size 缩放）。"""
    s = size / 32.0
    pts = [(16, 5.6), (3.4, 16.4), (7.5, 16.4), (7.5, 27.0),
           (24.5, 27.0), (24.5, 16.4), (28.6, 16.4)]
    return [(x * s, y * s) for x, y in pts]


def render(size: int, glyph: str) -> list:
    """返回逐行 RGBA 字节（每行带 filter 字节会另加）。"""
    radius = size * 7.0 / 32.0
    poly = _house_polygon(size) if glyph == "house" else None
    bell_cx, bell_cy = size * 16 / 32.0, size * 12.5 / 32.0
    bell_r = size * 6.5 / 32.0
    bell_base_y = size * 21.5 / 32.0
    clap_cy, clap_r = size * 25.8 / 32.0, size * 2.5 / 32.0

    rows = []
    for y in range(size):
        row = bytearray()
        for x in range(size):
            px, py = x + 0.5, y + 0.5
            if not _in_rounded_rect(px, py, size, size, radius):
                row += bytes((0, 0, 0, 0))          # 圆角外透明
                continue
            inside = False
            if glyph == "house":
                inside = _in_polygon(px, py, poly)
            else:
                u = size / 32.0
                # 铃铛：上半圆 + 向下线性外扩的裙摆 + 平沿 + 铃舌
                if (px - bell_cx) ** 2 + (py - bell_cy) ** 2 <= bell_r * bell_r:
                    inside = True
                elif bell_cy <= py <= size * 21.0 / 32.0:
                    # 半宽从圆半径线性扩到 8.8
                    t = (py - bell_cy) / max(1e-6, size * 21.0 / 32.0 - bell_cy)
                    if abs(px - bell_cx) <= (bell_r + (8.8 - 6.5) * t * u):
                        inside = True
                elif size * 21.0 / 32.0 <= py <= size * 23.2 / 32.0:
                    if abs(px - bell_cx) <= 9.0 * u:      # 平沿
                        inside = True
                elif (px - bell_cx) ** 2 + (py - clap_cy) ** 2 <= clap_r * clap_r:
                    inside = True
            row += bytes((*(FG if inside else BG), 255))
        rows.append(bytes(row))
    return rows


def png_bytes(size: int, glyph: str) -> bytes:
    """最小 PNG 编码：8 位 RGBA、无隔行。"""
    rows = render(size, glyph)
    raw = b"".join(b"\x00" + r for r in rows)      # filter type 0

    def chunk(tag: bytes, data: bytes) -> bytes:
        return (struct.pack(">I", len(data)) + tag + data
                + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF))

    ihdr = struct.pack(">IIBBBBB", size, size, 8, 6, 0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n"
            + chunk(b"IHDR", ihdr)
            + chunk(b"IDAT", zlib.compress(raw, 9))
            + chunk(b"IEND", b""))


def ico_bytes(images: list) -> bytes:
    """ICO 容器（内嵌 PNG，Windows Vista+ 支持）。images = [(size, png)]"""
    n = len(images)
    header = struct.pack("<HHH", 0, 1, n)
    offset = 6 + 16 * n
    entries, blobs = b"", b""
    for size, png in images:
        # 宽度/高度写 0 表示 256；这里都 <= 48，直接写实际值
        entries += struct.pack("<BBBBHHII", size % 256, size % 256, 0, 0, 1, 32,
                               len(png), offset + len(blobs))
        blobs += png
    return header + entries + blobs


# ---------------------------------------------------------------- 主流程

def main() -> int:
    os.makedirs(PUBLIC, exist_ok=True)

    for name, svg in (("favicon.svg", SVG_HOUSE), ("favicon-notices.svg", SVG_BELL)):
        path = os.path.join(PUBLIC, name)
        with open(path, "w", encoding="utf-8", newline="\n") as f:
            f.write(svg)
        print(f"  {name:<22} {os.path.getsize(path):>6} B  (SVG)")

    # .ico 用「房子」：它是整站默认图标（门户是首页）
    images = [(32, png_bytes(32, "house")), (16, png_bytes(16, "house"))]
    ico_path = os.path.join(PUBLIC, "favicon.ico")
    with open(ico_path, "wb") as f:
        f.write(ico_bytes(images))
    print(f"  {'favicon.ico':<22} {os.path.getsize(ico_path):>6} B  (32+16, 内嵌 PNG)")

    # 顺便存一份 PNG，方便别处引用（如邮件签名、书签）
    png_path = os.path.join(PUBLIC, "favicon-192.png")
    with open(png_path, "wb") as f:
        f.write(png_bytes(192, "house"))
    print(f"  {'favicon-192.png':<22} {os.path.getsize(png_path):>6} B  (192×192)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
