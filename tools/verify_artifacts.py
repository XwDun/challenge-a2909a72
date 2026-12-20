#!/usr/bin/env python3
"""Independent check: follow every source_locator back into the case materials
and compare the title stored at that JSON pointer with the candidate title.

Run: python3 verify_artifacts.py <case_dir> <result.json>
"""

import json
import os
import sys


def walk_pointer(obj, pointer):
    cur = obj
    for raw in pointer.strip("/").split("/"):
        token = raw.replace("~1", "/").replace("~0", "~")
        if isinstance(cur, list):
            cur = cur[int(token)]
        else:
            cur = cur[token]
    return cur


def main():
    case_dir, result_path = sys.argv[1], sys.argv[2]
    result = json.load(open(result_path, encoding="utf-8"))
    files = {}

    ok = 0
    for c in result["candidates"]:
        loc = c.get("source_locator") or {}
        rel = loc.get("file") or ""
        pointer = loc.get("pointer") or ""
        path = os.path.normpath(os.path.join(case_dir, rel))
        if path not in files:
            files[path] = json.load(open(path, encoding="utf-8"))
        target = walk_pointer(files[path], pointer)
        title = target.get("title") or target.get("display_name") or ""
        if isinstance(title, list):
            title = title[0] if title else ""
        same = title.strip().lower().startswith(c["title"].strip().lower()[:40])
        ok += bool(same)
        print(f"{c['rank']:2d} {'OK ' if same else 'BAD'} {os.path.basename(path):22s} {pointer:22s} {title[:60]}")
    print(f"resolved {ok}/{len(result['candidates'])}")


if __name__ == "__main__":
    main()
