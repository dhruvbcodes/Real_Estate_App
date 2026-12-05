import pytest
from shapely import affinity

from app.geometry import Frontage, PlotError, build_site, parse_plot, pieces, suggest_edges, to_utm
from conftest import L_SHAPE, geojson_of, rect_geojson, rect_utm, utm_line, utm_poly


def ring(points):
    return {"type": "Polygon", "coordinates": [points]}


BOW_TIE = geojson_of(utm_poly([(0, 0), (40, 40), (40, 0), (0, 40)]))
TWO_POINTS = ring([[100.574, 13.7785], [100.575, 13.7785], [100.574, 13.7785]])
COLLINEAR = ring([[100.574, 13.7785], [100.575, 13.7785], [100.576, 13.7785]])
NAN_POINT = ring([[100.574, 13.7785], [float("nan"), 13.7785], [100.576, 13.779]])
TOO_BIG = geojson_of(rect_utm(600, 600))
FAR_AWAY = ring([[500.0, 13.0], [501.0, 13.0], [501.0, 14.0]])


def test_rectangle_area():
    assert to_utm(parse_plot(rect_geojson(40, 50))).area == pytest.approx(2000, abs=1)


@pytest.mark.parametrize("shape,code", [
    (BOW_TIE, "self_intersecting"), (TWO_POINTS, "too_few_points"), (COLLINEAR, "too_small"),
    (NAN_POINT, "bad_coordinates"), (TOO_BIG, "too_large"), (FAR_AWAY, "bad_coordinates"),
    ({"type": "Point", "coordinates": [0, 0]}, "not_polygon"),
    (ring([[1, 2], ["a", 3], [4, 5]]), "bad_coordinates"),
])
def test_rejects(shape, code):
    with pytest.raises(PlotError) as e:
        parse_plot(shape)
    assert e.value.code == code


def test_rejects_holes():
    g = rect_geojson(40, 50)
    g["coordinates"].append(rect_geojson(5, 5, 10, 10)["coordinates"][0])
    with pytest.raises(PlotError) as e:
        parse_plot(g)
    assert e.value.code == "has_holes"


def test_rejects_too_many_points():
    pts = [(i * 0.5, 0) for i in range(201)] + [(100, 50), (0, 50)]
    with pytest.raises(PlotError) as e:
        parse_plot(geojson_of(utm_poly(pts)))
    assert e.value.code == "too_many_points"


def test_duplicate_points_removed():
    g = rect_geojson(40, 50)
    r = g["coordinates"][0]
    r.insert(1, list(r[1]))
    assert len(parse_plot(g).exterior.coords) == 5


@pytest.mark.parametrize("shape", [utm_poly(L_SHAPE), affinity.rotate(rect_utm(40, 50), 30, origin="centroid")])
def test_shape_area_survives_round_trip(shape):
    assert to_utm(parse_plot(geojson_of(shape))).area == pytest.approx(shape.area, abs=1)


def test_orientation_does_not_matter():
    anti = build_site(rect_utm(40, 50), [Frontage((0,), None, 12.0)])
    clock_poly = utm_poly([(0, 0), (0, 50), (40, 50), (40, 0)])  # south side is edge 3
    clock = build_site(clock_poly, [Frontage((3,), None, 12.0)])
    assert anti.plot.area == pytest.approx(clock.plot.area)
    assert anti.frontage_length(anti.frontages[0]) == pytest.approx(40)
    assert clock.frontage_length(clock.frontages[0]) == pytest.approx(40)
    assert len(anti.neighbour_edges()) == len(clock.neighbour_edges()) == 3


@pytest.mark.parametrize("frontages", [
    [Frontage((9,), None, 12.0)], [Frontage((-1,), None, 12.0)], [Frontage((), None, 12.0)],
    [Frontage((0,), None, 12.0), Frontage((0,), None, 8.0)],
])
def test_bad_edge(frontages):
    with pytest.raises(PlotError) as e:
        build_site(rect_utm(40, 50), frontages)
    assert e.value.code == "bad_frontage"


@pytest.mark.parametrize("w", [0, -3, 201, float("inf")])
def test_bad_width(w):
    with pytest.raises(PlotError) as e:
        build_site(rect_utm(40, 50), [Frontage((0,), None, w)])
    assert e.value.code == "bad_road_width"


def test_unknown_width_allowed():
    assert build_site(rect_utm(40, 50), [Frontage((0,), None, None)]).frontages[0].width_m is None


def test_pieces_sorted_and_filtered():
    g = rect_utm(10, 10).union(rect_utm(20, 20, 100, 0)).union(rect_utm(0.5, 0.5, 200, 0))
    assert [round(p.area) for p in pieces(g)] == [400, 100]


def test_suggests_south_edge():
    road = utm_line([(-20, -6), (60, -6)])
    assert suggest_edges(rect_utm(40, 50), road, 12.0) == [0]


def test_does_not_suggest_far_side_of_shallow_plot():
    road = utm_line([(-20, -6), (60, -6)])
    assert suggest_edges(rect_utm(40, 4), road, 12.0) == [0]


def test_two_segments_with_different_widths_both_suggest():
    road = utm_line([(-20, -20), (60, -20)])
    assert suggest_edges(rect_utm(40, 50), road, 40.0) == [0]
    assert suggest_edges(rect_utm(40, 50), road, 100.0) == [0]


def test_unknown_width_searches_ten_metres():
    assert suggest_edges(rect_utm(40, 50), utm_line([(-20, -9.9), (60, -9.9)]), None) == [0]
    assert suggest_edges(rect_utm(40, 50), utm_line([(-20, -10.1), (60, -10.1)]), None) == []
