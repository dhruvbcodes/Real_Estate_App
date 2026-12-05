"""What stops you: the upper bound from each limit, and which one is smallest."""
from __future__ import annotations

from dataclasses import dataclass

from app.envelope import Slice
from app.geometry import Site
from app.regimes import RegimeStatus
from app.rules import RuleBook

ROUNDING_M2 = 0.5


@dataclass(frozen=True)
class Limits:
    regime: str
    far_m2: float
    space_m2: float
    open_space_m2: float
    cap_m2: float
    achievable_m2: float
    limit: str  # far | regime_cap | open_space | setbacks_height


def limits(rules: RuleBook, site: Site, building_type: str, status: RegimeStatus, cut: list[Slice]) -> Limits:
    land = site.plot.area
    far = rules.value("far_max") * land
    space = sum(p.area for s in cut for p in s.pieces)
    land_rule = "open_land_residential_pct" if building_type == "condo" else "open_land_other_pct"
    ground = land - rules.value(land_rule) / 100 * land
    osr = rules.value("osr_min_pct") / 100
    open_space = 0.0
    for n in range(1, len(cut) + 1):
        plate = min(ground, land / (1 + osr * n))
        open_space = max(open_space, sum(min(s.pieces[0].area, plate) for s in cut[:n]))
    cap = status.gfa_cap_m2
    achievable = min(far, open_space, cap)
    if achievable >= far - ROUNDING_M2:
        limit = "far"
    elif achievable >= cap - ROUNDING_M2:
        limit = "regime_cap"
    elif open_space < space - 1:
        limit = "open_space"
    else:
        limit = "setbacks_height"
    return Limits(status.id, far, space, open_space, cap, achievable, limit)


def sentence(rules: RuleBook, best: Limits, status: RegimeStatus, closed_reason: str | None,
             no_design_reason: str | None = None) -> str:
    area = f"{best.achievable_m2:,.0f} m²"
    if no_design_reason:
        # A ceiling is only an upper bound: never offer it as room when no building form fits.
        text = f"No building form fits this plot. {no_design_reason}"
    elif best.limit == "far":
        text = f"The floor area ratio stops you: {rules.value('far_max'):g} × the land is {area}."
    elif best.limit == "regime_cap" and best.regime == "ordinary":
        text = (f"The line for tall or very large buildings ({rules.value('high_height_m'):g} m or "
                f"{rules.value('large_area_m2'):,.0f} m²) stops you at about {area}.")
    elif best.limit == "regime_cap":
        text = " ".join(status.reasons) or f"A floor area cap stops you at {area}."
    elif best.limit == "open_space":
        text = f"Open space stops you: ground must stay open, so at most about {area} fits."
    else:
        text = f"Setbacks and the height limit across the road stop you: at most about {area} fits."
    if closed_reason:
        text += f" Building taller or larger is closed: {closed_reason}"
    return text
