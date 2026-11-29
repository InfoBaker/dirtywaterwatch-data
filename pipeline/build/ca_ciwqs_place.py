"""CIWQS receiving-water placement, using the shared resolver and source points.

Destination coordinates validate a named water independently of the sewer origin.
An unmatched name never licenses substitution of a different water. For unnamed
Category 1 history only, a unique nearest mapped water within 2 km is our geographic
association, not a source claim or a downstream flow model. Source records are never
mutated. The shared-river pass still runs after this resolver step.
"""
from __future__ import annotations

import math
import re

from build.shared_rivers import distance_m

CURRENT = "ca-swrcb-ciwqs-spills-flatfile"
HISTORY = "ca-swrcb-ciwqs-sso-2006-order"
LATERALS = {'ca-swrcb-ciwqs-plps', 'ca-swrcb-ciwqs-plsd'}
NARRATIVE_SOURCES = {HISTORY, *LATERALS}
SOURCES = {CURRENT, *NARRATIVE_SOURCES}
LIMIT_M = 2000
TIE_M = 100
HISTORY_WATER_FIELDS = ("FINAL SPILL DEST EXPL", "SURFACE WATER IMPACT", "BEACH IMPACT")
ARRIVAL = re.compile(r"\b(?:enter(?:ed|s|ing)?|reach(?:ed|es|ing)?|impacted|affected|"
                     r"(?:flow(?:ed|s|ing)?|went|ran|drain(?:ed|s|ing)?|discharg(?:ed|es|ing)|"
                     r"spill(?:ed|s|ing)|overflow(?:ed|s|ing)|poured|washed|seeped|emptied|released)"
                     r"\s+(?:in)?to)\b", re.I)
WATER_NAME = re.compile(r"[A-Z][\w'’-]*(?:\s+[A-Z][\w'’-]*){0,5}\s+"
                        r"(?i:creek|river|slough|brook|bay|harbor|lake|pond|reservoir|ocean|channel)")


def history_receiving_text(raw, resolver, fields=HISTORY_WATER_FIELDS):
    """Read affirmative receiving statements, not every name in a narrative.

    A whole field can be a water-name list. Prose needs an affirmative arrival
    statement in its own sentence/clause. Watershed labels, conditional statements
    and a drain's downstream destination do not assert that this spill got there.
    Return whether substantive text existed separately: rejected prose must never
    reopen the unnamed-spill geographic fallback.
    """
    from build import status as S

    fields = [raw[k].strip() for k in fields
              if isinstance(raw.get(k), str) and raw[k].strip().lower() not in {"", "na", "n/a"}]
    accepted = []
    for field in fields:
        # Only a complete field of names is a name list; a name mentioned before
        # a denial in the same field is context, not an affirmative destination.
        names = [n for n in re.split(r"\s*(?:[,;]|\band\b|&)\s*", field.strip(" ."), flags=re.I) if n]
        if names and all((resolver is not None and resolver.known_name("CA", S.norm_name_in(n, "CA"))) or
               (WATER_NAME.fullmatch(n) and not ARRIVAL.search(n)
                and not re.search(r"\b(?:no|not|never|if|watershed)\b", n, re.I)) for n in names):
            accepted.extend(names)
            continue
        # Keep initials in L.A. and abbreviations such as No. intact.
        sentences = re.split(r"[;!?\n]+|(?<!\b[A-Za-z])(?<!\bNo)\.(?=\s|$)", field, flags=re.I)
        for sentence in sentences:
            if re.search(r"\b(?:if|unless|whenever)\b", sentence, re.I):
                continue
            # Relative clauses describe plumbing, not the spill's arrival there.
            sentence = re.split(r",?\s+\b(?:which|that)\s+(?:flow\w*|drain\w*|lead\w*|discharg\w*)\b",
                                sentence, maxsplit=1, flags=re.I)[0]
            for clause in re.split(r",|\bbut\b|\band\s+(?=(?:the\s+)?(?:spill|sewage|wastewater|sso|"
                                   r"did|never|entered|reached|flowed|went|discharged)\b)",
                                   sentence, flags=re.I):
                if re.search(r"\bwatersheds?\b|\bsub-watersheds?\b", clause, re.I):
                    continue
                # Negation must cover the arrival verb itself; an unrelated "no"
                # elsewhere in the clause must not erase an affirmative arrival.
                denials = [m.span() for rx in S.STATED_NO_WATER for m in rx.finditer(clause)]
                subject = re.search(r"\b(?:spill|sewage|wastewater|effluent|sso|overflow|discharge|release|liquid|"
                                    r"gallons)\b", clause, re.I)
                for arrival in ARRIVAL.finditer(clause):
                    # Qualifiers belong to this arrival, before its verb. Never
                    # strip them first or treat the month May as a modal verb.
                    prefix = clause[:arrival.start()]
                    qualified = re.search(
                        r"\b(?:may|might|could|would|should|will|can)\s+(?:(?:have|be|been|possibly)\s+)*$|"
                        r"\b(?:prevented|stopped|kept|blocked)\s+from\s+$|"
                        r"\b(?:expected|likely|unlikely|possible)\s+to\s+$|"
                        r"\b(?:generally|usually|typically|sometimes|potentially|possibly)\s*$",
                        prefix, re.I)
                    if qualified and qualified.group().strip().casefold() == 'may' and (
                        re.search(r"\b(?:in|during|throughout|since|last|this|early|late)\s+$",
                                  prefix[:qualified.start()], re.I)
                        or arrival.group().split()[0].lower().endswith(('ed', 'ing', 's'))):
                        qualified = None
                    if qualified and not re.search(r"\b(?:not|never)\s+$", prefix[:qualified.start()], re.I):
                        continue
                    implied = not clause[:arrival.start()].strip() or re.fullmatch(
                        r"\s*(?:it|this)\s+", clause[:arrival.start()], re.I)
                    if (subject or implied) and not any(a <= arrival.start() < b for a, b in denials):
                        passive = arrival.group().lower() in {"impacted", "affected"}
                        accepted.append((clause if passive else clause[arrival.start():]).strip())
                        break
    return "; ".join(accepted) or None, bool(fields)


