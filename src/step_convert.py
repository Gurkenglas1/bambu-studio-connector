"""Wandelt eine STEP-Datei in STL (Millimeter) um. Aufruf: step_convert.py eingabe.step ausgabe.stl"""
import json
import struct
import sys
import tempfile
from pathlib import Path

import cascadio

COMPONENT = {5121: ("B", 1), 5123: ("H", 2), 5125: ("I", 4), 5126: ("f", 4)}
COUNT = {"SCALAR": 1, "VEC3": 3}


def multiply(a, b):  # 4x4, spaltenweise wie in glTF
    return [sum(a[k * 4 + r] * b[c * 4 + k] for k in range(4)) for c in range(4) for r in range(4)]


def local_matrix(node):
    if "matrix" in node:
        return node["matrix"]
    x, y, z, w = node.get("rotation", (0, 0, 0, 1))
    s, t = node.get("scale", (1, 1, 1)), node.get("translation", (0, 0, 0))
    return [(1 - 2 * (y * y + z * z)) * s[0], 2 * (x * y + z * w) * s[0], 2 * (x * z - y * w) * s[0], 0,
            2 * (x * y - z * w) * s[1], (1 - 2 * (x * x + z * z)) * s[1], 2 * (y * z + x * w) * s[1], 0,
            2 * (x * z + y * w) * s[2], 2 * (y * z - x * w) * s[2], (1 - 2 * (x * x + y * y)) * s[2], 0, *t, 1]


def main(src: str, dst: str) -> None:
    with tempfile.TemporaryDirectory() as tmp:
        # Eigener Name: Die Bibliothek kommt nicht mit allen Zeichen im Pfad zurecht.
        step, glb = Path(tmp) / "in.step", Path(tmp) / "out.glb"
        step.write_bytes(Path(src).read_bytes())
        if cascadio.step_to_glb(str(step), str(glb), 0.01, 0.2) != 0 or not glb.is_file():
            raise SystemExit(2)
        data = glb.read_bytes()
    size = struct.unpack_from("<I", data, 12)[0]
    doc, blob = json.loads(data[20:20 + size]), data[28 + size:]

    def read(index):
        acc = doc["accessors"][index]
        view = doc["bufferViews"][acc["bufferView"]]
        code, width = COMPONENT[acc["componentType"]]
        n = COUNT[acc["type"]]
        start, step_ = view.get("byteOffset", 0) + acc.get("byteOffset", 0), view.get("byteStride") or n * width
        return [struct.unpack_from(f"<{n}{code}", blob, start + i * step_) for i in range(acc["count"])]

    body, total = bytearray(), 0

    def visit(index, parent):
        nonlocal total
        node = doc["nodes"][index]
        m = multiply(parent, local_matrix(node))
        for prim in doc["meshes"][node["mesh"]]["primitives"] if "mesh" in node else []:
            if prim.get("mode", 4) != 4:
                continue
            # Die Bibliothek schreibt Meter, lässt aber die STEP-Achsen (Z oben) unverändert.
            pts = []
            for x, y, z in read(prim["attributes"]["POSITION"]):
                gx, gy, gz = (m[r] * x + m[4 + r] * y + m[8 + r] * z + m[12 + r] for r in range(3))
                pts.append((gx * 1000, gy * 1000, gz * 1000))
            ids = [i[0] for i in read(prim["indices"])] if "indices" in prim else range(len(pts))
            for a, b, c in zip(ids[0::3], ids[1::3], ids[2::3]):
                body.extend(struct.pack("<12f2x", 0, 0, 0, *pts[a], *pts[b], *pts[c]))
                total += 1
        for child in node.get("children", []):
            visit(child, m)

    identity = [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1]
    for root in doc["scenes"][doc.get("scene", 0)]["nodes"]:
        visit(root, identity)
    if not total:
        raise SystemExit(3)
    Path(dst).write_bytes(bytes(80) + struct.pack("<I", total) + bytes(body))


main(sys.argv[1], sys.argv[2])
