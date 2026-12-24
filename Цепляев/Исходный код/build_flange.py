"""Построение фланца с четырьмя крепёжными отверстиями в КОМПАС-3D v25 (API7)."""

import argparse
import json
import math
import os
import sys
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path


@dataclass(frozen=True)
class Flange:
    outer_diameter: float = 100.0
    bore_diameter: float = 40.0
    bolt_circle_diameter: float = 70.0
    hole_diameter: float = 10.0
    thickness: float = 12.0

    def __post_init__(self):
        if not all(math.isfinite(value) and value > 0 for value in asdict(self).values()):
            raise ValueError("Все размеры должны быть конечными и положительными.")
        radius = self.bolt_circle_diameter / 2
        hole_radius = self.hole_diameter / 2
        if radius - hole_radius <= self.bore_diameter / 2:
            raise ValueError("Крепёжные отверстия пересекают центральное отверстие.")
        if radius + hole_radius >= self.outer_diameter / 2:
            raise ValueError("Крепёжные отверстия выходят за внешний контур.")
        if math.sqrt(2) * radius <= self.hole_diameter:
            raise ValueError("Соседние крепёжные отверстия пересекаются.")

    def hole_centers(self):
        radius = self.bolt_circle_diameter / 2
        return [(radius, 0.0), (0.0, radius), (-radius, 0.0), (0.0, -radius)]

    def circles(self):
        return [(0.0, 0.0, self.outer_diameter / 2),
                (0.0, 0.0, self.bore_diameter / 2)] + [
            (x, y, self.hole_diameter / 2) for x, y in self.hole_centers()
        ]

    @property
    def area(self):
        return math.pi / 4 * (self.outer_diameter ** 2 - self.bore_diameter ** 2
                              - 4 * self.hole_diameter ** 2)

    @property
    def volume(self):
        return self.area * self.thickness


def load_sdk(bin_path):
    """Загружает штатный Python-интерфейс из установленного КОМПАС-3D."""
    if bin_path is None:
        import winreg

        key_path = r"CLSID\{8C3719B5-0DF2-4C12-9CA8-3AF4827A3BBB}\LocalServer32"
        with winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, key_path) as key:
            executable, _ = winreg.QueryValueEx(key, "")
        bin_path = Path(executable.strip().strip('"')).parent
    bin_path = Path(bin_path).resolve()
    if not (bin_path / "ksapi.py").is_file():
        raise RuntimeError(f"SDK не найден в {bin_path}")
    dll_directory = os.add_dll_directory(str(bin_path))
    sys.path.insert(0, str(bin_path))
    import ksapi
    from constants import constants
    from constants3d import constants as constants3d

    return ksapi, constants, constants3d, dll_directory


def require(result, operation):
    if not result:
        raise RuntimeError(f"КОМПАС-3D: не удалось {operation}.")
    return result


def drawing_container(api, document):
    manager = require(document.GetViewsAndLayersManager(), "получить менеджер видов")
    views = require(manager.GetViews(), "получить коллекцию видов")
    view = require(views.GetActiveView(), "получить активный вид")
    return require(api.IDrawingContainer(view), "получить контейнер геометрии")


def add_circle(collection, x, y, radius, style):
    circle = require(collection.Add(), "создать окружность")
    circle.SetXc(x)
    circle.SetYc(y)
    circle.SetRadius(radius)
    circle.SetStyle(style)
    require(circle.Update(), "сохранить окружность")
    actual = (circle.GetXc(), circle.GetYc(), circle.GetRadius())
    if not all(math.isclose(a, b, abs_tol=0.01) for a, b in zip(actual, (x, y, radius))):
        raise RuntimeError(f"Полученная окружность {actual} отличается от заданной.")


