"""Пластина с четырьмя сквозными отверстиями. КОМПАС-3D v25, SDK API7."""
import argparse
import json
import math
import os
import sys
from datetime import datetime
from pathlib import Path


def make_spec(width=100., height=60., thickness=5., hole_diameter=6., hole_margin=12.):
    for value in (width, height, thickness, hole_diameter, hole_margin):
        if type(value) not in (int, float) or not math.isfinite(value) or value <= 0:
            raise ValueError("Размеры должны быть положительными конечными числами")
    if hole_margin <= hole_diameter / 2:
        raise ValueError("Отверстие касается края или выходит за контур")
    if 2 * hole_margin + hole_diameter >= min(width, height):
        raise ValueError("Соседние отверстия касаются или пересекаются")
    x, y = width / 2, height / 2
    a, b = x - hole_margin, y - hole_margin
    blank = width * height
    area = blank - 4 * math.pi * (hole_diameter / 2)**2
    return dict(width_mm=width, height_mm=height, thickness_mm=thickness,
                hole_diameter_mm=hole_diameter, hole_margin_mm=hole_margin,
                contour_mm=[(-x,-y), (x,-y), (x,y), (-x,y), (-x,-y)],
                hole_centers_mm=[(-a,-b), (a,-b), (a,b), (-a,b)],
                blank_area_mm2=blank, blank_volume_mm3=blank * thickness,
                area_mm2=area, volume_mm3=area * thickness)


def require(ok, action):
    if not ok:
        raise RuntimeError("Не удалось " + action)
    return ok


def geometry(api, c, doc, spec):
    view = doc.GetViewsAndLayersManager().GetViews().GetActiveView()
    container = api.IDrawingContainer(view)
    lines, circles = container.GetLineSegments(), container.GetCircles()
    points = spec["contour_mm"]
    for (x1,y1), (x2,y2) in zip(points, points[1:]):
        line = lines.Add()
        line.SetX1(x1)
        line.SetY1(y1)
        line.SetX2(x2)
        line.SetY2(y2)
        line.SetStyle(c.ksCSNormal)
        require(line.Update(), "создать сторону пластины")
        check([line.GetX1(), line.GetY1(), line.GetX2(), line.GetY2()], [x1,y1,x2,y2])
    radius = spec["hole_diameter_mm"] / 2
    for x,y in spec["hole_centers_mm"]:
        circle = circles.Add()
        circle.SetXc(x)
        circle.SetYc(y)
        circle.SetRadius(radius)
        circle.SetStyle(c.ksCSNormal)
        require(circle.Update(), "создать окружность")
        check([circle.GetXc(),circle.GetYc(),circle.GetRadius()], [x,y,radius])
    require(lines.GetCount() == circles.GetCount() == 4, "подтвердить 4 стороны и 4 окружности")


def check(actual, target):
    if len(actual) != len(target) or any(not math.isclose(x,y,abs_tol=0.001,rel_tol=0)
                                         for x,y in zip(actual,target)):
        raise ValueError(f"Измерено {actual}, ожидалось {target} мм")


def build_body(api, c, c3, doc, spec):
    part = doc.GetTopPart()
    model = part.GetModelContainer()
    sketch = model.GetSketchs().Add()
    sketch.SetName("Пластина с четырьмя отверстиями")
    sketch.SetPlane(part.GetDefaultObject(c3.o3d_planeXOY))
    require(sketch.Update(), "создать эскиз на XOY")
    editor = require(sketch.BeginEdit(False), "открыть эскиз")
    try:
        geometry(api, c, editor, spec)
    finally:
        require(sketch.EndEdit(), "завершить эскиз")
    # Четыре внутренних контура исключаются из выдавливаемой области.
    op = model.GetExtrusions().Add(c3.o3d_bossExtrusion)
    op.SetName("Выдавливание пластины")
    op.SetProfiles([sketch])
    op.SetDirection(c3.dtNormal)
    op.SetExtrusionType(True, c3.etBlind)
    op.SetDepth(True, spec["thickness_mm"])
    require(op.Update(), "выдавить профиль")
    doc.RebuildDocument()
    feature = api.IFeature(op)
    bodies = feature.GetResultBodies()
    require(len(bodies) == 1 and bodies[0].IsSolid(), "подтвердить одно твёрдое тело")
    box = bodies[0].GetGabarit(0.,0.,0.,0.,0.,0.)
    require(box[0], "измерить тело")
    sizes = [abs(box[k+3]-box[k]) for k in (1,2,3)]
    check(sizes, [spec["width_mm"],spec["height_mm"],spec["thickness_mm"]])
    faces = [api.IFace(obj) for obj in feature.GetModelObjects([c3.o3d_face])]
    radii = [abs(f.GetRadius()) for f in faces if f and f.IsCylinder()]
    check(radii, [spec["hole_diameter_mm"]/2]*4)
    return dict(measured_dimensions_mm=sizes, measured_radii_mm=radii, solid_bodies=1)


