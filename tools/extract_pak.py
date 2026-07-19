#!/usr/bin/env python3
"""
Enfusion .pak extractor (Arma Reforger).

Reads the FORM/PAC1 container used by Arma Reforger's addons/**/*.pak files and
writes out selected files, preserving their in-engine directory paths.

Container format (reverse-engineered):

    FORM <u32be size> PAC1
      HEAD <u32be size> <metadata>
      DATA <u32be size> <concatenated payloads: zlib (78 9c) or stored raw>
      FILE <u32be size> <pre-order directory tree / TOC>

TOC entries (first byte selects the kind):
    dir  : 0x00.. -> namelen(u16be) name childcount(u32le) then children
    file : 0x01   -> namelen(u8) name offset(u32le abs) csize(u32le) usize(u32le) trailer(12)

Payloads are read at their absolute file offset; a zlib header means inflate,
otherwise the bytes are stored verbatim.

Usage:
    python3 extract_pak.py --game "/.../Arma Reforger/addons" --out ./ --ext .c
"""
import argparse
import glob
import os
import struct
import sys
import zlib

sys.setrecursionlimit(1_000_000)


def read_toc(path):
    f = open(path, "rb")
    if f.read(4) != b"FORM":
        f.close()
        return None, None
    f.seek(0)
    hdr = f.read(12)  # FORM + u32be size + PAC1
    if hdr[8:12] != b"PAC1":
        f.close()
        return None, None
    off = 12
    while True:
        f.seek(off)
        h = f.read(8)
        if len(h) < 8:
            break
        magic, csize = h[:4], struct.unpack(">I", h[4:8])[0]
        if magic == b"FILE":
            return f, f.read(csize)
        off += 8 + csize
    f.close()
    return None, None


def parse_tree(toc):
    u16be = lambda p: struct.unpack(">H", toc[p:p + 2])[0]
    u32le = lambda p: struct.unpack("<I", toc[p:p + 4])[0]
    files = []

    def node(pos, path):
        if toc[pos] == 0x01:  # file
            nl = toc[pos + 1]
            name = toc[pos + 2:pos + 2 + nl].decode("utf-8", "replace")
            mp = pos + 2 + nl
            offset, csize, usize = u32le(mp), u32le(mp + 4), u32le(mp + 8)
            files.append((path + "/" + name, offset, csize, usize))
            return mp + 24
        # directory
        nl = u16be(pos)
        name = toc[pos + 2:pos + 2 + nl].decode("utf-8", "replace")
        cc = u32le(pos + 2 + nl)
        p = pos + 2 + nl + 4
        for _ in range(cc):
            p = node(p, path + "/" + name)
        return p

    root_children = u32le(2)
    p = 6
    for _ in range(root_children):
        p = node(p, "")
    return files


def extract(game_dir, out_dir, exts):
    exts = {e if e.startswith(".") else "." + e for e in exts}
    paks = []
    for sub in ("core", "data"):
        paks += sorted(glob.glob(os.path.join(game_dir, sub, "*.pak")))
    if not paks:
        paks = sorted(glob.glob(os.path.join(game_dir, "**", "*.pak"), recursive=True))

    total = written = 0
    for pak in paks:
        f, toc = read_toc(pak)
        if not toc:
            continue
        fsize = os.path.getsize(pak)
        try:
            files = parse_tree(toc)
        except Exception as e:
            print(f"  ! parse failed for {os.path.basename(pak)}: {e}")
            f.close()
            continue
        n = 0
        for path, offset, csize, usize in files:
            if os.path.splitext(path)[1].lower() not in exts:
                continue
            if offset + csize > fsize or csize > usize:
                continue
            f.seek(offset)
            raw = f.read(csize)
            if raw[:2] == b"\x78\x9c":
                try:
                    data = zlib.decompress(raw)
                except zlib.error:
                    continue
            else:
                data = raw
            dst = os.path.join(out_dir, path.lstrip("/"))
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            with open(dst, "wb") as w:
                w.write(data)
            n += 1
        if n:
            print(f"  {os.path.basename(pak):16} {n:>6} files")
        written += n
        total += len(files)
        f.close()
    print(f"\ndone: {written} files written ({total} entries scanned across {len(paks)} paks)")


def main():
    ap = argparse.ArgumentParser(description="Extract Enfusion .pak script/text files.")
    ap.add_argument("--game", required=True, help="path to '.../Arma Reforger/addons'")
    ap.add_argument("--out", default="./", help="output directory (default: ./)")
    ap.add_argument("--ext", nargs="+", default=[".c"], help="extensions to extract (default: .c)")
    args = ap.parse_args()
    extract(args.game, args.out, args.ext)


if __name__ == "__main__":
    main()
