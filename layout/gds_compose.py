"""Place existing GDSII cells, translated and rotated, under one new top cell.

``klt draw`` writes no instances and ``klt gen-compose`` has no 90-degree
orientation (2AMLogic/klayout-tools#11831), so the abutment fixtures are
assembled here. Each source cell's structure records are copied byte for byte
and the top cell only refers to them: a fixture holds exactly the generated
cells. No mirroring is offered (spec CELL.9 and §5 forbid it).
"""

from __future__ import annotations

import struct
from collections.abc import Sequence
from pathlib import Path

HEADER, BGNLIB, LIBNAME, UNITS, ENDLIB = 0x0002, 0x0102, 0x0206, 0x0305, 0x0400
BGNSTR, STRNAME, ENDSTR = 0x0502, 0x0606, 0x0700
SREF, XY, ENDEL, SNAME, STRANS, ANGLE = 0x0A00, 0x1003, 0x1100, 0x1206, 0x1A01, 0x1C05
BOUNDARY, PATH, AREF, TEXT, BOX, LAYER, DATATYPE = 0x0800, 0x0900, 0x0B00, 0x0C00, 0x2D00, 0x0D02, 0x0E02


def _record(tag: int, payload: bytes = b"") -> bytes:
    return struct.pack(">HH", len(payload) + 4, tag) + payload


def _records(data: bytes):
    """Yield ``(tag, raw record)`` up to and including ``ENDLIB``."""
    at = 0
    while at + 4 <= len(data):
        length, tag = struct.unpack_from(">HH", data, at)
        if length < 4 or at + length > len(data):
            break
        yield tag, data[at : at + length]
        if tag == ENDLIB:
            return
        at += length
    raise ValueError("not a complete GDSII stream")


def _string(text: str) -> bytes:
    raw = text.encode("ascii")
    return raw + b"\0" * (len(raw) % 2)


def real8(value: float) -> bytes:
    """A non-negative GDSII 8-byte real: excess-64 base-16 exponent, 56-bit mantissa."""
    if value == 0:
        return bytes(8)
    exponent = 64
    while value >= 1:
        value /= 16
        exponent += 1
    while value < 1 / 16:
        value *= 16
        exponent -= 1
    return bytes([exponent]) + int(value * (1 << 56)).to_bytes(7, "big")


def split(path: Path) -> tuple[dict[int, bytes], dict[str, bytes]]:
    """The library records of a stream, and its structures by name."""
    library: dict[int, bytes] = {}
    structures: dict[str, bytes] = {}
    current: list[bytes] = []
    name = ""
    for tag, raw in _records(path.read_bytes()):
        if tag == BGNSTR:
            current = [raw]
        elif current:
            current.append(raw)
            if tag == STRNAME:
                name = raw[4:].rstrip(b"\0").decode("ascii")
            elif tag == ENDSTR:
                structures[name] = b"".join(current)
                current = []
        elif tag != ENDLIB:
            library[tag] = raw
    return library, structures


def compose(top: str, placements: Sequence[tuple[Path, int, int, int]], target: Path) -> None:
    """Write ``target``: cell ``top`` holding one instance per placement.

    A placement is ``(cell stream, angle in degrees counterclockwise, x in nm,
    y in nm)``; the stream holds one cell. The database unit must be 1 nm.
    """
    library: dict[int, bytes] = {}
    structures: dict[str, bytes] = {}
    refs = []
    for path, angle, x_nm, y_nm in placements:
        records, cells = split(path)
        if len(cells) != 1:
            raise ValueError(f"{path}: expected one cell, found {sorted(cells)}")
        if library and records[UNITS] != library[UNITS]:
            raise ValueError(f"{path}: database units differ")
        library = library or records
        ((name, body),) = cells.items()
        if structures.setdefault(name, body) != body:
            raise ValueError(f"two different cells are both named {name}")
        if angle not in (0, 90, 180, 270):
            raise ValueError(f"unsupported angle {angle}")
        ref = _record(SREF) + _record(SNAME, _string(name))
        if angle:
            ref += _record(STRANS, b"\0\0") + _record(ANGLE, real8(angle))
        refs.append(ref + _record(XY, struct.pack(">ii", x_nm, y_nm)) + _record(ENDEL))
    stamp = struct.pack(">12h", *([1970, 1, 1, 0, 0, 0] * 2))
    target.write_bytes(
        b"".join(
            [
                library[HEADER],
                library[BGNLIB],
                library[LIBNAME],
                library[UNITS],
                *structures.values(),
                _record(BGNSTR, stamp),
                _record(STRNAME, _string(top)),
                *refs,
                _record(ENDSTR),
                _record(ENDLIB),
            ]
        )
    )


def _turn(point: tuple[int, int], angle: int) -> tuple[int, int]:
    x, y = point
    return {0: (x, y), 90: (-y, x), 180: (-x, -y), 270: (y, -x)}[angle]


def outlines(path: Path) -> list[tuple[tuple[int, int], list[tuple[int, int]]]]:
    """Every polygon of a stream, unmerged, as ``((layer, datatype), vertices)``.

    ``klt`` at the pinned commit reports bounding boxes, not vertices, so a
    45-degree edge is read here. Coordinates are database units in the top
    cell's frame. It reads what ``klt draw`` and :func:`compose` write --
    polygons, texts and one level of unmirrored instances -- and refuses the rest.
    """
    _, structures = split(path)
    shapes: dict[str, list] = {}
    refs: dict[str, list] = {}
    for name, body in structures.items():
        shapes[name], refs[name] = [], []
        element: dict = {}
        kind = None
        for tag, raw in _records(body + _record(ENDLIB)):
            data = raw[4:]
            if tag in (PATH, AREF, BOX):
                raise ValueError(f"{path}: unsupported element {tag:#06x}")
            if tag in (BOUNDARY, SREF, TEXT):
                kind, element = tag, {"angle": 0}
            elif tag in (LAYER, DATATYPE):
                element[tag] = struct.unpack(">h", data)[0]
            elif tag == XY:
                values = struct.unpack(f">{len(data) // 4}i", data)
                element["xy"] = list(zip(values[::2], values[1::2]))
            elif tag == SNAME:
                element["name"] = data.rstrip(b"\0").decode("ascii")
            elif tag == STRANS and data != b"\0\0":
                raise ValueError(f"{path}: a mirrored or absolute instance")
            elif tag == ANGLE:
                matches = [a for a in (0, 90, 180, 270) if real8(a) == data]
                if not matches:
                    raise ValueError(f"{path}: an instance is not at a right angle")
                element["angle"] = matches[0]
            elif tag == ENDEL:
                if kind == BOUNDARY:
                    layer = (element[LAYER], element[DATATYPE])
                    shapes[name].append((layer, element["xy"][:-1]))
                elif kind == SREF:
                    refs[name].append((element["name"], element["angle"], element["xy"][0]))
                kind = None
    used = {child for children in refs.values() for child, _, _ in children}
    tops = [name for name in structures if name not in used]
    if len(tops) != 1:
        raise ValueError(f"{path}: expected one top cell, found {tops}")
    found = list(shapes[tops[0]])
    for child, angle, (dx, dy) in refs[tops[0]]:
        if refs[child]:
            raise ValueError(f"{path}: more than one level of hierarchy")
        for layer, points in shapes[child]:
            moved = [_turn(point, angle) for point in points]
            found.append((layer, [(x + dx, y + dy) for x, y in moved]))
    return found
