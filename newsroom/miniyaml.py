"""A tiny YAML-subset loader so the newsroom runs on the standard library alone.

If PyYAML is installed, `load()` uses it. Otherwise this parser handles the subset
the config files use: block mappings and lists, `- key: value` list items, flow
lists/maps (`[a, b]`, `{a: 1}`, nested, may span lines), quoted and plain scalars,
ints, floats, booleans, null, and `#` comments. Block scalars (`|`, `>`), anchors
and tags are not supported and raise YamlError.
"""
from __future__ import annotations

import json
import re


class YamlError(ValueError):
    pass


def load(text: str):
    """Parse YAML text with PyYAML when available, else with the subset parser."""
    try:
        import yaml  # type: ignore
    except ImportError:
        return parse(text)
    return yaml.safe_load(text)


# ---------- line handling ----------

def _strip_comment(line: str) -> str:
    out, quote = [], ""
    for i, ch in enumerate(line):
        if quote:
            if ch == quote:
                quote = ""
        elif ch in "\"'" and (i == 0 or line[i - 1] in " \t[{,:-"):
            quote = ch
        elif ch == "#" and (i == 0 or line[i - 1] in " \t"):
            break
        out.append(ch)
    return "".join(out).rstrip()


def _balance(text: str) -> int:
    depth, quote = 0, ""
    for ch in text:
        if quote:
            if ch == quote:
                quote = ""
        elif ch in "\"'":
            quote = ch
        elif ch in "[{":
            depth += 1
        elif ch in "]}":
            depth -= 1
    return depth


def _lines(text: str) -> list:
    rows = []
    raw = text.replace("\t", "    ").splitlines()
    i = 0
    while i < len(raw):
        line = _strip_comment(raw[i])
        i += 1
        if not line.strip() or line.strip() in ("---", "..."):
            continue
        indent = len(line) - len(line.lstrip(" "))
        content = line.strip()
        # flow collections may continue on following lines
        while _balance(content) > 0 and i < len(raw):
            content += " " + _strip_comment(raw[i]).strip()
            i += 1
        rows.append([indent, content])
    return rows


# ---------- scalars and flow ----------

_INT = re.compile(r"^[-+]?\d+$")
_FLOAT = re.compile(r"^[-+]?(\d+\.\d*|\.\d+|\d+)([eE][-+]?\d+)?$")


def _scalar(s: str):
    s = s.strip()
    if s in ("", "~", "null", "Null", "NULL"):
        return None
    if s in ("true", "True", "TRUE"):
        return True
    if s in ("false", "False", "FALSE"):
        return False
    if s[0] == '"' and s.endswith('"') and len(s) >= 2:
        return json.loads(s)
    if s[0] == "'" and s.endswith("'") and len(s) >= 2:
        return s[1:-1].replace("''", "'")
    if s[0] in "|>&*!":
        raise YamlError(f"unsupported YAML feature: {s[:20]}")
    if _INT.match(s):
        return int(s)
    if _FLOAT.match(s):
        return float(s)
    return s


