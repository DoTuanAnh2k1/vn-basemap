"""Index local road segments for visual QA. All distances are approximate metres."""
from collections import defaultdict
from math import atan2, cos, degrees, floor, hypot, radians


class Network:
    def __init__(self, roads, points):
        self.points = points
        self.cells = defaultdict(list)
        self.owner = defaultdict(set)
        self.roads = roads
        for way, refs in roads.items():
            for node in refs:
                self.owner[node].add(way)
            for a, b in zip(refs, refs[1:]):
                if points[a] != points[b]:
                    for cell in self.cover(points[a], points[b]):
                        self.cells[cell].append((way, a, b))

    @staticmethod
    def cover(a, b):
        # One cell is about 100 m. Subdivide long diagonal segments to bound memory.
        x, y = a
        dx, dy = b[0] - x, b[1] - y
        steps = 1 + int(max(abs(dx), abs(dy)) * 1000)
        cells = set()
        last_u, last_v = floor(x * 1000), floor(y * 1000)
        for i in range(1, steps + 1):
            u = floor((x + dx * i / steps) * 1000)
            v = floor((y + dy * i / steps) * 1000)
            cells.update((j, k) for j in (last_u, u) for k in (last_v, v))
            last_u, last_v = u, v
        return cells

    def suggest(self, feature):
        """Keep original geometry. Only suggest a unique nearby way for human review."""
        x, y = feature["geometry"]["coordinates"]
        props = feature["properties"]
        u, v = floor(x * 1000), floor(y * 1000)
        scale = 111195 * cos(radians(y))
        distances = {}
        for i in range(u - 1, u + 2):
            for j in range(v - 1, v + 2):
                for way, a, b in self.cells.get((i, j), ()):
                    ax, ay = self.points[a]
                    bx, by = self.points[b]
                    dx, dy = (bx - ax) * scale, (by - ay) * 111195
                    px, py = (x - ax) * scale, (y - ay) * 111195
                    t = max(0, min(1, (dx * px + dy * py) / (dx * dx + dy * dy)))
                    dist = hypot(px - t * dx, py - t * dy)
                    if dist <= 15 and (way not in distances or dist < distances[way][0]):
                        distances[way] = (dist, degrees(atan2(dx, dy)) % 360)
        candidates = sorted(distances, key=distances.get)
        if not candidates:
            props["link_status"] = "unmatched"
            return
        way = candidates[0]
        dist, angle = distances[way]
        props["offset_m"] = round(dist, 2)
        if len(candidates) > 1 and distances[candidates[1]][0] - dist < 3:
            props.update(link_status="ambiguous", candidates=",".join(map(str, candidates)))
            return
        props.update(link_status="suggested", way_id=way)
        if props.get("direction") in ("forward", "backward"):
            props["heading"] = round(angle + (180 if props["direction"] == "backward" else 0)) % 360

    def crossings(self):
        """Flag interior intersections between different roads without a shared vertex."""
        checked = set()
        for cell in sorted(self.cells):
            segments = self.cells[cell]
            for i, (way, a, b) in enumerate(segments):
                x, y = self.points[a]
                dx, dy = self.points[b][0] - x, self.points[b][1] - y
                for other, c, d in segments[:i]:
                    if way == other or a in (c, d) or b in (c, d):
                        continue
                    u, v = self.points[c]
                    du, dv = self.points[d][0] - u, self.points[d][1] - v
                    det = dx * dv - dy * du
                    if not det:
                        continue
                    t = ((u - x) * dv - (v - y) * du) / det
                    s = ((u - x) * dy - (v - y) * dx) / det
                    if 0 < t < 1 and 0 < s < 1 and (way, a, b, other, c, d) not in checked:
                        checked.add((way, a, b, other, c, d))
                        yield way, other, (x + t * dx, y + t * dy)

    def islands(self, inside):
        """Small components wholly inside the extract. Ignore the largest component."""
        remaining = set(self.roads)
        components = []
        while remaining:
            group = set()
            pending = [remaining.pop()]
            while pending:
                way = pending.pop()
                group.add(way)
                for node in self.roads[way]:
                    extra = self.owner[node] & remaining
                    pending.extend(extra)
                    remaining.difference_update(extra)
            components.append(group)
        largest = max(map(len, components), default=0)
        for group in components:
            if len(group) < largest and all(inside(self.points[n]) for w in group for n in self.roads[w]):
                yield min(group), len(group)
