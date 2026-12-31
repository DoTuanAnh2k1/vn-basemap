"""Extract surveyed traffic features and road attributes without interpreting their legal scope."""

from .catalog import describe

# Keep directional, vehicle, lane and time qualifiers as part of the original OSM keys.
RULES = {
    "maxspeed", "minspeed", "maxheight", "maxwidth", "maxlength", "maxweight", "maxaxleload",
    "lanes", "oneway", "overtaking", "parking", "access", "vehicle", "motor_vehicle", "motorcar",
    "motorcycle", "moped", "bicycle", "hgv", "bus", "psv", "hazmat",
}
CONTROLS = {"speed_camera", "stop", "give_way", "traffic_signals"}


def inventory(kind, osm_id, tags, coordinates):
    """Return one GeoJSON feature for a tagged point or road, or None for unrelated objects."""
    if kind not in ("node", "way"):
        raise ValueError("Expected a node or way")
    highway = tags.get("highway")
    if kind == "way" and (not highway or tags.get("area") == "yes" or len(coordinates) < 2):
        return None

    has_sign = any(k == "traffic_sign" or k.startswith("traffic_sign:") for k in tags)
    if kind == "node" and highway not in CONTROLS and not has_sign:
        return None

    fields = {}
    for key, value in tags.items():
        root, _, qualifiers = key.partition(":")
        lane_rule = root in ("turn", "change") and qualifiers.partition(":")[0] == "lanes"
        if root in RULES or root == "traffic_sign" or lane_rule:
            fields[key] = value

    if kind == "node" and highway in CONTROLS:
        category = highway
    elif has_sign:
        category = "traffic_sign"
    elif kind == "way" and fields:
        category = "road_rules"
    else:
        return None

    if tags.get("traffic_sign"):
        fields.update(describe(tags["traffic_sign"], tags.get("maxspeed")))
    for key in ("highway", "direction", "camera:direction", "source:maxspeed", "traffic_signals:direction"):
        if key in tags:
            fields[key] = tags[key]
    return {
        "type": "Feature",
        "id": f"{kind}/{osm_id}",
        "properties": {"osm_type": kind, "osm_id": osm_id, "category": category, **fields},
        "geometry": {"type": "Point" if kind == "node" else "LineString", "coordinates": coordinates},
    }
