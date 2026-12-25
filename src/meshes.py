"""STL- und OBJ-Dateien drehen, skalieren und verschieben (die Plattenliste von Bambu Studio kann das nicht)."""
from __future__ import annotations

import math
import re
import struct
from collections import Counter
from pathlib import Path

import numpy as np

Point = tuple[float, float, float]
_VERTEX = re.compile(rb"vertex\s+(\S+)\s+(\S+)\s+(\S+)")


class Mesh:
    def __init__(self, path: Path) -> None:
        self.path = path
        self.points: list[Point] = []
        self.lines: list[tuple[int | None, str]] = []  # nur OBJ: (Punktnummer, Rest der Zeile)
        self.is_obj = path.suffix.lower() == ".obj"
        data = path.read_bytes()
        if self.is_obj:
            for line in data.decode("utf-8", "replace").splitlines():
                p = line.split()
                if p and p[0] == "v" and len(p) >= 4:
                    self.lines.append((len(self.points), " ".join(p[4:])))
                    self.points.append((float(p[1]), float(p[2]), float(p[3])))
                else:
                    self.lines.append((None, line))
        else:
            count = struct.unpack_from("<I", data, 80)[0] if len(data) >= 84 else -1
            if count >= 0 and len(data) >= 84 + 50 * count and (count or not data.lstrip().startswith(b"solid")) \
                    and not (data.lstrip().startswith(b"solid") and len(data) != 84 + 50 * count):
                for t in struct.iter_unpack("<12x9f2x", data[84:84 + 50 * count]):
                    self.points += [t[0:3], t[3:6], t[6:9]]
            else:
                self.points = [tuple(map(float, m.groups())) for m in _VERTEX.finditer(data)]
        if len(self.points) < 3 or not all(math.isfinite(c) for p in self.points for c in p):
            raise ValueError(f"{path.name} enthält kein lesbares Modell.")

    def transform(self, scale: Point, rotate: Point) -> None:
        """Skaliert und dreht um X, dann Y, dann Z (Grad)."""
        (sx, cx), (sy, cy), (sz, cz) = ((math.sin(math.radians(a)), math.cos(math.radians(a))) for a in rotate)
        out = []
        for x, y, z in self.points:
            x, y, z = x * scale[0], y * scale[1], z * scale[2]
            y, z = y * cx - z * sx, y * sx + z * cx
            x, z = x * cy + z * sy, -x * sy + z * cy
            x, y = x * cz - y * sz, x * sz + y * cz
            out.append((x, y, z))
        self.points = out

    def move(self, dx: float, dy: float, dz: float) -> None:
        self.points = [(x + dx, y + dy, z + dz) for x, y, z in self.points]

    def bounds(self) -> tuple[Point, Point]:
        axes = list(zip(*self.points))
        return tuple(map(min, axes)), tuple(map(max, axes))

    def triangles(self) -> list[tuple[Point, Point, Point]]:
        if not self.is_obj:
            return [tuple(self.points[i:i + 3]) for i in range(0, len(self.points) - 2, 3)]
        out, seen = [], 0
        for i, rest in self.lines:
            if i is not None:
                seen = i + 1
            elif rest.startswith("f "):
                ids = [int(v.split("/")[0]) for v in rest.split()[1:]]
                pts = [self.points[k - 1 if k > 0 else seen + k] for k in ids]
                out += [(pts[0], pts[k], pts[k + 1]) for k in range(1, len(pts) - 1)]
        return out

    def orientations(self, limit: int = 4) -> list[dict]:
        """Gespeicherte Lage plus die Lagen mit dem kleinsten geschätzten Stützvolumen."""
        tri = np.array(self.triangles(), dtype=float)
        cross = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
        double = np.linalg.norm(cross, axis=1)
        tri, cross, double = tri[double > 1e-9], cross[double > 1e-9], double[double > 1e-9]
        normal, area = cross / double[:, None], double / 2
        if np.einsum("ij,ij->i", tri[:, 0], cross).sum() < 0:  # Netz ist nach innen gedreht
            normal = -normal
        groups: dict[tuple, float] = {}
        keys, index = np.unique(np.round(normal, 2), axis=0, return_inverse=True)
        for key, size in zip(keys, np.bincount(index.ravel(), weights=area)):
            groups[tuple(key)] = size
        flats = sorted(groups, key=groups.get, reverse=True)[:16]
        axes = [(0, 0, -1), (0, 0, 1), (0, 1, 0), (0, -1, 0), (1, 0, 0), (-1, 0, 0)]
        rows: list[dict] = []
        for down in [np.array(a, dtype=float) for a in axes + flats]:
            down /= np.linalg.norm(down)
            if rows and any(np.dot(down, r["_down"]) > 0.999 for r in rows):
                continue
            depth = tri @ down
            bed = depth.max()
            faces = normal @ down > 0.71
            resting = faces & (bed - depth.min(axis=1) < 0.05)
            hanging = faces & ~resting
            contact = float(area[resting].sum())
            support = float((area * (bed - depth.mean(axis=1)) * (normal @ down))[hanging].sum())
            if rows and contact < 1:
                continue
            nx, ny, nz = down
            flat = math.hypot(ny, nz)
            rx = math.degrees(math.atan2(-ny, -nz)) if flat > 1e-9 else 0.0
            ry = math.degrees(math.atan2(nx, flat if flat > 1e-9 else 0.0))
            rows.append({"_down": down, "_score": support + max(0.0, 50 - contact) * 20,
                         "rotate": [round(rx, 2) + 0.0, round(ry, 2) + 0.0, 0.0],
                         "height_mm": round(float(bed - depth.min()), 1), "contact_area_mm2": round(contact, 1),
                         "support_volume_estimate_cm3": round(support / 1000, 2), "stored": not rows})
        best = [rows[0], *sorted(rows[1:], key=lambda r: (r["_score"], r["height_mm"]))[:limit]]
        return [{k: v for k, v in r.items() if not k.startswith("_")} for r in best]

    def analyze(self) -> dict:
        """Kennzahlen in der Lage, in der das Modell gespeichert ist."""
        low, high = self.bounds()
        volume = area = overhang = contact = 0.0
        edges: Counter = Counter()
        triangles = self.triangles()
        for a, b, c in triangles:
            u, v = [b[i] - a[i] for i in range(3)], [c[i] - a[i] for i in range(3)]
            n = (u[1] * v[2] - u[2] * v[1], u[2] * v[0] - u[0] * v[2], u[0] * v[1] - u[1] * v[0])
            length = math.sqrt(n[0] ** 2 + n[1] ** 2 + n[2] ** 2)
            volume += (a[0] * n[0] + a[1] * n[1] + a[2] * n[2]) / 6
            area += length / 2
            if length and n[2] / length < -0.71:  # flacher als 45 Grad nach unten
                if max(a[2], b[2], c[2]) - low[2] < 0.05:
                    contact += length / 2
                else:
                    overhang += length / 2
            keys = [tuple(round(x, 4) for x in p) for p in (a, b, c)]
            if len(set(keys)) == 3:
                for p, q in ((0, 1), (1, 2), (2, 0)):
                    edges[(keys[p], keys[q]) if keys[p] < keys[q] else (keys[q], keys[p])] += 1
        return {"size_mm": [round(high[i] - low[i], 2) for i in range(3)], "triangles": len(triangles),
                "volume_cm3": round(abs(volume) / 1000, 2), "open_edges": sum(1 for n in edges.values() if n % 2),
                "contact_area_mm2": round(contact, 1),
                "overhang_percent": round(100 * overhang / area, 1) if area else 0}

    def write(self, path: Path) -> None:
        if self.is_obj:
            text = []
            for i, rest in self.lines:
                text.append(rest if i is None else "v {:.6f} {:.6f} {:.6f} {}".format(*self.points[i], rest).rstrip())
            path.write_text("\n".join(text) + "\n", encoding="utf-8")
            return
        body = bytearray(80) + struct.pack("<I", len(self.points) // 3)
        for i in range(0, len(self.points) - 2, 3):
            body += struct.pack("<12f2x", 0, 0, 0, *self.points[i], *self.points[i + 1], *self.points[i + 2])
        path.write_bytes(body)
