from __future__ import annotations

import json
import math
import os
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .errors import BuildError


@dataclass
class KompasContext:
    is_mock: bool
    app: Any = None
    ksapi: Any = None
    c: Any = None
    c3d: Any = None


@dataclass
class PartHandle:
    doc: Any
    doc3d: Any
    part: Any


def _resolve_kompas_bin() -> str:
    env_bin = os.environ.get("KOMPAS_BIN")
    if env_bin and os.path.isdir(env_bin):
        return env_bin

    candidates = [
        "/opt/ascon/kompas3d-v25/Bin",
        r"C:\Program Files\ASCON\KOMPAS-3D v25\Bin",
        r"C:\Program Files\ASCON\KOMPAS-3D v25 Study\Bin",
    ]
    if sys.platform == "win32":
        import winreg
        try:
            with winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, r"CLSID\{8C3719B5-0DF2-4C12-9CA8-3AF4827A3BBB}\LocalServer32") as key:
                exe = winreg.QueryValueEx(key, "")[0].strip('"')
                candidates.insert(0, str(Path(exe).parent))
        except OSError:
            pass
    for path in candidates:
        if os.path.isdir(path):
            return path

    raise BuildError(
        "Не найдена папка Bin КОМПАС-3D v25. "
        "Укажите путь в переменной окружения KOMPAS_BIN."
    )


def _load_ksapi() -> tuple[Any, Any, Any]:
    kompas_bin = _resolve_kompas_bin()
    if kompas_bin not in sys.path:
        sys.path.insert(0, kompas_bin)

    prev_cwd = os.getcwd()
    try:
        os.chdir(kompas_bin)
        import ksapi  # type: ignore[import-not-found]
        import constants as _c_mod  # type: ignore[import-not-found]
        import constants3d as _c3d_mod  # type: ignore[import-not-found]
    except Exception as exc:
        raise BuildError(f"Ошибка импорта ksapi/constants из {kompas_bin}: {exc}") from exc
    finally:
        os.chdir(prev_cwd)

    c = getattr(_c_mod, "constants", _c_mod)
    c3d = getattr(_c3d_mod, "constants3d", None) or getattr(_c3d_mod, "constants", _c3d_mod)
    return ksapi, c, c3d


def connect(mock: bool | None = None) -> KompasContext:
    """
    Подключается к запущенному КОМПАС-3D v25 через ksapi.py
    либо возвращает MOCK-контекст при mock=True / KOMPAS_MOCK=1.
    """
    use_mock = (os.environ.get("KOMPAS_MOCK") == "1") if mock is None else mock
    if use_mock:
        return KompasContext(is_mock=True)

    ksapi, c, c3d = _load_ksapi()
    app = ksapi.GetKompas()
    if app is None:
        raise BuildError(
            "Не удалось подключиться к КОМПАС-3D v25. "
            "Запустите приложение (на Linux напрямую: /opt/ascon/kompas3d-v25/Bin/kStudy)."
        )
    return KompasContext(is_mock=False, app=app, ksapi=ksapi, c=c, c3d=c3d)


def create_part(ctx: KompasContext, visible: bool = True) -> PartHandle:
    if ctx.is_mock:
        return PartHandle(doc=None, doc3d=None, part=None)

    docs = ctx.app.GetDocuments()
    doc = docs.Add(ctx.c.ksDocumentPart, visible)
    if doc is None:
        raise BuildError("КОМПАС-3D не создал документ детали")
    doc3d = ctx.ksapi.IKompasDocument3D(doc)
    part = doc3d.GetTopPart()
    if part is None:
        raise BuildError("Не удалось получить корневую деталь (TopPart)")
    return PartHandle(doc=doc, doc3d=doc3d, part=part)


def close_document(ctx: KompasContext, doc: Any) -> None:
    if ctx.is_mock or doc is None:
        return
    do_not_save = getattr(ctx.c, "kdDoNotSaveChanges", 1)
    doc.Close(do_not_save)


def save_document(ctx: KompasContext, doc: Any, out_path: str | Path) -> Path:
    abs_path = Path(out_path).resolve()
    abs_path.parent.mkdir(parents=True, exist_ok=True)

    if ctx.is_mock:
        return abs_path

    # Не закрываем чужие документы и не перезаписываем результаты.
    docs = ctx.app.GetDocuments()
    existing = docs.GetItemByFilePath(str(abs_path))
    if existing is not None or abs_path.exists():
        raise BuildError(f"Укажите новый путь для сохранения: {abs_path}")

    if not doc.SaveAs(str(abs_path)):
        raise BuildError(
            f"Не удалось сохранить документ в {abs_path}. "
            "Проверьте права доступа и состояние открытых вкладок КОМПАС-3D."
        )
    close_document(ctx, doc)
    return abs_path


