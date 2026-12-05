"""Whether each path (ordinary, or high-rise / extra-large) is open, and its floor area cap."""
from __future__ import annotations

from dataclasses import dataclass, field

from app.envelope import HIGH, ORDINARY
from app.geometry import TOL_M, Site
from app.rules import RuleBook


@dataclass(frozen=True)
class RegimeStatus:
    id: str
    allowed: bool
    reasons: list[str] = field(default_factory=list)
    gfa_cap_m2: float | None = None
    unknowns: list[str] = field(default_factory=list)


def roads_on_site(site: Site) -> list[tuple[float, float]]:
    """(plot side length, narrowest width) for each road the plot fronts."""
    grouped: dict[object, list] = {}
    for n, f in enumerate(site.frontages):
        if f.width_m is None:
            raise ValueError("Road width is needed to decide which rules apply.")
        grouped.setdefault(f.road_id if f.road_id is not None else n, []).append(f)
    return [(sum(site.frontage_length(f) for f in fs), min(f.width_m for f in fs)) for fs in grouped.values()]


def evaluate(rules: RuleBook, site: Site, building_type: str, regime: str) -> RegimeStatus:
    if regime == ORDINARY:
        return RegimeStatus(ORDINARY, True, [], rules.value("large_area_m2") - 1, [])
    roads = roads_on_site(site)

    def reaches(width_rule: str) -> bool:
        return any(length >= rules.value("access_side_m") - TOL_M and width >= rules.value(width_rule)
                   for length, width in roads)

    if not reaches("access_row_m"):
        return RegimeStatus(HIGH, False, [
            f"No plot side of at least {rules.value('access_side_m'):g} m on a road with "
            f"{rules.value('access_row_m'):g} m right-of-way or more (MR33 cl.2)."], None, [])
    reasons: list[str] = []
    cap = rules.value("far_max") * site.plot.area
    big = rules.value("access_big_area_m2")
    if not reaches("access_row_big_m") and cap > big:
        cap = big
        reasons.append(f"Floor area held to {big:,.0f} m²: more needs a road of "
                       f"{rules.value('access_row_big_m'):g} m (MR33 cl.2).")
    if building_type == "office" and not any(w >= rules.value("office_row_m") for _, w in roads):
        limit = rules.value("office_area_m2")
        if cap > limit:
            cap = limit
            reasons.append(f"Office held to {limit:,.0f} m²: more needs a road of {rules.value('office_row_m'):g} m, "
                           "or a station within 500 m, which is not checked (plan cl.16(10)).")
    return RegimeStatus(HIGH, True, reasons, cap, ["road_continuity", "access_width_to_building"])
