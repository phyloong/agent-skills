#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""从 deveco run --format json 的 NDJSON 事件流中抽取 type=="text" 事件的 part.text。

用法（任何 shell，管道喂入）：
    deveco run --format json "<问题>" 2>&1 | python3 deveco_text_filter.py
    deveco run --format json "<问题>" 2>&1 | python deveco_text_filter.py   # Windows

输出为所有 text 事件 part.text 按行拼接；非 JSON 行（如 "> build" 头部、
"✗ Skill" 警告、"$ ..." 命令回显）自动跳过。
"""

import json
import sys


def main() -> None:
    parts: list[str] = []
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            # 跳过非 JSON 行（构建头、警告、命令回显等）
            continue
        if event.get("type") == "text":
            text = event.get("part", {}).get("text", "")
            if text:
                parts.append(text)
    sys.stdout.write("\n".join(parts))


if __name__ == "__main__":
    main()
