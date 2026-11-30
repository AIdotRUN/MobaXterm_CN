# -*- coding: utf-8 -*-
"""字符串改写器：DFM(GBK/UTF16/UTF8)、RT_STRING(UTF16)、CODE(GBK等长)，含占位符保护。"""
import re, json, os

(VA_NULL, VA_LIST, VA_INT8, VA_INT16, VA_INT32, VA_EXT, VA_STR, VA_IDENT,
 VA_FALSE, VA_TRUE, VA_BIN, VA_SET, VA_LSTR, VA_NIL, VA_COLL, VA_SINGLE,
 VA_CURR, VA_DATE, VA_WSTR, VA_INT64, VA_UTF8) = range(21)
PLACEHOLDER = re.compile(r"%(?:\.\d+)?[sdulx%]|%[0-9.]*[sd]")


def placeholders(s):
    return tuple(sorted(PLACEHOLDER.findall(s)))


def safe_zh(en, zh):
    """占位符个数/种类一致才允许替换。"""
    if zh is None:
        return None
    return zh if placeholders(en) == placeholders(zh) else None


# ---------------- DFM ----------------
class DfmRewriter:
    def __init__(self, data, table):
        self.d = data; self.i = 0; self.stack = []; self.cur = ""
        self.table = table; self.spans = []; self.hit = 0; self.skip_ph = 0

    def peek(self): return self.d[self.i]
    def read(self, n=1):
        v = self.d[self.i:self.i+n]; self.i += n; return v
    def sstr(self):
        n = self.d[self.i]; self.i += 1
        return self.read(n)

    def mark_str(self, kind, nbytes):
        """记录字符串 token 区间。返回原始 unicode 与字节。"""
        token_start = self.i - 1  # type 字节已被消费前的位置由调用方处理
        return token_start

    def value(self):
        t = self.d[self.i]; tstart = self.i; self.i += 1
        if t == VA_STR:
            lp = self.i; n = self.d[self.i]; self.i += 1
            ds = self.i; raw = self.read(n)
            self._span(tstart, lp, ds, self.i, "S", raw, 1)
        elif t == VA_LSTR:
            lp = self.i; n = int.from_bytes(self.read(4), "little")
            ds = self.i; raw = self.read(n)
            self._span(tstart, lp, ds, self.i, "L", raw, 4)
        elif t == VA_UTF8:
            lp = self.i; n = int.from_bytes(self.read(4), "little")
            ds = self.i; raw = self.read(n)
            self._span(tstart, lp, ds, self.i, "U", raw, 4)
        elif t == VA_WSTR:
            lp = self.i; n = int.from_bytes(self.read(4), "little")
            ds = self.i; raw = self.read(n*2)
            self._span(tstart, lp, ds, self.i, "W", raw, 4)
        elif t == VA_IDENT: self.sstr()
        elif t == VA_INT8: self.i += 1
        elif t == VA_INT16: self.i += 2
        elif t == VA_INT32: self.i += 4
        elif t == VA_INT64: self.i += 8
        elif t == VA_EXT: self.i += 10
        elif t == VA_SINGLE: self.i += 4
        elif t in (VA_CURR, VA_DATE): self.i += 8
        elif t in (VA_FALSE, VA_TRUE, VA_NIL): pass
        elif t == VA_BIN:
            n = int.from_bytes(self.read(4), "little"); self.i += n
        elif t == VA_LIST:
            while self.peek() != VA_NULL: self.value()
            self.i += 1
        elif t == VA_SET:
            while self.peek() != VA_NULL: self.sstr()
            self.i += 1
        elif t == VA_COLL:
            self.collection()
        else:
            raise ValueError(f"DFM type {t} @ {tstart}")

    def _span(self, tstart, lp, ds, de, kind, raw, lenw):
        orig = raw.decode("latin1") if kind in ("S", "L") else (
            raw.decode("utf-8", "replace") if kind == "U" else raw.decode("utf-16-le", "replace"))
        self.spans.append((tstart, lp, ds, de, kind, orig))

    def collection(self):
        while self.peek() != VA_NULL:
            self.i += 1
            while self.peek() != VA_NULL:
                self.cur = self.sstr().decode("latin1"); self.value()
            self.i += 1
        self.i += 1

    def object(self):
        while self.peek() in (0, 1, 2):
            b = self.d[self.i]; self.i += 1
            if b == 1: self.i += 4
            if self.peek() >= 3: break
        self.sstr(); self.sstr()
        while self.peek() != VA_NULL:
            self.cur = self.sstr().decode("latin1"); self.value()
        self.i += 1
        while self.peek() != VA_NULL:
            self.object()
        self.i += 1

    def run(self):
        assert self.read(4) == b"TPF0"
        self.object()
        # 从后往前替换
        out = bytearray(self.d)
        for tstart, lp, ds, de, kind, orig in reversed(self.spans):
            zh = self.table.get(orig)
            if zh is None:
                continue
            if safe_zh(orig, zh) is None:
                self.skip_ph += 1; continue
            if kind in ("S", "L"):
                enc = zh.encode("gbk")
                if kind == "S" and len(enc) <= 255:
                    new = b"\x06" + bytes([len(enc)]) + enc
                elif kind == "S":
                    new = b"\x0c" + len(enc).to_bytes(4, "little") + enc
                else:
                    new = b"\x0c" + len(enc).to_bytes(4, "little") + enc
            elif kind == "W":
                enc = zh.encode("utf-16-le")
                new = b"\x12" + len(zh).to_bytes(4, "little") + enc
            else:
                enc = zh.encode("utf-8")
                new = b"\x14" + len(enc).to_bytes(4, "little") + enc
            out[tstart:de] = new
            self.hit += 1
        return bytes(out)


# ---------------- RT_STRING ----------------
def rewrite_string_block(data, table, stat):
    out = bytearray(); i = 0
    while i < len(data):
        cnt = data[i] | (data[i+1] << 8); i += 2
        raw = data[i:i+cnt*2]; i += cnt*2
        en = raw.decode("utf-16-le", "replace")
        zh = table.get(en)
        if zh is not None and safe_zh(en, zh) is not None:
            zb = zh.encode("utf-16-le")
            out.extend(len(zh).to_bytes(2, "little")); out.extend(zb); stat["hit"] += 1
        else:
            out.extend(cnt.to_bytes(2, "little")); out.extend(raw)
    return bytes(out)


# ---------------- CODE 等长 GBK ----------------
STR_RE = re.compile(rb"[\x09\x0a\x0d\x20-\x7e]{3,}")

def rewrite_code(code, table, stat):
    out = bytearray(code); n = len(code)
    for m in list(STR_RE.finditer(code)):
        s, e = m.start(), m.end()
        en = code[s:e].decode("latin1")
        zh = table.get(en)
        if zh is None:
            continue
        if safe_zh(en, zh) is None:
            stat["skip_ph"] += 1; continue
        g = zh.encode("gbk")
        if len(g) > (e - s):
            stat["too_long"] += 1; continue
        out[s:e] = g + b"\x00" * ((e - s) - len(g))
        stat["hit"] += 1
    return bytes(out)


def load_table(*paths):
    t = {}
    for p in paths:
        if os.path.exists(p):
            with open(p, encoding="utf-8") as f:
                for k, v in json.load(f).items():
                    t.setdefault(k, v)
    return t