def point(lat, lon):
    try:
        lat, lon = float(lat), float(lon)
    except (TypeError, ValueError):
        return None
    if math.isfinite(lat) and math.isfinite(lon) and 32.4 <= lat <= 42.1 and -124.6 <= lon <= -114:
        return lat, lon
    return None


def candidates(resolver, lat, lon):
    """Local bounding boxes, also observed for negative placement-cache lookups."""
    # 0.03 latitude / 0.04 longitude covers 2 km throughout California.
    return [s for s, w in resolver.waters.items() if w.get("state") == "CA" and w.get("bbox")
            and w["bbox"][0] - .04 <= lon <= w["bbox"][2] + .04
            and w["bbox"][1] - .03 <= lat <= w["bbox"][3] + .03]


def nearest(resolver, lat, lon):
    from build import status as S
    from shapely.geometry import Point
    from shapely.ops import nearest_points

    if resolver.dependencies:
        resolver.dependencies.observe(("ciwqs_candidates", lat, lon))
    found = []
    for slug in candidates(resolver, lat, lon):
        w = resolver.waters[slug]  # observes geometry and names for cache reuse
        g = S.water_geometry(slug, resolver.waters)
        if g is None or g.is_empty:
            continue
        # Metric projection, rather than treating a degree of longitude as a degree of latitude.
        from shapely.affinity import scale
        kx, ky = 111320 * math.cos(math.radians(lat)), 110574
        gm = scale(g, xfact=kx, yfact=ky, origin=(lon, lat))
        p = nearest_points(gm, Point(lon, lat))[0]
        xy = (lon + (p.x - lon) / kx, lat + (p.y - lat) / ky)
        d = distance_m((lon, lat), xy)
        if d <= LIMIT_M:
            found.append((d, slug, S.norm_name(w.get("name") or slug)))
    return sorted(found)