def draw_flange(api, constants, document, flange, show_axes=False):
    container = drawing_container(api, document)
    circles = require(container.GetCircles(), "получить коллекцию окружностей")
    for x, y, radius in flange.circles():
        add_circle(circles, x, y, radius, constants.ksCSNormal)
    if show_axes:
        # Делительная окружность и осевые линии нужны только на 2D-фрагменте.
        add_circle(circles, 0.0, 0.0, flange.bolt_circle_diameter / 2, constants.ksCSAxial)
        lines = require(container.GetLineSegments(), "получить коллекцию отрезков")
        limit = flange.outer_diameter / 2 + 5.0
        for x1, y1, x2, y2 in [(-limit, 0.0, limit, 0.0), (0.0, -limit, 0.0, limit)]:
            axis = require(lines.Add(), "создать осевую линию")
            axis.SetX1(x1)
            axis.SetY1(y1)
            axis.SetX2(x2)
            axis.SetY2(y2)
            axis.SetStyle(constants.ksCSAxial)
            require(axis.Update(), "сохранить осевую линию")
    expected = 7 if show_axes else 6
    if circles.GetCount() != expected:
        raise RuntimeError(f"Ожидалось {expected} окружностей.")


def save_document(document, path):
    require(document.SaveAs(str(path)), f"сохранить {path.name}")
    if not path.is_file() or path.stat().st_size == 0:
        raise RuntimeError(f"Не удалось записать файл {path}.")


def build_fragment(api, constants, documents, flange, path):
    source = require(documents.AddWithDefaultSettings(constants.ksDocumentFragment, True),
                     "создать фрагмент")
    fragment = require(api.IKompasDocument2D(source), "получить интерфейс фрагмента")
    draw_flange(api, constants, fragment, flange, show_axes=True)
    save_document(fragment, path)
    print(f"2D-фрагмент: {path.name}, 6 контуров и делительная окружность", flush=True)


def build_part(api, constants, c3d, documents, flange, path):
    source = require(documents.AddWithDefaultSettings(constants.ksDocumentPart, True),
                     "создать деталь")
    document = require(api.IKompasDocument3D(source), "получить интерфейс детали")
    part = require(document.GetTopPart(), "получить деталь")
    model = require(part.GetModelContainer(), "получить контейнер модели")
    plane = require(part.GetDefaultObject(c3d.o3d_planeXOY), "получить плоскость XOY")
    sketch = require(model.GetSketchs().Add(), "создать эскиз")
    sketch.SetName("Контур фланца и пять отверстий")
    sketch.SetPlane(plane)
    require(sketch.Update(), "сохранить эскиз")
    sketch_document = require(sketch.BeginEdit(False), "открыть эскиз")
    try:
        draw_flange(api, constants, sketch_document, flange)
    finally:
        require(sketch.EndEdit(), "завершить редактирование эскиза")

    # Внутренние замкнутые окружности образуют сквозные отверстия при выдавливании.
    operation = require(model.GetExtrusions().Add(c3d.o3d_bossExtrusion),
                        "создать операцию выдавливания")
    operation.SetName("Выдавливание фланца")
    operation.SetProfiles([sketch])
    operation.SetDirection(c3d.dtNormal)
    operation.SetExtrusionType(True, c3d.etBlind)
    operation.SetDepth(True, flange.thickness)
    require(operation.Update(), "построить фланец")
    document.RebuildDocument()

    bounds = part.GetGabarit(False, False, 0, 0, 0, 0, 0, 0)
    require(bounds[0], "получить габариты фланца")
    dimensions = [abs(bounds[i + 3] - bounds[i]) for i in range(1, 4)]
    expected = (flange.outer_diameter, flange.outer_diameter, flange.thickness)
    if not all(math.isclose(a, b, abs_tol=0.01) for a, b in zip(dimensions, expected)):
        raise RuntimeError(f"Габариты {dimensions} не совпадают с {expected}.")

    feature = require(api.IFeature(operation), "получить построенную операцию")
    bodies = feature.GetResultBodies()
    if len(bodies) != 1 or not bodies[0].IsSolid():
        raise RuntimeError("Ожидалось одно твёрдое тело.")
    # Проверяем радиусы всех цилиндрических поверхностей тела, включая отверстия.
    faces = feature.GetModelObjects([c3d.o3d_face])
    radii = []
    for face_object in faces:
        face = api.IFace(face_object)
        if face and face.IsCylinder():
            radii.append(abs(face.GetRadius()))
    radii.sort()
    expected_radii = sorted([flange.outer_diameter / 2, flange.bore_diameter / 2]
                            + [flange.hole_diameter / 2] * 4)
    if len(radii) != len(expected_radii) or not all(
        math.isclose(a, b, abs_tol=0.01) for a, b in zip(radii, expected_radii)
    ):
        raise RuntimeError(f"Цилиндрические поверхности: {radii}, ожидалось {expected_radii}.")
    save_document(document, path)
    print(f"3D-деталь: {path.name}; габариты {dimensions}; радиусы {radii}", flush=True)
    return dimensions, radii


