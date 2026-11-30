# -*- coding: utf-8 -*-
"""SEPARAMS / HOTKEYS 文本资源汉化与 LZMA alone 重打包。

翻译规则（append_map / replace_map）固化在 separams_map.json，
由早期版本官方包与社区汉化包对照学习得到，运行时不再依赖任何样本文件。
    - Caption 标签：保留英文并追加 “(中文)”，避免程序按英文原值匹配失效；
    - SectionName / Sub1..3 / AvailVals / DfltVal 等分区、占位值：整值替换。
压缩严格沿用原资源的 lc/lp/pb、字典大小与显式解压长度字段。
"""
import json
import lzma
import os
import struct

HERE = os.path.dirname(os.path.abspath(__file__))


def load_maps():
    with open(os.path.join(HERE, "separams_map.json"), encoding="utf-8") as f:
        data = json.load(f)
    return data["append_map"], data["replace_map"]


# 仅这些键名前缀允许走整值替换，避免误伤程序代码值
REPLACE_PREFIX = ("SectionName", "Sub1", "Sub2", "Sub3", "AvailVals", "DfltVal")


def translate_separams(or_text, append_map, replace_map):
    """保持原文件行结构与键顺序，仅改值；返回 (译后文本, 统计)。"""
    stat = {"append": 0, "replace": 0, "miss": 0}
    out_lines = []
    for line in or_text.splitlines():
        s = line.strip()
        if s.startswith("[") and s.endswith("]"):
            out_lines.append(line)
            continue
        if "=" in s:
            k, v = s.split("=", 1)
            nv = v
            if k.startswith("Caption") and v in append_map:
                nv = v + " (" + append_map[v] + ")"
                stat["append"] += 1
            elif k.startswith(REPLACE_PREFIX) and v in replace_map:
                nv = replace_map[v]
                stat["replace"] += 1
            elif k.startswith(("Caption",) + REPLACE_PREFIX) and v:
                stat["miss"] += 1
            out_lines.append(k + "=" + nv)
        else:
            out_lines.append(line)
    sep = "\r\n" if "\r\n" in or_text else "\n"
    return sep.join(out_lines) + (sep if or_text.endswith(("\r\n", "\n")) else ""), stat


def translate_hotkeys(or_text, replace_map):
    # HOTKEYS 各版本同构，仅 <none> 需要汉化
    return or_text.replace("<none>", replace_map.get("<none>", "<无>"))


def lzma_head_params(ref):
    """从参考 LZMA alone 资源头 13 字节解析 lc/lp/pb/dict_size。"""
    v = ref[0]
    pb = v // 45
    v %= 45
    lp = v // 9
    lc = v % 9
    dict_size = struct.unpack("<I", ref[1:5])[0]
    return lc, lp, pb, dict_size


def lzma_pack(payload, ref):
    """按参考资源相同的 props/dict 压缩，并写入显式解压大小（与原封装一致）。"""
    lc, lp, pb, dict_size = lzma_head_params(ref)
    filt = [{"id": lzma.FILTER_LZMA1, "lc": lc, "lp": lp, "pb": pb, "dict_size": dict_size}]
    comp = bytearray(lzma.compress(payload, format=lzma.FORMAT_ALONE, filters=filt))
    comp[5:13] = struct.pack("<Q", len(payload))  # 显式 uncompressed size
    # 往返自检
    assert lzma.decompress(bytes(comp), format=lzma.FORMAT_ALONE) == payload
    assert comp[0] == ref[0] and comp[1:5] == ref[1:5]
    return bytes(comp)


def build_exefile_resources(leaves):
    """输入 pe_rsrc.load_tree 的 leaves，返回 {资源 key: 新字节}，仅含 SEPARAMS/HOTKEYS。"""
    append_map, replace_map = load_maps()
    raw = {
        nk[1]: x
        for tk, nk, _lang, _cp, x in leaves
        if tk == ("n", "EXEFILE") and nk[0] == "n"
    }
    repl = {}

    sp_dec = lzma.decompress(raw["SEPARAMS"], format=lzma.FORMAT_ALONE).decode("gbk")
    sp_txt, stat = translate_separams(sp_dec, append_map, replace_map)
    repl[("EXEFILE", "SEPARAMS")] = (
        lzma_pack(sp_txt.encode("gbk"), raw["SEPARAMS"]),
        stat,
    )

    hk_dec = lzma.decompress(raw["HOTKEYS"], format=lzma.FORMAT_ALONE).decode("gbk")
    hk_txt = translate_hotkeys(hk_dec, replace_map)
    repl[("EXEFILE", "HOTKEYS")] = (
        lzma_pack(hk_txt.encode("gbk"), raw["HOTKEYS"]),
        {},
    )
    return repl
