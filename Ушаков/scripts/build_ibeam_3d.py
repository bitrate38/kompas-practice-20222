import shutil
from dataclasses import replace
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.kompas_api import (
    connect,
    get_part_gabarit,
    get_part_variables,
    set_part_variable_and_rebuild,
)
from src.models import Beam, Profile
from src.part_builder import build_line_template, build_spline_part


def _fmt_gabarit(g: tuple[float, float, float, float, float, float]) -> str:
    x1, y1, z1, x2, y2, z2 = g
    return (
        f"X:[{x1:.2f}..{x2:.2f}] ({x2 - x1:.2f}), "
        f"Y:[{y1:.2f}..{y2:.2f}] ({y2 - y1:.2f}), "
        f"Z:[{z1:.2f}..{z2:.2f}] ({z2 - z1:.2f})"
    )


def main() -> None:
    profile = Profile(
        id="ibeam_100x200",
        kind="ibeam",
        width_mm=100.0,
        height_mm=200.0,
        thickness_mm=8.0,
        web_thickness_mm=5.0,
    )


    ctx = connect()
    out_dir = ROOT.parent / "Модели" / ("Имитация" if ctx.is_mock else "Повторы") / datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    out_dir.mkdir(parents=True)
    mode = "MOCK" if ctx.is_mock else "KOMPAS-3D v25"
    print(f"Режим работы: {mode}")

    # 1. Прямая двутавровая балка (шаблон 1000 мм)
    line_path = out_dir / "ibeam_100x200__line.m3d"
    res_line = build_line_template(ctx, profile, line_path, length_mm=1000.0)
    print(f"Прямая балка сохранена: {res_line.path}")
    print("Переменные:", get_part_variables(ctx, res_line.path))
    print("Габарит (L=1000):", _fmt_gabarit(get_part_gabarit(ctx, res_line.path)))

    # 2. Проверка параметризации: копия с изменением length -> 725 мм
    test_copy = out_dir / "ibeam_100x200__line_L725.m3d"
    shutil.copy2(res_line.path, test_copy)
    set_part_variable_and_rebuild(ctx, test_copy, "length", 725.0)
    g_after = get_part_gabarit(ctx, test_copy)
    print(f"Копия после length=725: {test_copy}")
    print("Переменные:", get_part_variables(ctx, test_copy))
    print("Габарит (L=725):", _fmt_gabarit(g_after))

    # Контрольный вариант с новым сечением, без изменения исходного шаблона.
    wider = replace(profile, id="ibeam_120x200", width_mm=120.0)
    result = build_line_template(ctx, wider, out_dir / "ibeam_120x200__line.m3d")
    print("Контроль ширины:", _fmt_gabarit(get_part_gabarit(ctx, result.path)))

    # 3. Сплайновая двутавровая балка S1
    spline_beam = Beam(
        id="S1",
        profile_id=profile.id,
        kind="spline",
        points=(
            (1000.0, 0.0, 800.0),
            (1500.0, 100.0, 1000.0),
            (2000.0, 0.0, 800.0),
        ),
    )
    spline_path = out_dir / "ibeam_100x200__spline__S1.m3d"
    res_spline = build_spline_part(ctx, profile, spline_beam, spline_path)
    print(f"Сплайновая балка сохранена: {res_spline.path}")
    print("Переменные:", get_part_variables(ctx, res_spline.path))
    print("Габарит (S1):", _fmt_gabarit(get_part_gabarit(ctx, res_spline.path)))


if __name__ == "__main__":
    main()