def build_assembly(api, constants, documents, flange, part_path, path):
    source = require(documents.AddWithDefaultSettings(constants.ksDocumentAssembly, True),
                     "создать сборку")
    document = require(api.IKompasDocument3D(source), "получить интерфейс сборки")
    parts = require(document.GetTopPart().GetParts(), "получить коллекцию компонентов")
    positions = [0.0, flange.thickness + 25.0]
    for index, z in enumerate(positions):
        component = require(parts.AddFromFile(str(part_path), True, True),
                            f"вставить экземпляр {index + 1}")
        if index:
            component.SetFixed(False)
            placement = require(component.GetPlacement(), "получить размещение компонента")
            placement.SetOrigin(0.0, 0.0, z)
            component.UpdatePlacement(True)
        origin = component.GetPlacement().GetOrigin(0.0, 0.0, 0.0)
        require(origin[0], "получить координаты компонента")
        if not all(math.isclose(a, b, abs_tol=0.01) for a, b in zip(origin[1:], (0.0, 0.0, z))):
            raise RuntimeError(f"Неверное размещение: {origin[1:]}")
    document.RebuildDocument()
    if parts.GetCount() != 2:
        raise RuntimeError("В сборке должно быть два компонента.")
    save_document(document, path)
    print(f"3D-сборка: {path.name}; начала по Z {positions} мм", flush=True)
    return positions


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--outer-diameter", type=float, default=100.0)
    parser.add_argument("--bore-diameter", type=float, default=40.0)
    parser.add_argument("--bolt-circle-diameter", type=float, default=70.0)
    parser.add_argument("--hole-diameter", type=float, default=10.0)
    parser.add_argument("--thickness", type=float, default=12.0)
    parser.add_argument("--kompas-bin", type=Path, help="каталог Bin КОМПАС-3D")
    parser.add_argument("--output", type=Path, default=Path(__file__).resolve().parents[1] / "Модели" / "Повторы")
    parser.add_argument("--check", action="store_true", help="проверить размеры и расчёты без КОМПАС-3D")
    args = parser.parse_args()
    try:
        flange = Flange(args.outer_diameter, args.bore_diameter, args.bolt_circle_diameter,
                        args.hole_diameter, args.thickness)
        print(f"Площадь сечения: {flange.area:.2f} мм^2; объём: {flange.volume:.2f} мм^3", flush=True)
        if args.check:
            return 0
        api, constants, c3d, dll_directory = load_sdk(args.kompas_bin)
        try:
            app = require(api.GetKompas(), "подключиться к программе. Откройте КОМПАС-3D")
            documents = require(app.GetDocuments(), "получить коллекцию документов")
            application_name = app.GetApplicationName(True)
            print(f"Подключение: {application_name}", flush=True)
            out = args.output.resolve() / datetime.now().strftime("%Y%m%d_%H%M%S_%f")
            out.mkdir(parents=True)
            build_fragment(api, constants, documents, flange, out / "flange_section.frw")
            dimensions, radii = build_part(api, constants, c3d, documents, flange, out / "flange.m3d")
            positions = build_assembly(api, constants, documents, flange, out / "flange.m3d", out / "flange_assembly.a3d")
            record = {
                "configured_dimensions_mm": asdict(flange),
                "hole_centers_mm": flange.hole_centers(),
                "measured_dimensions_mm": dimensions,
                "measured_cylindrical_radii_mm": radii,
                "section_area_mm2": flange.area,
                "calculated_volume_mm3": flange.volume,
                "assembly_z_positions_mm": positions,
                "application": application_name,
            }
            (out / "verification.json").write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
            print(f"Результаты: {out}", flush=True)
        finally:
            dll_directory.close()
        return 0
    except Exception as error:
        print(f"Ошибка: {error}", file=sys.stderr, flush=True)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
