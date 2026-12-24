"""Сплошная прямоугольная балка. Без --kompas достаточно стандартной библиотеки."""
import argparse
import json
import math
from pathlib import Path
import sys


def dimensions(width=80., height=40., length=1000.):
    for x in (width, height, length):
        if type(x) not in (int, float) or not 1e-6 <= x <= 1e7 or not math.isfinite(x):
            raise ValueError('размеры в мм должны лежать в диапазоне от 0.000001 до 10000000')
    a, b = width/2, height/2
    contour = [(-a, -b), (a, -b), (a, b), (-a, b), (-a, -b)]
    return dict(width_mm=width, height_mm=height, length_mm=length,
                contour_mm=contour, area_mm2=width*height, volume_mm3=width*height*length)


def require(ok, stage):
    if not ok:
        raise RuntimeError(f'КОМПАС не выполнил операцию «{stage}»')


def draw(doc, contour):
    for p, q in zip(contour, contour[1:]):
        require(doc.ksLineSeg(*p, *q, 1), 'отрезок сечения')


def connect():
    import pythoncom
    from win32com.client import gencache
    def load(guid):
        return gencache.EnsureModule('{' + guid + '}', 0, 1, 0)
    c = load('75C9F5D0-B5B8-4526-8681-9903C567D2ED').constants
    c3 = load('2CAF168C-7961-4B90-9DA2-701419BEEFE3').constants
    api = load('0422828C-F174-495E-AC5D-D31014DBBE87')
    progid = 'Kompas.Application.5'
    try:
        raw = pythoncom.connect(progid)
    except pythoncom.com_error:
        raw = pythoncom.CoCreateInstance(pythoncom.MakeIID(progid), None,
                                         pythoncom.CLSCTX_LOCAL_SERVER, pythoncom.IID_IDispatch)
    app = api.KompasObject(raw)
    app.Visible = True
    return app, api, c, c3


def body_sizes(api, part):
    """Вычислить размеры по границам тела. Ожидается обёртка makepy для API5."""
    body = api.ksBody(part.GetMainBody())
    try:
        box = body.GetGabarit()
    except TypeError:
        box = body.GetGabarit(0., 0., 0., 0., 0., 0.)
    if not isinstance(box, (list, tuple)) or len(box) != 7:
        raise RuntimeError('неизвестный формат ответа GetGabarit')
    ok, *coords = box
    require(ok, 'получение границ тела')
    return tuple(abs(b-a) for a,b in zip(coords[:3], coords[3:]))


def verify_sizes(actual, spec):
    target = (spec['width_mm'], spec['height_mm'], spec['length_mm'])
    if len(actual) != 3 or not all(math.isclose(a,b,abs_tol=0.001,rel_tol=0)
                                   for a,b in zip(actual, target)):
        raise ValueError(f'габариты {actual} не совпадают с заданными {target} мм')


def build(ctx, spec, folder):
    app, api, c, c3 = ctx
    folder = Path(folder).resolve()
    folder.mkdir(parents=True, exist_ok=True)
    fragment, model = folder / 'section.frw', folder / 'beam.m3d'
    if any(p.exists() for p in (fragment, model)):
        raise FileExistsError('задайте через --out новую папку для документов')
    contour = spec['contour_mm']
    params = api.ksDocumentParam(app.GetParamStruct(c.ko_DocumentParam))
    params.Init()
    params.regime = 0
    params.type = 3  # DocType API5, значение 3
    doc2 = api.ksDocument2D(app.Document2D())
    require(doc2.ksCreateDocument(params), 'создание фрагмента')
    draw(doc2, contour)
    annotate(ctx, doc2, spec)
    doc2.ksZoomPrevNextOrAll(2)
    require(doc2.ksSaveDocument(str(fragment)), 'сохранение фрагмента')

    doc3 = api.ksDocument3D(app.Document3D())
    require(doc3.Create(False, True), 'создание детали')
    part = api.ksPart(doc3.GetPart(c3.pTop_Part))
    plane = api.ksEntity(part.GetDefaultEntity(c3.o3d_planeXOY))
    sketch = api.ksEntity(part.NewEntity(c3.o3d_sketch))
    definition = api.ksSketchDefinition(sketch.GetDefinition())
    require(definition.SetPlane(plane), 'плоскость XOY')
    require(sketch.Create(), 'создание эскиза')
    editor = definition.BeginEdit()
    try:
        draw(api.ksDocument2D(editor), contour)
    finally:
        require(definition.EndEdit(), 'закрытие эскиза')

    feature = api.ksEntity(part.NewEntity(c3.o3d_baseExtrusion))
    extrusion = api.ksBaseExtrusionDefinition(feature.GetDefinition())
    require(extrusion.SetSketch(sketch), 'выбор эскиза')
    extrusion.directionType = c3.dtNormal
    require(extrusion.SetSideParam(True, c3.etBlind, spec['length_mm'], 0., False),
            'глубина выдавливания')
    require(extrusion.SetThinParam(False, c3.dtNormal, 0., 0.), 'сплошное тело')
    require(feature.Create(), 'выдавливание')
    doc3.ZoomPrevNextOrAll(2)
    require(doc3.SaveAs(str(model)), 'сохранение детали')
    for path in (fragment, model):
        require(path.is_file() and path.stat().st_size, f'проверка {path.name}')
    require(doc3.close(), 'закрытие детали')
    require(doc2.ksCloseDocument(), 'закрытие фрагмента')
    check_files(ctx, fragment, model, spec)
    return fragment, model


