# -*- coding: utf-8 -*-
"""纯 Python PE 资源树读取与 .rsrc 重建（最后节扩容，去除签名 overlay）。"""
import struct
import pefile

HIGH = 0x80000000


def load_tree(path):
    """leaves: [(type_key, name_key, lang_id, codepage, data)]；key=('n',str)|('i',int)。"""
    pe = pefile.PE(path)
    leaves = []
    for t in pe.DIRECTORY_ENTRY_RESOURCE.entries:
        tk = ("n", str(t.name)) if t.name else ("i", t.id)
        for n in t.directory.entries:
            nk = ("n", str(n.name)) if n.name else ("i", n.id)
            for l in n.directory.entries:
                ds = l.data.struct
                off = pe.get_offset_from_rva(ds.OffsetToData)
                leaves.append((tk, nk, l.id, ds.CodePage, pe.__data__[off:off + ds.Size]))
    info = {}
    for s in pe.sections:
        if s.Name.rstrip(b"\x00") == b".rsrc":
            info = {"section_rva": s.VirtualAddress, "raw_off": s.PointerToRawData,
                    "old_raw_size": s.SizeOfRawData, "old_virt_size": s.Misc_VirtualSize,
                    "rsrc_header_off": s.get_file_offset()}
    oh = pe.OPTIONAL_HEADER
    info.update({"file_align": oh.FileAlignment, "sect_align": oh.SectionAlignment,
                 "opt_header_off": oh.get_file_offset(),
                 "rsrc_dir": oh.DATA_DIRECTORY[pefile.DIRECTORY_ENTRY['IMAGE_DIRECTORY_ENTRY_RESOURCE']],
                 "sec_dir": oh.DATA_DIRECTORY[4]})
    return pe, info, leaves


def is_name(key):
    return key[0] == "n"


def ordered_keys(d):
    named = sorted((k for k in d if is_name(k)), key=lambda k: k[1].lower())
    ided = sorted((k for k in d if not is_name(k)), key=lambda k: k[1])
    return named + ided


def build_rsrc(section_rva, leaves):
    types = {}
    for tk, nk, lang, cp, data in leaves:
        types.setdefault(tk, {}).setdefault(nk, []).append((lang, cp, data))
    tks = ordered_keys(types)
    nks = {tk: ordered_keys(types[tk]) for tk in tks}
    langs_of = {(tk, nk): sorted(types[tk][nk], key=lambda x: x[0])
                for tk in tks for nk in nks[tk]}
    n_langs = sum(len(v) for v in langs_of.values())

    def block_size(n_entries):
        return 16 + n_entries * 8

    # --- 目录区：root 块 + 每个 type 一个块 + 每个(type,name)一个叶子(lang)块 ---
    cur = 0
    cur += block_size(len(tks))  # root
    tdir = {}
    for tk in tks:
        tdir[tk] = cur; cur += block_size(len(nks[tk]))
    langbo = {}  # 每个 (type,name) 的叶子目录，entry 直接指向 DataEntry
    for tk in tks:
        for nk in nks[tk]:
            langbo[(tk, nk)] = cur; cur += block_size(len(langs_of[(tk, nk)]))
    dir_end = cur
    pool_base = (dir_end + 3) & ~3

    # 名字字符串池
    pool = bytearray(); pool_off = {}
    def intern(key):
        if key in pool_off:
            return pool_off[key]
        base = pool_base + len(pool)
        pool_off[key] = base
        s = key[1].encode("utf-16-le")
        pool.extend(struct.pack("<H", len(key[1]))); pool.extend(s)
        while len(pool) % 4:
            pool.append(0)
        return base
    for tk in tks:
        if is_name(tk): intern(tk)
        for nk in nks[tk]:
            if is_name(nk): intern(nk)

    de_base = pool_base + len(pool)
    data_cursor = de_base + n_langs * 16

    # 数据区（8 字节对齐）
    blob = bytearray(); data_off = {}; order = []
    for tk in tks:
        for nk in nks[tk]:
            for lang, cp, data in langs_of[(tk, nk)]:
                if data_cursor % 8:
                    pad = 8 - data_cursor % 8
                    blob.extend(b"\x00" * pad); data_cursor += pad
                data_off[(tk, nk, lang)] = data_cursor
                blob.extend(data); data_cursor += len(data)
                order.append((tk, nk, lang, cp, data))

    # DataEntry
    de = bytearray(); de_off = {}
    for k, (tk, nk, lang, cp, data) in enumerate(order):
        de_off[(tk, nk, lang)] = de_base + k * 16
        de.extend(struct.pack("<IIII", section_rva + data_off[(tk, nk, lang)], len(data), cp, 0))

    def field(key):
        return HIGH | pool_off[key] if is_name(key) else key[1] & 0xFFFFFFFF

    def directory(rows):
        named = sorted((r for r in rows if r[3]), key=lambda r: r[0])
        ided = sorted((r for r in rows if not r[3]), key=lambda r: r[0])
        ordered = named + ided
        out = bytearray(struct.pack("<IIHHHH", 0, 0, 0, 0, len(named), len(ided)))
        for nameval, target, is_dir, _ in ordered:
            out.extend(struct.pack("<II", nameval, HIGH | target if is_dir else target))
        return out

    img = bytearray()
    # root -> type 块
    img.extend(directory([(field(tk), tdir[tk], True, is_name(tk)) for tk in tks]))
    # type 块 -> 每个 name 的叶子(lang)目录
    for tk in tks:
        img.extend(directory([(field(nk), langbo[(tk, nk)], True, is_name(nk)) for nk in nks[tk]]))
    # 叶子(lang)目录 -> DataEntry（无高位）
    for tk in tks:
        for nk in nks[tk]:
            img.extend(directory([(lang, de_off[(tk, nk, lang)], False, False)
                                  for lang, _, _ in langs_of[(tk, nk)]]))

    assert len(img) == dir_end
    out = bytearray(img)
    if len(out) < pool_base:
        out.extend(b"\x00" * (pool_base - len(out)))
    out.extend(pool); out.extend(de); out.extend(blob)
    return bytes(out)


