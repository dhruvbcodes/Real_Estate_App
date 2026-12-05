from pathlib import Path

import pytest
from shapely.geometry import LineString, Point, Polygon, mapping

from app.geometry import Frontage, build_site, to_utm, to_wgs
from app.rules import load_rules

ORIGIN = to_utm(Point(100.5740, 13.7785))
X0, Y0 = ORIGIN.x, ORIGIN.y


def utm_poly(points) -> Polygon:
    """Polygon from metre offsets relative to the test origin."""
    return Polygon([(X0 + x, Y0 + y) for x, y in points])


def rect_utm(w, d, x=0.0, y=0.0) -> Polygon:
    """Anticlockwise rectangle; edge 0 is the south side."""
    return utm_poly([(x, y), (x + w, y), (x + w, y + d), (x, y + d)])


def geojson_of(poly_utm) -> dict:
    g = mapping(to_wgs(poly_utm))
    return {"type": "Polygon", "coordinates": [[list(p) for p in g["coordinates"][0]]]}


def rect_geojson(w, d, x=0.0, y=0.0) -> dict:
    return geojson_of(rect_utm(w, d, x, y))


def utm_line(points) -> LineString:
    return LineString([(X0 + x, Y0 + y) for x, y in points])


L_SHAPE = [(0, 0), (40, 0), (40, 20), (20, 20), (20, 50), (0, 50)]


@pytest.fixture
def plot_inside():
    return rect_utm(40, 50)


RULES_PATH = Path(__file__).parents[2] / "data" / "rules.json"


@pytest.fixture(scope="session")
def rules():
    return load_rules(RULES_PATH)


def make_site(w, d, width, road="r"):
    """Rectangle w x d with its south side (edge 0) on a road of the given right-of-way."""
    return build_site(rect_utm(w, d), [Frontage((0,), road, width)])


@pytest.fixture
def site():
    return make_site
