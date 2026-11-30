# -*- coding: utf-8 -*-
"""CODE 节 AnsiString 常量等长汉化（正确回写 4 字节长度前缀）。

只处理带强结构特征的 Delphi AnsiString 常量：
    [refcount=FFFFFFFF][u32 len][len 字节字符][0x00]
回写长度前缀并以 0 填充剩余；裸 PChar / 无 refcount 的 run 一律不动
（实测改动这类无结构字符串会触发 Application Error）。
"""
import json
import os
import re

import pefile

from trans import placeholders

HERE = os.path.dirname(os.path.abspath(__file__))
STR_RE = re.compile(rb"[\x09\x0a\x0d\x20-\x7e]{3,}")


def load_two():
    """返回 (CODE 专用词典, DFM 回退词典)。"""
    def ld(name):
        path = os.path.join(HERE, name)
        if not os.path.exists(path):
            return {}
        with open(path, encoding="utf-8") as f:
            return json.load(f)

    return ld("dict_code.json"), ld("dict_dfm.json")


def lookup(en, t_code, t_dfm):
    # CODE 同源译文优先，DFM 仅作回退；占位符集合必须一致
    for table in (t_code, t_dfm):
        zh = table.get(en)
        if zh is not None and placeholders(en) == placeholders(zh):
            return zh
    return None


def patch_code(code, t_code, t_dfm, stat, dry=False):
    out = bytearray(code)
    n = len(code)
    for m in list(STR_RE.finditer(code)):
        s, e = m.start(), m.end()
        L = e - s
        en = code[s:e].decode("latin1")
        zh = lookup(en, t_code, t_dfm)
        if zh is None:
            continue
        structured = (
            s >= 8
            and code[s - 8:s - 4] == b"\xff\xff\xff\xff"
            and int.from_bytes(code[s - 4:s], "little") == L
            and e < n
            and code[e] == 0
        )
        if not structured:
            stat["raw_skip"] += 1
            continue
        gbk = zh.encode("gbk")
        if len(gbk) > L:
            stat["too_long"] += 1
            continue
        if not dry:
            out[s - 4:s] = len(gbk).to_bytes(4, "little")
            out[s:e] = gbk + b"\x00" * (L - len(gbk))
        stat["ansi_hit"] += 1
    return bytes(out)


def dry_run(exe):
    t_code, t_dfm = load_two()
    pe = pefile.PE(exe)
    code = next(
        s for s in pe.sections if s.Name.rstrip(b"\x00") == b"CODE"
    ).get_data()
    stat = {"ansi_hit": 0, "raw_skip": 0, "too_long": 0}
    patch_code(code, t_code, t_dfm, stat, dry=True)
    print("dry-run:", stat)


if __name__ == "__main__":
    import sys

    if len(sys.argv) != 2:
        raise SystemExit("用法: py code_patch.py <官方原版 MobaXterm.exe>")
    dry_run(sys.argv[1])