def annotate(ctx, doc, spec):
    app, api, c, _ = ctx
    a, b = spec['width_mm']/2, spec['height_mm']/2
    for ps, x1, y1, dx, dy in [(0, -a, b, a, 12), (1, a, -b, 12, b)]:
        dim = api.ksLDimParam(app.GetParamStruct(c.ko_LDimParam))
        src = api.ksLDimSourceParam(dim.GetSPar())
        src.x1, src.y1, src.x2, src.y2 = x1, y1, a, b
        src.ps, src.basePoint, src.dx, src.dy = ps, 1, dx, dy
        pen = api.ksDimDrawingParam(dim.GetDPar())
        pen.pl1 = pen.pl2 = False
        pen.pt1 = pen.pt2 = 1
        label = api.ksDimTextParam(dim.GetTPar())
        label.bitFlag = 1  # _AUTONOMINAL, SDK/Include/ldefin2d.h
        require(doc.ksLinDimension(dim), 'линейный размер')


def verify_edges(edges, contour):
    # Движок может поменять порядок или направление отрезков.
    expected = [sorted(pair) for pair in zip(contour, contour[1:])]
    for edge in edges:
        for i, pair in enumerate(expected):
            if all(math.dist(p, q) <= 1e-7 for p, q in zip(sorted(edge), pair)):
                expected.pop(i)
                break
        else:
            raise ValueError('лишний или неверный отрезок FRW')
    require(not expected, 'полный замкнутый контур FRW')


def check_files(ctx, fragment, model, spec):
    app, api, c, c3 = ctx
    doc = api.ksDocument2D(app.Document2D())
    require(doc.ksOpenDocument(str(fragment), False), 'открытие FRW')
    doc.ksZoomPrevNextOrAll(2)
    it = api.ksIterator(app.GetIterator())
    require(it.ksCreateIterator(c.ksDrLineSeg, 0), 'поиск отрезков')
    edges = []
    try:
        ref = it.ksMoveIterator('F')
        while ref:
            line = api.ksLineSegParam(app.GetParamStruct(c.ko_LineSegParam))
            require(doc.ksGetObjParam(ref, line, -1) == c.ksDrLineSeg, 'чтение отрезка')
            edges.append(((line.x1, line.y1), (line.x2, line.y2)))
            ref = it.ksMoveIterator('N')
    finally:
        it.ksDeleteIterator()
    verify_edges(edges, spec['contour_mm'])
    print('FRW открыт повторно. Контур замкнут, проверены 4 стороны.')
    detail = api.ksDocument3D(app.Document3D())
    require(detail.Open(str(model), False), 'открытие M3D')
    detail.ZoomPrevNextOrAll(2)
    part = api.ksPart(detail.GetPart(c3.pTop_Part))
    require(api.ksBody(part.GetMainBody()).IsSolid(), 'проверка сплошного тела')
    actual = body_sizes(api, part)
    verify_sizes(actual, spec)
    print('M3D открыт повторно. Габариты тела проверены (X, Y, Z), мм:', *actual)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--width', type=float, default=80.)
    parser.add_argument('--height', type=float, default=40.)
    parser.add_argument('--length', type=float, default=1000.)
    parser.add_argument('--kompas', action='store_true', help='создать FRW и M3D в Windows')
    parser.add_argument('--out', type=Path, default=Path('output'))
    args = parser.parse_args()
    try:
        spec = dimensions(args.width, args.height, args.length)
        if args.kompas:
            print('Прямоугольная балка, мм:', args.width, '×', args.height, '×', args.length)
            print('Расчётная площадь, мм²:', spec['area_mm2'])
            print('Расчётный объём, мм³:', spec['volume_mm3'])
        else:
            print(json.dumps(spec, indent=2))
        if args.kompas:
            if sys.platform != 'win32':
                raise RuntimeError('нужна Windows с КОМПАС-3D и pywin32')
            ctx = connect()
            print('Подключение к КОМПАС-3D API5 установлено.')
            for path in build(ctx, spec, args.out):
                print('Сохранено', path.name, '—', path.stat().st_size, 'байт')
    except Exception as exc:
        print(f'Ошибка ({type(exc).__name__}): {exc}', file=sys.stderr)
        return 2
    return 0


if __name__ == '__main__':
    sys.exit(main())
