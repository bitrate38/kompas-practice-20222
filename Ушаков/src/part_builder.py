from __future__ import annotations

import json
import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

from .errors import BuildError, DataError
from .geometry import EPS, beam_span, distance, section_contour
from .kompas_api import KompasContext, create_part, save_document
from .models import Beam, Point2D, Point3D, Profile

DEFAULT_TEMPLATE_LENGTH_MM = 1000.0
REQUIRED_LINE_VARS = ("width", "height", "length")
REQUIRED_SPLINE_VARS = ("width", "height", "span")


@dataclass(frozen=True)
class PartBuildResult:
    path: Path
    variables: dict[str, float]
    is_mock: bool


def _profile_variables(profile: Profile) -> dict[str, float]:
    variables: dict[str, float] = {
        "width": float(profile.width_mm),
        "height": float(profile.height_mm),
    }
    if profile.kind != "rect":
        variables["thickness"] = float(profile.thickness_mm)
    if profile.web_thickness_mm is not None:
        variables["web_thickness"] = float(profile.web_thickness_mm)
    return variables


def _write_mock_artifact(out_path: str | Path, payload: dict[str, Any]) -> Path:
    abs_path = Path(out_path).resolve()
    abs_path.parent.mkdir(parents=True, exist_ok=True)
    if abs_path.exists():
        raise BuildError(f"Файл уже существует: {abs_path}")
    abs_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return abs_path


def _add_line_segment(segs: Any, x1: float, y1: float, x2: float, y2: float, style: int) -> None:
    seg = segs.Add()
    if seg is None:
        raise BuildError("Не удалось создать отрезок 2D")
    seg.SetX1(float(x1))
    seg.SetY1(float(y1))
    seg.SetX2(float(x2))
    seg.SetY2(float(y2))
    seg.SetStyle(style)
    if not seg.Update():
        raise BuildError("Не удалось обновить отрезок 2D")


def _add_line_dimension(
    dims: Any,
    x1: float,
    y1: float,
    x2: float,
    y2: float,
    x3: float,
    y3: float,
    orientation: int,
) -> None:
    dim = dims.Add()
    if dim is None:
        raise BuildError("Не удалось создать линейный размер 2D")
    dim.SetX1(float(x1))
    dim.SetY1(float(y1))
    dim.SetX2(float(x2))
    dim.SetY2(float(y2))
    dim.SetX3(float(x3))
    dim.SetY3(float(y3))
    dim.SetOrientation(orientation)
    if not dim.Update():
        raise BuildError("Не удалось обновить линейный размер 2D")


def _add_external_variables(part: Any, variables: dict[str, float]) -> None:
    notes = {
        "width": "Ширина профиля, мм",
        "height": "Высота профиля, мм",
        "thickness": "Толщина полки, мм",
        "web_thickness": "Толщина стенки, мм",
        "length": "Длина прямой балки, мм",
        "span": "Пролёт сплайновой балки, мм",
    }
    for name, value in variables.items():
        var = part.AddVariable(name, float(value), notes.get(name, ""))
        if var is None:
            raise BuildError(f"Не удалось создать переменную {name!r}")
        var.SetExternal(True)


def _bind_extrusion_depth_variable(ctx: KompasContext, extrusion: Any, length_mm: float, var_name: str = "length") -> None:
    feat = ctx.ksapi.IFeature(extrusion)
    ext_vars = feat.GetVariables(False, False) or []
    target = None

    for var in ext_vars:
        vname = (var.GetName() or "").lower()
        note = (var.GetParameterNote() or var.GetNote() or "").lower()
        if vname in ("distance", "distance1", "depth") or "расстоян" in note or "глубин" in note:
            target = var
            break

    if target is None:
        matches = [var for var in ext_vars if abs(float(var.GetValue()) - length_mm) < 1e-3]
        if len(matches) == 1:
            target = matches[0]

    if target is None:
        found = [(v.GetName(), v.GetValue(), v.GetParameterNote()) for v in ext_vars]
        raise BuildError(f"Не найдена переменная глубины выдавливания для привязки {var_name!r}. Найдено: {found}")

    target.SetExpression(var_name)


