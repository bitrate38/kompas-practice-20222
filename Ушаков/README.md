# Персональная технологическая практика: КОМПАС-3D SDK (Ушаков А.)

Автоматизация построения 2D-чертежа/фрагмента и параметризованных 3D-деталей (прямая и сплайновая двутавровая балка) на Python через кроссплатформенный KsAPI КОМПАС-3D v25.

## Структура

- `src/` — модули контракта, геометрии, подключения к КОМПАС-3D v25 (`kompas_api.py`) и построения деталей (`part_builder.py`).
- `scripts/` — исполняемые скрипты генерации 2D и 3D файлов двутавровой балки.
- `tests/` — автотесты контракта в режиме имитации (`KOMPAS_MOCK=1`).
- `docs/API_AND_INTEGRATION.md` — документация API и предлагаемый контракт интеграции с проектом команды.
- `output/` — сгенерированные файлы `.frw`, `.cdw`, `.m3d`.
- `screenshots/` — скриншоты результатов для отчёта.
- `report/` — индивидуальный отчёт.

## Запуск

### Проверка без КОМПАС-3D (режим MOCK)
```bash
python3 -m unittest discover -s tests -v
KOMPAS_MOCK=1 python3 scripts/build_ibeam_2d.py
KOMPAS_MOCK=1 python3 scripts/build_ibeam_3d.py
```

### Запуск с КОМПАС-3D v25

Запустить КОМПАС-3D v25: (на Linux напрямую через исполняемый файл, не через симлинк):
```sh
/opt/ascon/kompas3d-v25/Bin/kStudy &
```
на Windows обычным способом.
    При нестандартном пути к папке Bin задать переменную KOMPAS_BIN.
```
python3 scripts/build_ibeam_2d.py
python3 scripts/build_ibeam_3d.py
```

Code
src/__init__.py
Python

src/errors.py
Python

class ProjectError(Exception):
    """Базовое исключение проекта."""


class DataError(ProjectError):
    """Некорректные или вырожденные входные/геометрические данные."""


class BuildError(ProjectError):
    """Ошибка подключения к КОМПАС-3D, построения модели или сохранения."""

src/models.py
Python
src/geometry.py
Python
src/kompas_api.py
Python
src/part_builder.py
Python
scripts/build_ibeam_2d.py
Python
scripts/build_ibeam_3d.py
Python
tests/test_part_builder_mock.py
Python
Порядок проверки после создания файлов

    python3 -m unittest discover -s tests -v — проверка логики без КОМПАС.

    Запустить /opt/ascon/kompas3d-v25/Bin/kStudy &.

    python3 scripts/build_ibeam_2d.py — проверка 2D-фрагмента и чертежа с размерами.

    python3 scripts/build_ibeam_3d.py — проверка прямой балки, перестроения length=725 и сплайновой балки S1.

Если на реальном запуске КОМПАС выдаст ошибку на каком-то шаге (например, на привязке переменной глубины выдавливания или на IPlane3DPerpendicularByEdge.SetEdge(spline)), скинь полный трейсбек — точечно поправим именно этот вызов.