def connect(folder):
    if not folder:
        import winreg
        key = r"CLSID\{8C3719B5-0DF2-4C12-9CA8-3AF4827A3BBB}\LocalServer32"
        with winreg.OpenKey(winreg.HKEY_CLASSES_ROOT,key) as entry:
            folder = Path(winreg.QueryValueEx(entry,"")[0].strip('"')).parent
    folder = Path(folder).resolve()
    require((folder/"ksapi.py").is_file(), "найти SDK. Укажите --kompas-bin")
    handle = os.add_dll_directory(str(folder))
    sys.path.insert(0,str(folder))
    import ksapi
    from constants import constants
    from constants3d import constants as c3
    return ksapi, constants, c3, handle


def build(spec, out, folder=None):
    api,c,c3,handle = connect(folder)
    with handle:
        app = require(api.GetKompas(), "подключиться. Откройте КОМПАС-3D v25")
        docs = app.GetDocuments()
        report = dict(application=app.GetApplicationName(True), parameters=spec)
        print(report["application"], flush=True)
        out = Path(out).resolve()
        out.mkdir(parents=True,exist_ok=True)
        if any((out/name).exists() for name in ("plate.frw","plate.m3d","verification.json")):
            raise FileExistsError("Укажите новую папку --out, файлы уже существуют")
        for kind,name in [(c.ksDocumentFragment,"plate.frw"),(c.ksDocumentPart,"plate.m3d")]:
            raw = require(docs.AddWithDefaultSettings(kind,True), "создать " + name)
            try:
                if kind == c.ksDocumentFragment:
                    doc = api.IKompasDocument2D(raw)
                    geometry(api,c,doc,spec)
                    report["fragment"] = dict(lines=4,circles=4)
                else:
                    doc = api.IKompasDocument3D(raw)
                    report.update(build_body(api,c,c3,doc,spec))
                path = out/name
                require(doc.SaveAs(str(path)) and path.stat().st_size, "сохранить " + name)
                print("Сохранено:",name,flush=True)
            finally:
                raw.Close(c.kdDoNotSaveChanges)
        (out/"verification.json").write_text(json.dumps(report,indent=2,ensure_ascii=False),encoding="utf-8")
        print("Габариты, мм:",report["measured_dimensions_mm"])
        print("Радиусы отверстий, мм:",report["measured_radii_mm"])
        print("Папка:",out)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    for name,value in [("width",100),("height",60),("thickness",5),("hole-diameter",6),("hole-margin",12)]:
        parser.add_argument("--"+name,type=float,default=float(value))
    parser.add_argument("--kompas",action="store_true")
    parser.add_argument("--kompas-bin",type=Path)
    parser.add_argument("--out",type=Path)
    args = parser.parse_args(argv)
    try:
        spec = make_spec(args.width,args.height,args.thickness,args.hole_diameter,args.hole_margin)
        print("Объём заготовки, мм³: %.2f" % spec["blank_volume_mm3"])
        print("Объём детали, мм³: %.2f" % spec["volume_mm3"])
        if args.kompas:
            out = args.out or Path(__file__).resolve().parents[1]/"Повторы"/datetime.now().strftime("%Y%m%d_%H%M%S_%f")
            build(spec,out,args.kompas_bin)
        else:
            print(json.dumps(spec,indent=2))
    except Exception as exc:
        print("Ошибка:",exc,file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