def apply(ev, original, resolver):
    """Return placement facts; retain all event IDs, source fields and link metadata."""
    from build import status as S

    raw = ev.get("raw") or {}
    if ev.get("source_id") not in SOURCES or (ev.get("source_id") not in LATERALS and str(raw.get("spill_category")) != "1"):
        return original
    if original.get("no_release") or original.get("no_receiving_water") or S.reached_no_water(ev):
        return original
    if S.event_state(ev) != "CA" or resolver.place_elsewhere(ev):
        return original

    text = ev.get("waterbody_text")
    narrative_present = False
    if not text and ev.get("source_id") in NARRATIVE_SOURCES:
        # The historical form has no receiving-water name column. Its destination
        # and impact narratives can still name waters, including ones absent from
        # our catalog. An unresolved narrative must not license nearest-water
        # inference or retain an unrelated geometry/operator-water assignment.
        text, narrative_present = history_receiving_text(raw, resolver,
            ("receiving_water_narrative",) if ev.get("source_id") in LATERALS else HISTORY_WATER_FIELDS)
    rest, labels = resolver.watershed_labels(text, "CA")
    if labels:
        text = (rest or text) if ev.get("source_id") in NARRATIVE_SOURCES else rest
    if text or narrative_present:
        points = []
        origin = point(ev.get("lat"), ev.get("lon"))
        for i, p in enumerate(raw.get("destination_points") or [], 1):
            xy = point(p.get("lat"), p.get("lon")) if isinstance(p, dict) else None
            if xy:
                points.append((*xy, f"source destination {i}"))
        if origin:
            points.append((*origin, "source origin"))
        if not points:
            points = [(None, None, "reported water name and place")]
        matched, evidence, had_name, ambiguous = [], [], False, False
        for lat, lon, basis in points:
            at = {**ev, "lat": lat, "lon": lon}
            # A negated name may resolve to a different namesake at each point.
            negated = resolver.negated_waters(text, "CA", at)
            slugs, _, amb = resolver.by_name(text, "CA", lat, lon, at)
            had_name |= bool(slugs)
            ambiguous |= amb
            kept, _, _ = resolver.guard_detail([s for s in slugs if s not in negated], at)
            for slug in kept:
                if slug in matched:
                    continue
                check_basis = "water outline"
                d = resolver.distance_m(slug, lat, lon) if lat is not None else None
                if lat is not None and d is None:
                    # An explicit name can be checked against its catalog extent
                    # when the optional outline is unavailable. This is not a
                    # distance to water and is never used for nearest-water inference.
                    w = resolver.waters[slug]
                    bbox = w.get("bbox")
                    if bbox:
                        xy = (max(bbox[0], min(lon, bbox[2])), max(bbox[1], min(lat, bbox[3])))
                        limit = S.WIDE_NAME_MATCH_M if w.get("kind") in S.WIDE_KINDS else S.NAME_MATCH_M
                        if distance_m((lon, lat), xy) > limit:
                            continue
                        check_basis = "catalog bounding box"
                    elif slug == "pacific-ocean-ca":
                        # The existing coastal record intentionally has no closed
                        # outline. Its explicit reported name remains sufficient.
                        check_basis = "reported coastal water name; no closed outline"
                    else:
                        continue
                if basis == "source origin" and any(
                    S.norm_name(resolver.waters[s]["name"]) == S.norm_name(resolver.waters[slug]["name"])
                    for s in matched
                ):
                    continue
                matched.append(slug)
                evidence.append({"water_slug": slug, "point_basis": basis, "lat": lat, "lon": lon,
                                 "distance_m": d, "check_basis": check_basis})
        if matched:
            return {"water_slugs": matched, "water_match": "name", "unknown_slugs": [],
                    "ciwqs_placement": {"method": "reported name checked against source points",
                                         "point_basis": evidence[0]["point_basis"], "matches": evidence},
                    "note": "We match the reported receiving water using " +
                            ", ".join(dict.fromkeys(p["point_basis"] for p in evidence)) +
                            "; geographic checks use " + ", ".join(dict.fromkeys(p["check_basis"] for p in evidence)) +
                            ". Distances to mapped waters are our calculations; the spill origin is unchanged."}
        reason = "ambiguous" if had_name or ambiguous else "no such water in our records"
        detail = ("The named water cannot be distinguished at the reported place from our records."
                  if reason == "ambiguous" else "We have no matching water record at the reported place.")
        return {"water_slugs": [], "water_match": "none", "unknown_slugs": [], "unplaced_reason": detail,
                "ciwqs_placement": {"unmatched_reason": reason}, "note": detail}

    if (ev.get("source_id") in LATERALS and original.get("water_slugs")
            and original.get("water_match") == "geometry"):
        return {**original,
                "ciwqs_placement": {"method": "source point near mapped water",
                                     "point_basis": "source origin", "determined_by": "DirtyWaterWatch"},
                "note": "We associate this spill with a mapped water using its source point. "
                        "This is our geographic determination; proximity does not establish a flow path."}

    if original.get("water_slugs") or ev.get("source_id") not in NARRATIVE_SOURCES:
        return original
    origin = point(ev.get("lat"), ev.get("lon"))
    if not origin:
        reason = "outside California" if raw.get("lat") and raw.get("lon") else "ambiguous"
        return {**original, "ciwqs_placement": {"unmatched_reason": reason},
                "unplaced_reason": "No usable source point identifies a water in California."}
    nearby = nearest(resolver, *origin)
    # Pieces of one named river do not compete with each other; distinct waters do.
    if nearby and any(x[2] != nearby[0][2] and x[0] - nearby[0][0] <= TIE_M for x in nearby[1:]):
        return {**original, "ciwqs_placement": {"unmatched_reason": "ambiguous"},
                "unplaced_reason": "Two mapped waters are within 100 m of the same nearest distance."}
    if not nearby:
        return {**original, "ciwqs_placement": {"unmatched_reason": "no such water in our records"},
                "unplaced_reason": "No mapped water lies within 2 km of the source point."}
    d, slug, _ = nearby[0]
    note = (f"We associate this spill with the nearest mapped water, {resolver.waters[slug]['name']}, "
            f"{d:,.0f} m from the source point (2 km limit). This is our geographic determination; "
            "the destination and impact fields name no water, and proximity does not establish a flow path.")
    return {"water_slugs": [slug], "water_match": "inferred", "unknown_slugs": [], "note": note,
            "ciwqs_placement": {"method": "nearest mapped water within 2000 m", "distance_m": round(d, 1),
                                 "point_basis": "source origin", "determined_by": "DirtyWaterWatch"}}
