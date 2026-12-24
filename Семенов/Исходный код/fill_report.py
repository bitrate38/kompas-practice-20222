"""Заполняет копию отчёта только предоставленными пользователем скриншотами."""
from pathlib import Path
from docx import Document
from docx.shared import Mm

BASE = Path(__file__).resolve().parents[1]


def fill(base):
    src = base / 'Индивидуальный_отчёт_Семенов.docx'
    d = Document(src)
    photos = base / 'Скриншоты'
    count = 0
    names = iter(('01_2D.png', '02_3D.png', '03_run.png'))
    for table in d.tables:
        if len(table.rows) != 1 or len(table.columns) != 1:
            continue
        p = table.cell(0, 0).paragraphs[0]
        name = next(names, None)
        if p.text.startswith('Место для снимка экрана · ') and not p.text.endswith(str(name)):
            raise ValueError('нарушен порядок снимков')
        if name not in {'01_2D.png', '02_3D.png', '03_run.png'}:
            raise ValueError('неизвестное поле снимка')
        file = photos / name
        if not file.is_file():
            raise FileNotFoundError(f'Добавьте в папку «Скриншоты» файл {name}')
        p.clear()
        pic = p.add_run().add_picture(str(file))
        factor = min(Mm(157)/pic.width, (table.rows[0].height-Mm(5))/pic.height)
        pic.width, pic.height = int(pic.width*factor), int(pic.height*factor)
        count += 1
    if count != 3:
        raise ValueError('проверьте исходный шаблон, нужны три поля для снимков')
    out = base / 'Отчёт_со_снимками.docx'
    for i in range(2, 1000):
        if not out.exists():
            break
        out = base / f'Отчёт_со_снимками_{i}.docx'
    with out.open('xb') as f:
        d.save(f)
    return out


if __name__ == '__main__':
    try:
        print('Сохранено', fill(BASE))
    except Exception as exc:
        print('Ошибка подготовки отчёта:', exc)
        raise SystemExit(1)