def _create_section_sketch(
    ctx: KompasContext,
    part: Any,
    plane: Any,
    contour: list[Point2D],
    name: str,
    center_3d: Point3D | None = None,
) -> Any:
    mc = part.GetModelContainer()
    sketch = mc.GetSketchs().Add()
    if sketch is None:
        raise BuildError("Не удалось создать объект эскиза")

    sketch.SetName(name)
    sketch.SetPlane(plane)
    if not sketch.Update():
        raise BuildError(f"Не удалось разместить эскиз {name!r} на плоскости")

    offset_x = 0.0
    offset_y = 0.0
    if center_3d is not None:
        ok, offset_x, offset_y = sketch.GetPointProjectionToXY(
            float(center_3d[0]),
            float(center_3d[1]),
            float(center_3d[2]),
            0.0,
            0.0,
        )
        if not ok:
            raise BuildError("Не удалось спроецировать начальную точку траектории на плоскость эскиза")

    doc2d_raw = sketch.BeginEdit(False)
    if doc2d_raw is None:
        raise BuildError(f"Не удалось открыть эскиз {name!r} для редактирования")

    try:
        doc2d = ctx.ksapi.IKompasDocument2D(doc2d_raw)
        view = doc2d.GetViewsAndLayersManager().GetViews().GetActiveView()
        if view is None:
            raise BuildError("Не удалось получить активный вид эскиза")
        segs = ctx.ksapi.IDrawingContainer(view).GetLineSegments()
        for (x1, y1), (x2, y2) in zip(contour, contour[1:]):
            _add_line_segment(segs, x1 + offset_x, y1 + offset_y, x2 + offset_x, y2 + offset_y, ctx.c.ksCSNormal)
    finally:
        sketch.EndEdit()

    return sketch


def build_section_2d(
    ctx: KompasContext,
    profile: Profile,
    out_path: str | Path,
    doc_kind: Literal["drawing", "fragment"] = "fragment",
    visible: bool = True,
) -> Path:
    """Строит 2D-фрагмент (.frw) или чертёж (.cdw) сечения профиля с осями и размерами."""
    contour = section_contour(profile)

    if ctx.is_mock:
        return _write_mock_artifact(
            out_path,
            {
                "kind": f"2d_{doc_kind}",
                "profile_id": profile.id,
                "contour": contour,
                "variables": _profile_variables(profile),
            },
        )

    doc_type = ctx.c.ksDocumentDrawing if doc_kind == "drawing" else ctx.c.ksDocumentFragment
    doc = ctx.app.GetDocuments().Add(doc_type, visible)
    if doc is None:
        raise BuildError(f"Не удалось создать 2D-документ ({doc_kind})")

    doc2d = ctx.ksapi.IKompasDocument2D(doc)
    view = doc2d.GetViewsAndLayersManager().GetViews().GetActiveView()
    if view is None:
        raise BuildError("Не удалось получить активный вид 2D-документа")

    segs = ctx.ksapi.IDrawingContainer(view).GetLineSegments()
    cx, cy = (115.0, 170.0) if doc_kind == "drawing" else (0.0, 0.0)

    for (x1, y1), (x2, y2) in zip(contour, contour[1:]):
        _add_line_segment(segs, x1 + cx, y1 + cy, x2 + cx, y2 + cy, ctx.c.ksCSNormal)

    ext = 15.0
    hw = profile.width_mm / 2.0 + ext
    hh = profile.height_mm / 2.0 + ext
    _add_line_segment(segs, cx - hw, cy, cx + hw, cy, ctx.c.ksCSAxial)
    _add_line_segment(segs, cx, cy - hh, cx, cy + hh, ctx.c.ksCSAxial)

    dims = ctx.ksapi.ISymbols2DContainer(view).GetLineDimensions()
    w2 = profile.width_mm / 2.0
    h2 = profile.height_mm / 2.0
    t = profile.thickness_mm

    _add_line_dimension(dims, cx - w2, cy + h2, cx + w2, cy + h2, cx, cy + h2 + 20.0, ctx.c.ksLinDHorizontal)
    _add_line_dimension(dims, cx - w2, cy - h2, cx - w2, cy + h2, cx - w2 - 20.0, cy, ctx.c.ksLinDVertical)

    if profile.kind == "ibeam" and profile.web_thickness_mm is not None:
        s = profile.web_thickness_mm / 2.0
        _add_line_dimension(
            dims,
            cx + w2,
            cy + h2 - t,
            cx + w2,
            cy + h2,
            cx + w2 + 18.0,
            cy + h2 - t / 2.0,
            ctx.c.ksLinDVertical,
        )
        _add_line_dimension(
            dims,
            cx - s,
            cy - h2 + t,
            cx + s,
            cy - h2 + t,
            cx,
            cy - h2 - 20.0,
            ctx.c.ksLinDHorizontal,
        )
    elif profile.kind == "angle":
        _add_line_dimension(
            dims,
            cx + w2,
            cy - h2,
            cx + w2,
            cy - h2 + t,
            cx + w2 + 18.0,
            cy - h2 + t / 2.0,
            ctx.c.ksLinDVertical,
        )

    doc2d.RebuildDocument()
    return save_document(ctx, doc, out_path)