def _open_part_document(ctx: KompasContext, abs_path: Path, read_only: bool) -> tuple[Any, bool]:
    docs = ctx.app.GetDocuments()
    existing = docs.GetItemByFilePath(str(abs_path))
    if existing is not None:
        return existing, False

    doc = docs.Open(str(abs_path), False, read_only)
    if doc is None:
        raise BuildError(f"Не удалось открыть документ детали: {abs_path}")
    return doc, True


def get_part_variables(ctx: KompasContext, part_path: str | Path) -> dict[str, float]:
    abs_path = Path(part_path).resolve()
    if not abs_path.is_file():
        raise BuildError(f"Файл детали не найден: {abs_path}")

    if ctx.is_mock:
        data = json.loads(abs_path.read_text(encoding="utf-8"))
        return {k: float(v) for k, v in data.get("variables", {}).items()}

    doc, opened_here = _open_part_document(ctx, abs_path, read_only=True)
    try:
        doc3d = ctx.ksapi.IKompasDocument3D(doc)
        part = doc3d.GetTopPart()
        feat = ctx.ksapi.IFeature(part)
        variables = feat.GetVariables(True, False) or []
        return {var.GetName(): float(var.GetValue()) for var in variables}
    finally:
        if opened_here:
            close_document(ctx, doc)


def set_part_variable_and_rebuild(
    ctx: KompasContext,
    part_path: str | Path,
    name: str,
    value: float,
) -> None:
    abs_path = Path(part_path).resolve()
    if not abs_path.is_file():
        raise BuildError(f"Файл детали не найден: {abs_path}")

    if name != "length":
        raise BuildError("Для изменения сечения или траектории создайте новую деталь по Profile и Beam")
    if type(value) not in (int,float) or not math.isfinite(value) or value <= 0:
        raise BuildError("Длина должна быть положительным конечным числом")
    if ctx.is_mock:
        data = json.loads(abs_path.read_text(encoding="utf-8"))
        variables = data.setdefault("variables", {})
        if name not in variables:
            raise BuildError(f"В MOCK-детали отсутствует переменная {name!r}")
        variables[name] = float(value)
        abs_path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        return

    doc, opened_here = _open_part_document(ctx, abs_path, read_only=False)
    if not opened_here:
        raise BuildError("Закройте редактируемую копию перед изменением длины")
    try:
        doc3d = ctx.ksapi.IKompasDocument3D(doc)
        part = doc3d.GetTopPart()
        feat = ctx.ksapi.IFeature(part)
        var = feat.GetVariableByName(True, False, name)
        if var is None:
            for item in feat.GetVariables(True, False) or []:
                if item.GetName() == name:
                    var = item
                    break
        if var is None:
            raise BuildError(f"В детали {abs_path.name} не найдена внешняя переменная {name!r}")

        var.SetValue(float(value))
        part.RebuildModel(True)
        doc3d.RebuildDocument()
        bounds = _body_bounds(ctx,part)
        if not math.isclose(bounds[5]-bounds[2], value, rel_tol=0, abs_tol=0.001):
            raise BuildError("После перестроения длина тела не соответствует переменной length")
        if not doc.Save():
            raise BuildError(f"Не удалось сохранить перестроенную деталь: {abs_path}")
    finally:
        if opened_here:
            close_document(ctx, doc)


def _body_bounds(ctx, part):
    bodies = ctx.ksapi.IFeature(part).GetResultBodies()
    if not bodies or len(bodies) != 1 or not bodies[0].IsSolid():
        raise BuildError("Ожидалось одно твёрдое тело")
    ok, *bounds = bodies[0].GetGabarit(0.,0.,0.,0.,0.,0.)
    if not ok or len(bounds) != 6 or not all(math.isfinite(x) for x in bounds):
        raise BuildError("Ошибка измерения тела")
    return tuple(bounds)


def get_part_gabarit(ctx: KompasContext, part_path: str | Path) -> tuple[float, float, float, float, float, float]:
    """Возвращает 3D-габарит (x1, y1, z1, x2, y2, z2) детали в мм."""
    abs_path = Path(part_path).resolve()
    if not abs_path.is_file():
        raise BuildError(f"Файл детали не найден: {abs_path}")

    if ctx.is_mock:
        data = json.loads(abs_path.read_text(encoding="utf-8"))
        v = data.get("variables", {})
        w = float(v.get("width", 0.0))
        h = float(v.get("height", 0.0))
        length = float(v.get("length", v.get("span", 0.0)))
        return (-w / 2.0, -h / 2.0, 0.0, w / 2.0, h / 2.0, length)

    doc, opened_here = _open_part_document(ctx, abs_path, read_only=True)
    try:
        doc3d = ctx.ksapi.IKompasDocument3D(doc)
        part = doc3d.GetTopPart()
        return _body_bounds(ctx, part)
    finally:
        if opened_here:
            close_document(ctx, doc)