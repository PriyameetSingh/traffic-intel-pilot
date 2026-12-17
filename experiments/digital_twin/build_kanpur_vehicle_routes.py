"""Build illustrative driving paths from KMC road polygons (requires Shapely 2)."""

import json
import math

from shapely import affinity
from shapely.geometry import LineString, Point, shape
from shapely.ops import transform
from shapely.strtree import STRtree
from shapely.validation import make_valid

from build_kanpur_synthetic_demo import ROOT, SITES_PATH, load_sites

ORIGIN_LON, ORIGIN_LAT = 80.3319, 26.4499
LON_SCALE = 111320 * math.cos(math.radians(ORIGIN_LAT))
LAT_SCALE = 110574
ROAD_SOURCE = ROOT / "digital-twin/public/data/kanpur/kmc_roads.geojson"
OUTPUT = ROOT / "digital-twin/public/data/simulation/kanpur-vehicle-routes.json"


def project(lon, lat):
    return (ORIGIN_LON - lon) * LON_SCALE, (lat - ORIGIN_LAT) * LAT_SCALE


def polygons(geometry):
    if geometry.geom_type == "Polygon":
        yield geometry
    elif hasattr(geometry, "geoms"):
        for item in geometry.geoms:
            yield from polygons(item)


def build_paths(polygon):
    # Sweep across the long dimension. Sample within the road and split the
    # path anywhere a connecting segment would leave the footprint.
    corners = list(polygon.minimum_rotated_rectangle.exterior.coords)
    first, last = max(zip(corners, corners[1:]), key=lambda edge: math.dist(*edge))
    angle = math.atan2(last[1] - first[1], last[0] - first[0])
    rotated = affinity.rotate(polygon, -angle, origin=first, use_radians=True)
    min_x, min_y, max_x, max_y = rotated.bounds
    padded = rotated.buffer(0.02)
    for fraction in (0.36, 0.64):
        run = []
        for x in range(math.ceil(min_x) + 1, math.floor(max_x), 4):
            section = rotated.intersection(LineString([(x, min_y - 1), (x, max_y + 1)]))
            segments = [section] if section.geom_type == "LineString" else [part for part in getattr(section, "geoms", ()) if part.geom_type == "LineString"]
            swath = max(segments, key=lambda part: part.length, default=None)
            point = None
            if swath is not None and swath.length >= 4:
                low, high = sorted((swath.coords[0][1], swath.coords[-1][1]))
                point = (x, low + fraction * (high - low))
            if run and (point is None or not padded.covers(LineString([run[-1], point]))):
                yield from finish_path(run, first, angle, fraction)
                run = []
            if point is not None:
                run.append(point)
        yield from finish_path(run, first, angle, fraction)


def finish_path(run, origin, angle, fraction):
    if len(run) < 9:
        return
    line = affinity.rotate(LineString(run), angle, origin=origin, use_radians=True)
    # +x is west and +z is north. The lower cross-section coordinate
    # is on the left side of a vehicle moving along the sweep axis.
    points = list(line.coords)
    if fraction > 0.5:
        points.reverse()
    yield line.length, [[round(x, 2), round(z, 2)] for x, z in points]


def main():
    features = json.loads(ROAD_SOURCE.read_text(encoding="utf-8-sig"))["features"]
    roads = []
    for feature in features:
        geometry = feature["geometry"]
        if geometry:
            projected = transform(project, shape(geometry))
            roads.extend(part for part in polygons(make_valid(projected)) if part.area > 80)
    tree = STRtree(roads)
    result = {}
    for site in load_sites(ROOT / SITES_PATH):
        if site["lat"] is None:
            continue
        center = Point(project(site["lon"], site["lat"]))
        candidates = []
        for radius in (140, 240):
            area = center.buffer(radius)
            for index in tree.query(area, predicate="intersects"):
                for polygon in polygons(roads[index].intersection(area)):
                    if polygon.area < 120:
                        continue
                    for length, points in build_paths(polygon):
                        distance = center.distance(LineString(points))
                        candidates.append((length / (1 + distance / 65), points))
            if candidates:
                break
        result[site["id"]] = [points for _, points in sorted(candidates, reverse=True)[:8]]

    payload = {"schema_version": 1, "origin": {"lon": ORIGIN_LON, "lat": ORIGIN_LAT}, "sites": result}
    OUTPUT.write_text(json.dumps(payload, separators=(",", ":")) + "\n", encoding="utf-8")
    print(f"Built routes for {sum(bool(paths) for paths in result.values())}/{len(result)} mapped sites")


if __name__ == "__main__":
    main()
