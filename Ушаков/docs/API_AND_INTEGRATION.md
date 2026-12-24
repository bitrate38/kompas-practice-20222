# Документация API и контракт стыковки (`kompas_api.py`, `part_builder.py`)

Репозиторий содержит автономную реализацию персональной технологической практики (Ушаков А., двутавровая балка) с использованием кроссплатформенного SDK КОМПАС-3D v25 (`ksapi.py`).

Модули в `src/` спроектированы так, чтобы без переписывания переноситься в общий командный проект после согласования точек стыковки.

## 1. Подключение к КОМПАС-3D v25 (`src/kompas_api.py`)

Используется нативный Python-биндинг `ksapi.py` + `constants.py` + `constants3d.py` из папки `Bin` КОМПАС-3D v25 (работает на Linux и Windows без `pywin32`).

### Поиск папки `Bin`
Порядок проверки в `kompas_api.connect()`:
1. Переменная окружения `KOMPAS_BIN`.
2. `/opt/ascon/kompas3d-v25/Bin` (Linux).
3. `C:\Program Files\ASCON\KOMPAS-3D v25\Bin` и `C:\Program Files\ASCON\KOMPAS-3D v25 Study\Bin` (Windows).

### Особенности запуска на Linux
`ksapi.GetKompas()` ищет сокет процесса с именем `kStudy`, `kHome` или `kKompas`. Запускать необходимо напрямую `/opt/ascon/kompas3d-v25/Bin/kStudy`, а не через симлинк с другим именем.

### Публичные функции `kompas_api.py`
| Функция | Аргументы | Возвращает | Назначение |
|---|---|---|---|
| `connect(mock=None)` | `mock: bool \| None` | `KompasContext` | Подключение к КОМПАС-3D v25 или режим `MOCK` (`KOMPAS_MOCK=1`) |
| `create_part(ctx, visible=True)` | `ctx`, `visible` | `PartHandle` | Создание новой 3D-детали с привязкой к документу |
| `save_document(ctx, doc, out_path)` | `ctx`, `doc`, `out_path` | `Path` | Сохранение в новый файл и закрытие созданного документа |
| `close_document(ctx, doc)` | `ctx`, `doc` | `None` | Закрытие документа без диалога сохранения |
| `get_part_variables(ctx, part_path)` | `ctx`, `part_path` | `dict[str, float]` | Чтение внешних переменных сохранённой детали `.m3d` |
| `set_part_variable_and_rebuild(ctx, part_path, name, value)` | `ctx`, `part_path`, `name`, `value` | `None` | Изменение длины прямой балки (`length`) с проверкой габаритов тела, перестроение и сохранение |
| `get_part_gabarit(ctx, part_path)` | `ctx`, `part_path` | `tuple[float, ...]` | Чтение 3D-габарита `(x1, y1, z1, x2, y2, z2)` |

Поля `KompasContext`:
- `is_mock: bool`
- `app` — объект `IApplication`
- `ksapi` — модуль `ksapi`
- `c` — 2D/общие константы (`constants`)
- `c3d` — 3D-константы (`constants3d`)

---

## 2. Контракт данных и исключений

### Исключения (`src/errors.py`)
- `ProjectError` — базовое исключение.
- `DataError` — некорректные параметры профиля, балки или вырожденная геометрия.
- `BuildError` — сбой подключения к КОМПАС-3D, построения операции или сохранения.

### Модели (`src/models.py`)
- `Profile(id, kind, width_mm, height_mm, thickness_mm=None, web_thickness_mm=None)`
  - `kind`: `"rect" | "angle" | "ibeam"`
  - `web_thickness_mm`: обязателен для `"ibeam"`.
- `Beam(id, profile_id, kind, points)`
  - `kind`: `"line" | "spline"`
  - `points`: `tuple[tuple[float, float, float], ...]` в мм (`== 2` точки для `"line"`, `>= 3` для `"spline"`).
- `library_key(beam) -> str`:
  - `"line:<profile_id>"` для прямой балки;
  - `"spline:<beam_id>"` для сплайновой балки.

### Геометрия (`src/geometry.py`)
- `section_contour(profile) -> list[tuple[float, float]]` — замкнутый контур сечения против часовой стрелки с центром в `(0, 0)` (последняя точка равна первой).
- `beam_span(points) -> float` — длина хорды `|p_n - p_1|`.

---

## 3. Построитель деталей (`src/part_builder.py`)

### Публичные функции
1. `build_section_2d(ctx, profile, out_path, doc_kind="fragment", visible=True) -> Path`
   - Строит 2D-фрагмент (`.frw`) или чертёж (`.cdw`): контур сечения, осевые линии симметрии и основные линейные размеры.
2. `build_line_template(ctx, profile, out_path, length_mm=1000.0, visible=True) -> PartBuildResult`
   - Строит эскиз сечения на плоскости `XOY`, выдавливает вдоль `+Z` на `length_mm`.
   - Создаёт внешние переменные: `width`, `height`, `thickness` для уголка и двутавра (`web_thickness` для двутавра) и `length`.
   - Связывает переменную глубины операции выдавливания с выражением `"length"` и перестраивает деталь.
3. `build_spline_part(ctx, profile, beam, out_path, visible=True) -> PartBuildResult`
   - Строит 3D-сплайн (`ISpline3D`) по точкам прохождения (`SetSplineOnPoles(False)`).
   - Создаёт начальную точку `IPoint3D`, плоскость `IPlane3DPerpendicularByEdge`, эскиз сечения со смещением в проекцию `beam.points[0]` и кинематическую операцию `IEvolution`.
   - Создаёт внешние переменные: `width`, `height`, `thickness` для уголка и двутавра (`web_thickness` для двутавра) и `span`.

### Возвращаемый тип `PartBuildResult`
- `path: Path` — абсолютный путь к созданному файлу.
- `variables: dict[str, float]` — созданные внешние переменные.
- `is_mock: bool` — признак режима имитации.

### Режим `MOCK` (`KOMPAS_MOCK=1`)
В режиме имитации вместо бинарных файлов КОМПАС-3D по `out_path` записывается JSON с параметрами и словарём `variables`. Функции `get_part_variables` и `set_part_variable_and_rebuild` также поддерживают этот JSON-формат.

---

## 4. Предлагаемые точки стыковки с будущим общим проектом

При объединении с модулями команды:
- **Обработка данных (Семенов Б.):** модуль `geometry.py` может быть заменён реализацией команды при сохранении сигнатур `section_contour(profile)` и `beam_span(points)` и классов `Profile`, `Beam`.
- **ИБ (Смекалин Л.):** передаёт проверенные пути в `out_path`; ошибки построения перехватываются по `BuildError`.
- **Интеграция / библиотека (Цепляев Д.):** открывает один контекст `ctx = connect()`, вызывает `build_line_template` / `build_spline_part`, проверяет обязательные переменные (`REQUIRED_LINE_VARS` / `REQUIRED_SPLINE_VARS`) через `get_part_variables`.
- **Сборка (Тренделев А.):** использует тот же `ctx` (`ksapi.py` КОМПАС-3D v25). Для прямых балок копирует шаблон и выставляет фактическую длину через `set_part_variable_and_rebuild(ctx, copy_path, "length", beam_length)`. Сплайновые детали вставляются в `(0, 0, 0)` с единичным базисом.