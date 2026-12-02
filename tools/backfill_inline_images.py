#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
把已归档通知的图片补进正文（一次性回填）
==========================================

背景：企微图文混排的图片以前只挂在「附件」里，正文看不到图；
而且有 3 条的附件被存成了 Python 字典字符串（"{'name':..,'url':..}"），
连附件区都渲染不出来。

本脚本做两件事：
  1. 把附件归一化（字典字符串 → 真对象）
  2. 附件里的图片如果正文还没有引用，就在正文末尾补一块【附图】
     （历史通知无法还原图片原本的位置，只能这么补）

用法：
    python3 tools/backfill_inline_images.py --dry-run    # 先看会改哪些
    python3 tools/backfill_inline_images.py              # 写入
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sqlite3
import sys
import time

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_DB = os.path.join(BASE, "data", "notices.db")

IMG_URL_RE = re.compile(r"\.(?:png|jpe?g|gif|webp|bmp)(?:\?|#|$)", re.I)
BLOCK_TITLE = "【附图】"


def normalize_attachments(raw) -> list:
    """与 server.py 里同名函数保持一致（这里独立实现，避免跨目录 import）。"""
    if isinstance(raw, str):
        raw = [x.strip() for x in re.split(r"[,，;；\n]", raw) if x.strip()]
    if not isinstance(raw, list):
        return []
    out = []
    for a in raw:
        if isinstance(a, dict):
            url = str(a.get("url") or "").strip()
            name = str(a.get("name") or "").strip()
            if url:
                out.append({"name": name or url.rsplit("/", 1)[-1], "url": url})
            elif name:
                out.append(name)
            continue
        if not isinstance(a, str):
            continue
        t = a.strip()
        if not t:
            continue
        m = re.search(r"""['"]url['"]\s*:\s*['"]([^'"]+)['"]""", t)
        if m:
            nm = re.search(r"""['"]name['"]\s*:\s*['"]([^'"]+)['"]""", t)
            out.append({"name": nm.group(1) if nm else m.group(1).rsplit("/", 1)[-1],
                        "url": m.group(1)})
        else:
            out.append(t)
    return out


def images_of(atts: list) -> list:
    return [a for a in atts if isinstance(a, dict) and a.get("url")
            and IMG_URL_RE.search(a["url"])]


def with_image_block(content: str, imgs: list) -> str:
    """把还没引用过的图片补成正文末尾的【附图】块。"""
    body = (content or "").rstrip()
    missing = [a for a in imgs if a["url"] not in body]
    if not missing:
        return content
    lines = [body, "", BLOCK_TITLE] if body else [BLOCK_TITLE]
    for a in missing:
        lines.append("![%s](%s)" % (a.get("name") or "图片", a["url"]))
    return "\n".join(lines)


def main() -> int:
    ap = argparse.ArgumentParser(description="把附件里的图片补进通知正文")
    ap.add_argument("--db", default=DEFAULT_DB)
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    conn = sqlite3.connect(args.db)
    conn.row_factory = sqlite3.Row
    rows = conn.execute("SELECT id, title, content, attachments FROM notices ORDER BY id").fetchall()

    stats = {"normalized": 0, "inlined": 0, "skipped": 0}
    ts = time.strftime("%Y-%m-%d %H:%M:%S")

    for r in rows:
        try:
            before = json.loads(r["attachments"] or "[]")
        except Exception:
            before = r["attachments"]
        after = normalize_attachments(before)
        norm_changed = json.dumps(after, ensure_ascii=False) != (r["attachments"] or "[]")

        imgs = images_of(after)
        new_content = with_image_block(r["content"], imgs) if imgs else (r["content"] or "")
        inline_changed = new_content != (r["content"] or "")

        if not norm_changed and not inline_changed:
            stats["skipped"] += 1
            continue

        flag = []
        if norm_changed:
            stats["normalized"] += 1
            flag.append("附件归一化")
        if inline_changed:
            stats["inlined"] += 1
            flag.append("正文补 %d 张图" % len(imgs))
        print("  id=%-4s %-40s %s" % (r["id"], (r["title"] or "")[:40], "；".join(flag)))
        if args.dry_run:
            continue
        conn.execute(
            "UPDATE notices SET content=?, attachments=?, updated_at=? WHERE id=?",
            (new_content, json.dumps(after, ensure_ascii=False), ts, r["id"]))

    if not args.dry_run:
        conn.commit()
    conn.close()

    print()
    print("  附件归一化: %d 条" % stats["normalized"])
    print("  正文补图  : %d 条" % stats["inlined"])
    print("  无需改动  : %d 条" % stats["skipped"])
    if args.dry_run:
        print("  （--dry-run，未写入）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
