from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from .errors import DataError

Point2D = tuple[float, float]
Point3D = tuple[float, float, float]
ProfileKind = Literal["rect", "angle", "ibeam"]
BeamKind = Literal["line", "spline"]


@dataclass(frozen=True)
class Profile:
    id: str
    kind: ProfileKind
    width_mm: float
    height_mm: float
    thickness_mm: float | None = None
    web_thickness_mm: float | None = None


@dataclass(frozen=True)
class Beam:
    id: str
    profile_id: str
    kind: BeamKind
    points: tuple[Point3D, ...]


def library_key(beam: Beam) -> str:
    if beam.kind == "line":
        return f"line:{beam.profile_id}"
    if beam.kind == "spline":
        return f"spline:{beam.id}"
    raise DataError(f"Неизвестный тип балки: {beam.kind!r}")