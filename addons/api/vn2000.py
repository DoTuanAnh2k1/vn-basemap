"""WGS 84 to VN-2000 and back: the same as addons/demo/www/vn2000.mjs, where the sources and formulas are explained.

x is the northing and y the easting, as Vietnamese documents name them. For reference only: good to about a metre.
"""
from math import asin, atan2, atanh, cos, cosh, degrees, hypot, radians, sin, sinh, sqrt

A = 6378137
F = 1 / 298.257223563
E2 = F * (2 - F)
SHIFT = (-191.90441429, -39.30318279, -111.45032835)
RX, RY, RZ = (radians(second / 3600) for second in (-0.00928836, 0.01975479, -0.00427372))
SCALE = 1.000000252906278
N = F / (2 - F)
R = A / (1 + N) * (1 + N ** 2 / 4 + N ** 4 / 64)
EASTING = 500000


def series(*rows):
    return [sum(c * N ** (i + 1) for i, c in enumerate(row)) for row in rows]


ALPHA = series((1 / 2, -2 / 3, 5 / 16, 41 / 180), (0, 13 / 48, -3 / 5, 557 / 1440), (0, 0, 61 / 240, -103 / 140),
               (0, 0, 0, 49561 / 161280))
BETA = series((1 / 2, -2 / 3, 37 / 96, -1 / 360), (0, 1 / 48, 1 / 15, -437 / 1440), (0, 0, 17 / 480, -37 / 840),
              (0, 0, 0, 4397 / 161280))
DELTA = series((2, -2 / 3, -2, 116 / 45), (0, 7 / 3, -8 / 5, -227 / 45), (0, 0, 56 / 15, -136 / 35), (0, 0, 0, 4279 / 630))


def total(terms, f):
    return sum(term * f(2 * (i + 1)) for i, term in enumerate(terms))


def to_geocentric(lon, lat):
    n = A / sqrt(1 - E2 * sin(lat) ** 2)
    return n * cos(lat) * cos(lon), n * cos(lat) * sin(lon), n * (1 - E2) * sin(lat)


def to_geographic(x, y, z):
    p = hypot(x, y)
    t = atan2(z, p * (1 - F))
    return atan2(y, x), atan2(z + E2 / (1 - F) * A * sin(t) ** 3, p - E2 * A * cos(t) ** 3)


def vn_to_wgs(x, y, z):
    return (SHIFT[0] + SCALE * (x + RZ * y - RY * z), SHIFT[1] + SCALE * (-RZ * x + y + RX * z),
            SHIFT[2] + SCALE * (RY * x - RX * y + z))


def wgs_to_vn(*wgs):
    vn = wgs
    for _ in range(3):
        vn = tuple(v + w - b for v, w, b in zip(vn, wgs, vn_to_wgs(*vn)))
    return vn


def scale_of(zone_width):
    return R * (0.9996 if zone_width == 6 else 0.9999)


def from_wgs84(lon, lat, meridian, zone_width=3):
    """(x, y) in metres"""
    lon, lat = to_geographic(*wgs_to_vn(*to_geocentric(radians(lon), radians(lat))))
    e = sqrt(E2)
    t = sinh(atanh(sin(lat)) - e * atanh(e * sin(lat)))
    away, k = lon - radians(meridian), scale_of(zone_width)
    xi, eta = atan2(t, cos(away)), atanh(sin(away) / sqrt(1 + t * t))
    return (k * (xi + total(ALPHA, lambda m: sin(m * xi) * cosh(m * eta))),
            EASTING + k * (eta + total(ALPHA, lambda m: cos(m * xi) * sinh(m * eta))))


def to_wgs84(x, y, meridian, zone_width=3):
    """(lon, lat) in degrees"""
    k = scale_of(zone_width)
    xi, eta = x / k, (y - EASTING) / k
    xi1 = xi - total(BETA, lambda m: sin(m * xi) * cosh(m * eta))
    eta1 = eta - total(BETA, lambda m: cos(m * xi) * sinh(m * eta))
    chi = asin(sin(xi1) / cosh(eta1))
    lon, lat = radians(meridian) + atan2(sinh(eta1), cos(xi1)), chi + total(DELTA, lambda m: sin(m * chi))
    return tuple(map(degrees, to_geographic(*vn_to_wgs(*to_geocentric(lon, lat)))))
