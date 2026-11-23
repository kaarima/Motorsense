"""Minimal KiCad S-expression reader/writer and symbol-library access.

Only what gen_schematic.py needs: parse .kicad_sym files, flatten derived
symbols (`extends`), list pins with their connection points, and serialise
S-expressions back to text.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

SYMBOL_DIR = Path("/usr/share/kicad/symbols")
_TOKEN = re.compile(r'\s*(?:(\()|(\))|("(?:[^"\\]|\\.)*")|([^\s()"]+))')


class Sym(str):
    """A bare (unquoted) atom."""


def parse(text: str):
    stack: list[list] = [[]]
    position = 0
    while True:
        match = _TOKEN.match(text, position)
        if match is None or match.end() == position:
            break
        position = match.end()
        opening, closing, string, atom = match.groups()
        if opening:
            stack.append([])
        elif closing:
            node = stack.pop()
            stack[-1].append(node)
        elif string is not None:
            stack[-1].append(string[1:-1].replace('\\"', '"').replace("\\\\", "\\"))
        else:
            stack[-1].append(Sym(atom))
    return stack[0][0]


def dump(node, indent: int = 0) -> str:
    if isinstance(node, list):
        if not node:
            return "()"
        simple = all(not isinstance(item, list) for item in node)
        if simple:
            return "(" + " ".join(dump(item) for item in node) + ")"
        head = [dump(item) for item in node if not isinstance(item, list)]
        children = [dump(item, indent + 1) for item in node if isinstance(item, list)]
        pad = "\t" * (indent + 1)
        return "(" + " ".join(head) + "".join("\n" + pad + child for child in children) + ")"
    if isinstance(node, Sym):
        return str(node)
    if isinstance(node, bool):
        return "yes" if node else "no"
    if isinstance(node, float):
        return f"{node:.4f}".rstrip("0").rstrip(".") if node != int(node) else str(int(node))
    if isinstance(node, int):
        return str(node)
    text = str(node).replace("\\", "\\\\").replace('"', '\\"')
    return f'"{text}"'


def find(node, key):
    return [item for item in node if isinstance(item, list) and item and item[0] == key]


def first(node, key):
    found = find(node, key)
    return found[0] if found else None


@dataclass
class Pin:
    number: str
    name: str
    kind: str  # electrical type
    x: float  # connection point, library coordinates (y up)
    y: float
    angle: float  # direction from the connection point into the body
    hidden: bool


_LIBRARIES: dict[str, list] = {}


def library(name: str) -> list:
    if name not in _LIBRARIES:
        _LIBRARIES[name] = parse((SYMBOL_DIR / f"{name}.kicad_sym").read_text(encoding="utf-8"))
    return _LIBRARIES[name]


def raw_symbol(lib: str, name: str) -> list:
    for item in find(library(lib), "symbol"):
        if item[1] == name:
            return item
    raise KeyError(f"{lib}:{name}")


def flattened(lib: str, name: str) -> list:
    """Symbol definition with `extends` resolved, named 'lib:name' for lib_symbols."""
    child = raw_symbol(lib, name)
    parent_ref = first(child, "extends")
    if parent_ref is None:
        body = [item for item in child[2:]]
    else:
        parent = flattened(lib, parent_ref[1])
        child_props = {prop[1]: prop for prop in find(child, "property")}
        body = []
        for item in parent[2:]:
            if isinstance(item, list) and item and item[0] == "property" and item[1] in child_props:
                body.append(child_props.pop(item[1]))
            elif isinstance(item, list) and item and item[0] == "symbol":
                renamed = list(item)
                renamed[1] = item[1].replace(parent_ref[1], name, 1).split(":")[-1]
                body.append(renamed)
            else:
                body.append(item)
        body.extend(child_props.values())
    # Sub-symbols are named without the library prefix.
    fixed = []
    for item in body:
        if isinstance(item, list) and item and item[0] == "symbol":
            item = list(item)
            item[1] = item[1].split(":")[-1]
            base = item[1].rsplit("_", 2)[0]
            item[1] = item[1].replace(base, name, 1) if base != name else item[1]
        fixed.append(item)
    return [Sym("symbol"), f"{lib}:{name}", *fixed]


def pins(definition: list) -> list[Pin]:
    result = []
    for unit in find(definition, "symbol"):
        for pin in find(unit, "pin"):
            at = first(pin, "at")
            name = first(pin, "name")[1]
            number = first(pin, "number")[1]
            hidden = any(isinstance(x, Sym) and x == "hide" for x in pin) or bool(
                (h := first(pin, "hide")) and h[1] == "yes"
            )
            result.append(
                Pin(number, name, str(pin[1]), float(at[1]), float(at[2]), float(at[3]), hidden)
            )
    return result
