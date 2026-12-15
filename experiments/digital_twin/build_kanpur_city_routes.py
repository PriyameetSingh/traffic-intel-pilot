"""Bake illustrative two-way traffic paths inside KMC road polygons (Shapely 2)."""
import json
import math
from shapely.geometry import LineString, box, shape
from shapely.ops import transform
from shapely.validation import make_valid

from build_kanpur_vehicle_routes import (
    ORIGIN_LAT, ORIGIN_LON, OUTPUT, ROAD_SOURCE, build_paths, polygons, project,
)


def pieces(road):
    # Keep long, winding highways local to the sweep and bound intersection cost.
    left, bottom, right, top = road.bounds
    if max(right-left, top-bottom) < 1200:
        yield road
        return
    for x in range(math.floor(left), math.ceil(right), 900):
        for z in range(math.floor(bottom), math.ceil(top), 900):
            yield from polygons(road.intersection(box(x, z, x+900, z+900)))


def bake():
    features = json.loads(ROAD_SOURCE.read_text(encoding="utf-8-sig"))["features"]
    for feature in features:
        props = feature["properties"]
        if not feature["geometry"] or props["area_m2"] < 850:
            continue
        for road in polygons(make_valid(transform(project, shape(feature["geometry"])))):
            for part in pieces(road):
                if part.area < 300:
                    continue
                for length, points in build_paths(part):
                    if length < 60:
                        continue
                    line = LineString(points).simplify(.35)
                    path = [[round(x, 2), round(z, 2)] for x, z in line.coords]
                    if not part.covers(LineString(path)):
                        path = points
                    if part.covers(LineString(path)):
                        yield [props["class"], path]


if __name__ == "__main__":
    roads = list(bake())
    payload = {"schema_version": 1, "origin": {"lon": ORIGIN_LON, "lat": ORIGIN_LAT}, "roads": roads}
    OUTPUT.with_name("kanpur-city-routes.json").write_text(
        json.dumps(payload, separators=(",", ":")) + "\n", encoding="utf-8")
    print(len(roads), "directed paths,", round(sum(LineString(p).length for _, p in roads)/1000), "km")
