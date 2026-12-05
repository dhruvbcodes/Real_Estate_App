"""Plot shapes used by several tests, as metre offsets. Edge 0 faces the road."""
from shapely import affinity

from app.geometry import Frontage, build_site
from conftest import L_SHAPE, rect_utm, utm_poly

DUMBBELL = [(0, 0), (30, 0), (30, 13.5), (45, 13.5), (45, 0), (75, 0), (75, 30), (45, 30),
            (45, 16.5), (30, 16.5), (30, 30), (0, 30)]
U_SHAPE = [(0, 0), (60, 0), (60, 50), (42, 50), (42, 20), (18, 20), (18, 50), (0, 50)]
TRIANGLE = [(0, 0), (70, 0), (20, 55)]
PENTAGON = [(0, 0), (45, 0), (60, 30), (25, 55), (-10, 30)]

SHAPES = {
    "rectangle": rect_utm(40, 50),
    "l": utm_poly(L_SHAPE),
    "rotated": affinity.rotate(rect_utm(45, 55), 30, origin="centroid"),
    "sliver": rect_utm(9, 70),
    "u": utm_poly(U_SHAPE),
    "triangle": utm_poly(TRIANGLE),
    "pentagon": utm_poly(PENTAGON),
    "dumbbell": utm_poly(DUMBBELL),
}


def site_for(name, width):
    return build_site(SHAPES[name], [Frontage((0,), "r", width)])