def rebuild(in_path, out_path, replacements, code_patch=None, code_stat=None):
    pe, info, leaves = load_tree(in_path)
    new_leaves = []; hit = 0
    for tk, nk, lang, cp, data in leaves:
        key = (tk, nk, lang)
        if key in replacements:
            data = replacements[key]; hit += 1
        new_leaves.append((tk, nk, lang, cp, data))
    rsrc = build_rsrc(info["section_rva"], new_leaves)

    with open(in_path, "rb") as f:
        raw = bytearray(f.read())

    # CODE 节等长原地补丁（code_patch 由调用方提供，须保持长度不变）
    code_info = None
    if code_patch is not None:
        for s in pe.sections:
            if s.Name.rstrip(b"\x00") == b"CODE":
                co, cs = s.PointerToRawData, s.SizeOfRawData
                old = bytes(raw[co:co + cs])
                newc = code_patch(old)
                assert len(newc) == cs, "CODE 补丁必须等长"
                raw[co:co + cs] = newc
                code_info = {"off": co, "size": cs}
                break
    fa, sa = info["file_align"], info["sect_align"]
    raw_off = info["raw_off"]
    new_raw_size = (len(rsrc) + fa - 1) // fa * fa
    new_virt_size = (len(rsrc) + sa - 1) // sa * sa
    new_image_size = info["section_rva"] + new_virt_size

    out = bytearray(raw[:raw_off])
    out.extend(rsrc)
    out.extend(b"\x00" * (new_raw_size - len(rsrc)))  # 对齐到 RawSize；丢弃其后 overlay

    def u32(foff, val):
        out[foff:foff + 4] = struct.pack("<I", val)

    oh_off = info["opt_header_off"]
    u32(oh_off + 56, new_image_size)                       # SizeOfImage (PE32)
    # DataDirectory 起始于可选头偏移 96；每项 8 字节
    u32(oh_off + 96 + 2 * 8, info["section_rva"])          # [2] RESOURCE VA（不变，写值）
    u32(oh_off + 96 + 2 * 8 + 4, new_virt_size)            # [2] RESOURCE Size
    u32(oh_off + 96 + 4 * 8, 0)                            # [4] SECURITY VA
    u32(oh_off + 96 + 4 * 8 + 4, 0)                        # [4] SECURITY Size
    # .rsrc 节头：Misc.VirtualSize@+8, SizeOfRawData@+16
    rh = info["rsrc_header_off"]
    u32(rh + 8, len(rsrc))
    u32(rh + 16, new_raw_size)

    with open(out_path, "wb") as f:
        f.write(bytes(out))
    return {"hit": hit, "rsrc_len": len(rsrc), "raw_size": new_raw_size,
            "virt_size": new_virt_size, "image_size": new_image_size,
            "out_size": len(out), "code": code_info}
