from __future__ import annotations

import math
from typing import Sequence

from .errors import DataError
from .models import Point2D, Point3D, Profile

EPS = 1e-9


def distance(p1: Point3D, p2: Point3D) -> float:
    return math.dist(p1, p2)


def beam_span(points: Sequence[Point3D]) -> float:
    if len(points) < 2:
        raise DataError("Для расчёта пролёта требуется минимум 2 точки")
    span = distance(points[0], points[-1])
    if span <= EPS:
        raise DataError("Вырожденный пролёт балки: крайние точки совпадают")
    return span


def _require_positive(value: float | None, name: str) -> float:
    if value is None or isinstance(value, bool) or not isinstance(value, (int, float)):
        raise DataError(f"Параметр '{name}' должен быть числом")
    if not math.isfinite(value) or value <= EPS:
        raise DataError(f"Параметр '{name}' должен быть положительным конечным числом")
    return float(value)


def section_contour(profile: Profile) -> list[Point2D]:
    """
    Замкнутый контур сечения против часовой стрелки с центром в (0, 0).
    Последняя точка совпадает с первой.
    """
    w = _require_positive(profile.width_mm, "width_mm")
    h = _require_positive(profile.height_mm, "height_mm")
    if profile.kind != "rect":
        t = _require_positive(profile.thickness_mm, "thickness_mm")
    hw, hh = w / 2.0, h / 2.0

    if profile.kind == "rect":
        if profile.thickness_mm is not None and _require_positive(profile.thickness_mm, "thickness_mm") > min(w, h):
            raise DataError("Для rect thickness_mm не должен превышать габарит")
        pts: list[Point2D] = [
            (-hw, -hh),
            (hw, -hh),
            (hw, hh),
            (-hw, hh),
        ]
    elif profile.kind == "angle":
        if t >= w or t >= h:
            raise DataError("Для angle thickness_mm должен быть меньше width_mm и height_mm")
        pts = [
            (-hw, -hh),
            (hw, -hh),
            (hw, -hh + t),
            (-hw + t, -hh + t),
            (-hw + t, hh),
            (-hw, hh),
        ]
    elif profile.kind == "ibeam":
        wt = _require_positive(profile.web_thickness_mm, "web_thickness_mm")
        if 2.0 * t >= h:
            raise DataError("Для ibeam должно выполняться 2 * thickness_mm < height_mm")
        if wt >= w:
            raise DataError("Для ibeam должно выполняться web_thickness_mm < width_mm")
        s = wt / 2.0
        pts = [
            (-hw, -hh),
            (hw, -hh),
            (hw, -hh + t),
            (s, -hh + t),
            (s, hh - t),
            (hw, hh - t),
            (hw, hh),
            (-hw, hh),
            (-hw, hh - t),
            (-s, hh - t),
            (-s, -hh + t),
            (-hw, -hh + t),
        ]
    else:
        raise DataError(f"Неподдерживаемый тип профиля: {profile.kind!r}")

    return pts + [pts[0]]