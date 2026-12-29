#!/usr/bin/env python3
"""代码作曲 / 代码音效的采样乐器库。

  codeaudio.py packs                                列出采样库和是否已下载
  codeaudio.py packs --fetch instruments-vsco2ce    下载一个(可断点续传)
  codeaudio.py packs --remove instruments-vsco2ce   删除一个
作曲与音效本身用 python3 modules/genmedia.py music|sfx --script <脚本.py>。
"""
import argparse
import sys

import _common  # noqa: F401
from modules.codeaudio import CodeAudioError, fetch


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("packs")
    g = p.add_mutually_exclusive_group()
    g.add_argument("--fetch", metavar="NAME")
    g.add_argument("--remove", metavar="NAME")
    a = ap.parse_args(argv)
    try:
        if a.fetch:
            print(fetch.fetch_pack(a.fetch, lambda d, n: print(f"  {d / 1e6:.0f} / {(n or 0) / 1e6:.0f} MB", file=sys.stderr)))
        elif a.remove:
            print(fetch.remove_pack(a.remove))
        else:
            for r in fetch.pack_status():
                print(f"{'✓' if r['installed'] else '–'} {r['name']}  {r['size'] / 1e6:.0f} MB")
    except CodeAudioError as e:
        print(f"✗ {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
