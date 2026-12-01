# -*- coding: utf-8 -*-
"""端到端总装入口：DFM + RT_STRING + CODE + EXEFILE(SEPARAMS/HOTKEYS) -> 汉化 PE。

用法:
    py build_all.py <官方原版 MobaXterm.exe> <输出汉化版.exe>

示例:
    py build_all.py MobaXterm_Personal_26.6.exe MobaXterm_26.6_CN.exe

仅对输入文件做只读处理，汉化结果写入指定的新文件，不会修改原程序。
Personal 版与 Professional 版主程序同构，同一套补丁均可处理。
"""
import os
import sys

import pefile

import code_patch as codept
from build_separams import build_exefile_resources
from pe_rsrc import load_tree, rebuild
from trans import DfmRewriter, load_table, rewrite_string_block

HERE = os.path.dirname(os.path.abspath(__file__))
TABLE = load_table(
    os.path.join(HERE, "dict_dfm.json"),
    os.path.join(HERE, "dict_code.json"),
)
T_CODE, T_DFM = codept.load_two()
RT_RCDATA = pefile.RESOURCE_TYPE["RT_RCDATA"]
RT_STRING = pefile.RESOURCE_TYPE["RT_STRING"]


def verify_dfm(new):
    chk = DfmRewriter(new, TABLE)
    assert chk.read(4) == b"TPF0"
    chk.object()
    assert chk.i == len(new), "DFM 改写后复解析游标不一致"


def build(in_path, out_path):
    _pe, _info, leaves = load_tree(in_path)
    replacements = {}
    st = {"dfm_forms": 0, "dfm_hit": 0, "str_hit": 0}

    # 1) DFM 窗体（TPF0）与 RT_STRING 字符串表
    for tk, nk, lang, _cp, data in leaves:
        if tk == ("i", RT_RCDATA) and data[:4] == b"TPF0":
            rw = DfmRewriter(data, TABLE)
            new = rw.run()
            verify_dfm(new)
            replacements[(tk, nk, lang)] = new
            st["dfm_forms"] += 1
            st["dfm_hit"] += rw.hit
        elif tk == ("i", RT_STRING):
            sstat = {"hit": 0}
            replacements[(tk, nk, lang)] = rewrite_string_block(data, TABLE, sstat)
            st["str_hit"] += sstat["hit"]

    # 2) EXEFILE 内的 SEPARAMS / HOTKEYS（LZMA alone 重打包）
    exe_repl = build_exefile_resources(leaves)
    for (_tn, _nm), (payload, _s) in exe_repl.items():
        for tk, nk, lang, _cp, _data in leaves:
            if tk == ("n", _tn) and nk == ("n", _nm):
                replacements[(tk, nk, lang)] = payload
    st["exe_res"] = list(exe_repl.keys())

    # 3) CODE 节结构化 AnsiString（等长，回调内断言长度不变）
    code_stat = {"ansi_hit": 0, "raw_skip": 0, "too_long": 0, "kept_english": 0}

    def code_patch(buf):
        return codept.patch_code(buf, T_CODE, T_DFM, code_stat)

    # 4) 重建 .rsrc、回写 CODE、去除失效签名
    res = rebuild(in_path, out_path, replacements, code_patch=code_patch, code_stat=code_stat)
    st["code"] = code_stat
    return st, res


def main():
    if len(sys.argv) != 3:
        raise SystemExit(__doc__)
    inp, outp = sys.argv[1], sys.argv[2]
    print("输入:", inp)
    st, res = build(inp, outp)
    print("DFM 窗体:", st["dfm_forms"], " DFM 命中:", st["dfm_hit"])
    print("RT_STRING 命中:", st["str_hit"])
    print("CODE:", st["code"])
    print("EXEFILE:", st["exe_res"])
    print("PE 重建:", res)
    print("输出:", outp)


if __name__ == "__main__":
    main()