def build_line_template(
    ctx: KompasContext,
    profile: Profile,
    out_path: str | Path,
    length_mm: float = DEFAULT_TEMPLATE_LENGTH_MM,
    visible: bool = True,
) -> PartBuildResult:
    """Строит параметризованную прямую балку (.m3d) выдавливанием вдоль +Z."""
    if isinstance(length_mm, bool) or not math.isfinite(length_mm) or length_mm <= EPS:
        raise DataError("Длина прямой балки должна быть положительным конечным числом")

    contour = section_contour(profile)
    variables = _profile_variables(profile)
    variables["length"] = float(length_mm)

    if ctx.is_mock:
        saved = _write_mock_artifact(
            out_path,
            {
                "kind": "line",
                "profile_id": profile.id,
                "profile_kind": profile.kind,
                "contour_vertices": len(contour) - 1,
                "variables": variables,
            },
        )
        return PartBuildResult(path=saved, variables=variables, is_mock=True)

    handle = create_part(ctx, visible=visible)
    part = handle.part

    plane_xoy = part.GetDefaultObject(ctx.c3d.o3d_planeXOY)
    if plane_xoy is None:
        raise BuildError("Не удалось получить базовую плоскость XOY")

    sketch = _create_section_sketch(ctx, part, plane_xoy, contour, name="Сечение балки")

    mc = part.GetModelContainer()
    extrusion = mc.GetExtrusions().Add(ctx.c3d.o3d_baseExtrusion)
    if extrusion is None:
        raise BuildError("Не удалось создать операцию выдавливания")

    dt_normal = getattr(ctx.c3d, "dtNormal", 0)
    et_blind = getattr(ctx.c3d, "etBlind", 0)

    extrusion.SetName("Прямая балка")
    extrusion.SetProfiles([sketch])
    extrusion.SetDirection(dt_normal)
    extrusion.SetExtrusionType(True, et_blind)
    extrusion.SetDepth(True, float(length_mm))
    if not extrusion.Update():
        raise BuildError("Операция выдавливания прямой балки завершилась с ошибкой")

    _add_external_variables(part, variables)
    _bind_extrusion_depth_variable(ctx, extrusion, float(length_mm), var_name="length")

    part.RebuildModel(True)
    handle.doc3d.RebuildDocument()
    saved = save_document(ctx, handle.doc, out_path)
    return PartBuildResult(path=saved, variables=variables, is_mock=False)