class _Flow:
    def __init__(self, text: str):
        self.t, self.i = text, 0

    def ws(self):
        while self.i < len(self.t) and self.t[self.i] in " \t":
            self.i += 1

    def value(self):
        self.ws()
        ch = self.t[self.i] if self.i < len(self.t) else ""
        if ch == "[":
            return self.seq()
        if ch == "{":
            return self.mapping()
        return _scalar(self.token(",]}"))

    def token(self, stops: str) -> str:
        self.ws()
        start, quote = self.i, ""
        while self.i < len(self.t):
            ch = self.t[self.i]
            if quote:
                if ch == quote:
                    quote = ""
            elif ch in "\"'" and self.i == start:
                quote = ch
            elif ch in stops:
                break
            self.i += 1
        return self.t[start:self.i].strip()

    def expect(self, ch: str):
        self.ws()
        if self.i >= len(self.t) or self.t[self.i] != ch:
            raise YamlError(f"expected {ch!r} in flow value: {self.t[:60]}")
        self.i += 1

    def seq(self):
        self.expect("[")
        out = []
        self.ws()
        if self.t[self.i:self.i + 1] == "]":
            self.i += 1
            return out
        while True:
            out.append(self.value())
            self.ws()
            if self.t[self.i:self.i + 1] == ",":
                self.i += 1
                self.ws()
                if self.t[self.i:self.i + 1] == "]":
                    self.i += 1
                    return out
                continue
            self.expect("]")
            return out

    def mapping(self):
        self.expect("{")
        out = {}
        self.ws()
        if self.t[self.i:self.i + 1] == "}":
            self.i += 1
            return out
        while True:
            key = _scalar(self.token(":,}"))
            self.expect(":")
            out[key] = self.value()
            self.ws()
            if self.t[self.i:self.i + 1] == ",":
                self.i += 1
                continue
            self.expect("}")
            return out


def _value(s: str):
    s = s.strip()
    if s[:1] in "[{":
        flow = _Flow(s)
        v = flow.value()
        if flow.t[flow.i:].strip():
            raise YamlError(f"trailing text after flow value: {s[:60]}")
        return v
    return _scalar(s)


def _split_key(content: str):
    """Return (key, rest) if the line is `key: ...`, else None."""
    if content[:1] in "\"'":
        q = content[0]
        end = content.find(q, 1)
        while q == "'" and end != -1 and content[end + 1:end + 2] == "'":
            end = content.find(q, end + 2)
        if end == -1 or content[end + 1:end + 2] != ":":
            return None
        return _scalar(content[:end + 1]), content[end + 2:].strip()
    if content[:1] in "[{":
        return None
    m = re.search(r":(\s|$)", content)
    if not m:
        return None
    return _scalar(content[:m.start()]), content[m.end():].strip()


# ---------- blocks ----------

def _is_item(content: str) -> bool:
    return content == "-" or content.startswith("- ")


def _block(rows: list, i: int, indent: int):
    if _is_item(rows[i][1]):
        return _seq(rows, i, indent)
    return _map(rows, i, indent)


def _seq(rows: list, i: int, indent: int):
    out = []
    while i < len(rows) and rows[i][0] == indent and _is_item(rows[i][1]):
        rest = rows[i][1][1:].strip()
        if not rest:
            if i + 1 < len(rows) and rows[i + 1][0] > indent:
                value, i = _block(rows, i + 1, rows[i + 1][0])
            else:
                value, i = None, i + 1
        elif _split_key(rest) is not None:
            # "- key: value" opens a mapping indented at the item's text
            offset = len(rows[i][1]) - len(rest)
            rows[i] = [indent + offset, rest]
            value, i = _map(rows, i, indent + offset)
        else:
            value, i = _value(rest), i + 1
        out.append(value)
    return out, i


def _map(rows: list, i: int, indent: int):
    out = {}
    while i < len(rows) and rows[i][0] == indent and not _is_item(rows[i][1]):
        split = _split_key(rows[i][1])
        if split is None:
            raise YamlError(f"expected 'key: value', got: {rows[i][1][:60]}")
        key, rest = split
        i += 1
        if rest:
            out[key] = _value(rest)
        elif i < len(rows) and rows[i][0] > indent:
            out[key], i = _block(rows, i, rows[i][0])
        elif i < len(rows) and rows[i][0] == indent and _is_item(rows[i][1]):
            out[key], i = _seq(rows, i, indent)
        else:
            out[key] = None
    return out, i


def parse(text: str):
    """Parse the supported YAML subset (always uses this module, never PyYAML)."""
    rows = _lines(text)
    if not rows:
        return None
    value, i = _block(rows, 0, rows[0][0])
    if i != len(rows):
        raise YamlError(f"could not parse line: {rows[i][1][:60]}")
    return value
