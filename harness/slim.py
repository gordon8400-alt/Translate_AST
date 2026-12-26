# -*- coding: utf-8 -*-
r"""Компактная выгрузка таблицы для перевода агентом (без контекстной колонки).

Формат строки slim-файла:  ID|Автор|японский|китайский
(автор уже с полом из шапки; в тексте | экранированы как \\|).

Запуск:
    python harness/slim.py "for_translate/файл_вычитка.md"   # -> harness/slim/<имя>.txt
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import FOR_TRANSLATE, HARNESS, parse_file


def main():
    args = sys.argv[1:]
    path = args[0] if args and not args[0].startswith('--') else None
    if not path:
        print(__doc__)
        sys.exit(2)
    if not os.path.exists(path):
        alt = os.path.join(FOR_TRANSLATE, os.path.basename(path))
        if os.path.exists(alt):
            path = alt
        else:
            path = os.path.join(FOR_TRANSLATE, path)
    rows = parse_file(path)
    out_dir = os.path.join(HARNESS, 'slim')
    os.makedirs(out_dir, exist_ok=True)
    base = os.path.basename(path).replace('_вычитка.md', '')
    out = os.path.join(out_dir, base + '.txt')
    with open(out, 'w', encoding='utf-8') as f:
        for r in rows:
            f.write(f"{r['id']}|{r['author']}|{r['ja']}|{r['zh']}\n")
    print(f'{out}: {len(rows)} строк')
    # прогресс
    filled = sum(1 for r in rows if r['ru'])
    print(f'уже переведено: {filled}/{len(rows)}')


if __name__ == '__main__':
    main()
