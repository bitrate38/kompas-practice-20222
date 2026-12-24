import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.kompas_api import connect
from src.models import Profile
from src.part_builder import build_section_2d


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
    mode = "MOCK" if ctx.is_mock else "KOMPAS-3D v25"
    print(f"Режим работы: {mode}")

    out_frw = build_section_2d(ctx, profile, ROOT / "output" / "ibeam_100x200.frw", doc_kind="fragment")
    out_cdw = build_section_2d(ctx, profile, ROOT / "output" / "ibeam_100x200.cdw", doc_kind="drawing")
    print(f"Фрагмент сохранён: {out_frw}")
    print(f"Чертёж сохранён:   {out_cdw}")


if __name__ == "__main__":
    main()