def build_spline_part(
    ctx: KompasContext,
    profile: Profile,
    beam: Beam,
    out_path: str | Path,
    visible: bool = True,
) -> PartBuildResult:
    """Строит параметризованную сплайновую балку (.m3d) кинематической операцией."""
    if beam.kind != "spline":
        raise DataError(f"Ожидалась балка типа 'spline', получено {beam.kind!r}")
    if beam.profile_id != profile.id:
        raise DataError(f"Несовпадение profile_id: балка {beam.profile_id!r}, профиль {profile.id!r}")
    if len(beam.points) < 3:
        raise DataError(f"Сплайновая балка '{beam.id}' должна содержать минимум 3 точки")
    for p1, p2 in zip(beam.points, beam.points[1:]):
        if distance(p1, p2) <= EPS:
            raise DataError(f"Сплайновая балка '{beam.id}' содержит совпадающие соседние точки")

    contour = section_contour(profile)
    span = beam_span(beam.points)
    variables = _profile_variables(profile)
    variables["span"] = float(span)

    if ctx.is_mock:
        saved = _write_mock_artifact(
            out_path,
            {
                "kind": "spline",
                "beam_id": beam.id,
                "profile_id": profile.id,
                "profile_kind": profile.kind,
                "points": list(beam.points),
                "contour_vertices": len(contour) - 1,
                "variables": variables,
            },
        )
        return PartBuildResult(path=saved, variables=variables, is_mock=True)

    handle = create_part(ctx, visible=visible)
    part = handle.part
    mc = part.GetModelContainer()
    aux = ctx.ksapi.IAuxiliaryGeomContainer(part)

    # 1. Пространственный интерполяционный сплайн по точкам прохождения
    spline = aux.GetSplines3D().Add()
    if spline is None:
        raise BuildError("Не удалось создать 3D-сплайн")
    spline.SetName(f"Траектория {beam.id}")
    spline.SetClosed(False)
    spline.SetSplineOnPoles(False)
    for idx, (x, y, z) in enumerate(beam.points):
        vertex = spline.AddVertex(idx)
        if vertex is None:
            raise BuildError(f"Не удалось добавить вершину #{idx} 3D-сплайна")
        vertex.SetParamVertex(float(x), float(y), float(z), 0.0)
        if not vertex.Update():
            raise BuildError(f"Не удалось обновить вершину #{idx} 3D-сплайна")
    if not spline.Update():
        raise BuildError("Не удалось построить 3D-сплайн по опорным точкам")

    # 2. Точка начала траектории и плоскость, перпендикулярная траектории в этой точке
    x0, y0, z0 = beam.points[0]
    start_point = mc.GetPoints3D().Add()
    if start_point is None:
        raise BuildError("Не удалось создать начальную 3D-точку")
    start_point.SetName("Начало траектории")
    start_point.SetX(float(x0))
    start_point.SetY(float(y0))
    start_point.SetZ(float(z0))
    if not start_point.Update():
        raise BuildError("Не удалось обновить начальную 3D-точку")

    plane_raw = aux.GetPlanes3D().Add(ctx.c3d.o3d_planePerpendicular)
    if plane_raw is None:
        raise BuildError("Не удалось создать перпендикулярную плоскость")
    plane = ctx.ksapi.IPlane3DPerpendicularByEdge(plane_raw)
    plane.SetName("Плоскость сечения")
    plane.SetEdge(spline)
    plane.SetPoint(start_point)
    if not plane.Update():
        raise BuildError("Не удалось построить плоскость, перпендикулярную траектории")

    # 3. Эскиз сечения со смещением в начало траектории
    sketch = _create_section_sketch(
        ctx,
        part,
        plane,
        contour,
        name="Сечение балки",
        center_3d=beam.points[0],
    )

    # 4. Кинематическая операция вдоль траектории
    evolution = mc.GetEvolutions().Add(ctx.c3d.o3d_baseEvolution)
    if evolution is None:
        raise BuildError("Не удалось создать кинематическую операцию")
    evolution.SetName(f"Сплайновая балка {beam.id}")
    evolution.SetSketch(sketch)
    evolution.SetEdges([spline])
    if not evolution.Update():
        raise BuildError("Кинематическая операция завершилась с ошибкой (проверьте кривизну траектории)")

    _add_external_variables(part, variables)

    part.RebuildModel(True)
    handle.doc3d.RebuildDocument()
    saved = save_document(ctx, handle.doc, out_path)
    return PartBuildResult(path=saved, variables=variables, is_mock=False)