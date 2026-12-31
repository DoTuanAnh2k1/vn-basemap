"""Structural checks on OSM turn restrictions. Keep the original order of via ways."""


def check(tags, members, ways):
    """Return review codes for a restriction relation, including vehicle-specific rules.

    Members are (type, id, role) triples. A clipped extract can omit whole ways,
    so check connectivity only between known members. Ignore direction of travel.
    """
    rules = {value.split("@", 1)[0].strip() for key, value in tags.items()
             if (key == "restriction" or key.startswith("restriction:")) and value.strip()}
    issues = []
    roles = {"from": [], "via": [], "to": []}
    for kind, ref, role in members:
        if role in roles:
            roles[role].append((kind, ref))

    # no_entry can block several approaches and no_exit several departures.
    for role, exception in (("from", "no_entry"), ("to", "no_exit")):
        ends = roles[role]
        if not ends:
            issues.append("missing_" + role)
        elif any(kind != "w" for kind, _ in ends) or (len(ends) > 1 and rules and exception not in rules):
            issues.append("invalid_" + role)

    via = roles["via"]
    if not via:
        issues.append("missing_via")
    elif not (len(via) == 1 and via[0][0] == "n") and not all(kind == "w" for kind, _ in via):
        issues.append("invalid_via")
    if not rules:
        issues.append("missing_restriction")
    if issues:
        return issues

    def nodes(member):
        kind, ref = member
        return [ref] if kind == "n" else ways.get(ref)

    pairs = [(start, via[0]) for start in roles["from"]]
    pairs.extend(zip(via, via[1:]))
    pairs.extend((via[-1], end) for end in roles["to"])
    for a, b in pairs:
        left, right = nodes(a), nodes(b)
        if left and right and set(left).isdisjoint(right):
            issues.append("disconnected_restriction")
            break
    return issues


def turn(ref, tags, members, ways, points):
    """Export simple via-node turns only. Don't infer permissions for exceptions or via ways."""
    if tags.get("except") or tags.get("type") != "restriction" or len(members) != 3:
        return None
    if not (tags.get("restriction") or tags.get("restriction:conditional")):
        return None
    if any(k.startswith("restriction:") and k != "restriction:conditional" for k in tags):
        return None
    roles = {role: (kind, i) for kind, i, role in members}
    if any(roles.get(role, (None,))[0] != kind for role, kind in (("from", "w"), ("via", "n"), ("to", "w"))):
        return None
    source, via, target = (roles[k][1] for k in ("from", "via", "to"))
    if via not in points or via not in ways.get(source, ()) or via not in ways.get(target, ()):
        return None
    props = {k: v for k, v in tags.items() if k.startswith("restriction")}
    props.update(osm_type="relation", osm_id=ref, category="turn_restriction", way_id=source, to_way_id=target)
    return {"type": "Feature", "id": f"relation/{ref}", "properties": props,
            "geometry": {"type": "Point", "coordinates": points[via]}}
