"""Проверка сохранённых моделей по габаритам твёрдого тела."""
from pathlib import Path
import math
import sys
import json

root = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root))
from src.kompas_api import connect, get_part_gabarit, get_part_variables


def main():
    ctx = connect(mock=False)
    report = {"application":ctx.app.GetApplicationName(True),"models":{}}
    for path in sorted((root.parent/"Модели").glob("*.m3d")):
        values = get_part_variables(ctx,path)
        bounds = get_part_gabarit(ctx,path)
        if "length" in values:
            actual = [bounds[i+3]-bounds[i] for i in range(3)]
            expected = [values["width"],values["height"],values["length"]]
            if not all(math.isclose(x,y,abs_tol=0.001,rel_tol=0) for x,y in zip(actual,expected)):
                raise ValueError(f"{path.name}: {actual} вместо {expected}")
        report["models"][path.name] = {"variables":values,"body_bounds_mm":bounds}
    if len(report["models"]) != 4:
        raise ValueError("Ожидалось четыре модели в папке «Модели»")
    print(json.dumps(report,ensure_ascii=False,indent=2))


if __name__ == "__main__":
    main()
