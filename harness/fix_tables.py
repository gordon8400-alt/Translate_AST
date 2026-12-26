# -*- coding: utf-8 -*-
"""Разовая правка уже переведённых таблиц for_translate:

  1. Японские кавычки 『』 в РУССКОЙ колонке -> «» (импорт считает CJK
     жёсткой ошибкой — из-за них падали 5 файлов у пользователя).
  2. Сегменты русского перевода длиннее 45 знаков рвутся на строки \n
     по границам слов (иначе игра переносит текст посреди слова).

Японскую и китайскую колонки не трогает. Пустые ячейки не трогает.
Идемпотентен: повторный запуск ничего не меняет.

Запуск:
    python harness/fix_tables.py                # все таблицы for_translate
    python harness/fix_tables.py --dry          # только показать статистику
    python harness/fix_tables.py файл_вычитка.md
"""
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import FOR_TRANSLATE, all_md, split_row
from wrap import wrap_ru

ROW_RE = re.compile(r'^\|\s*([A-Z]+\d+\.\d+)\s*\|')


def fix_line(line, stats, dry=False):
    m = ROW_RE.match(line)
    if not m:
        return line
    cells = split_row(line)
    if cells is None or len(cells) < 4 or not cells[3]:
        return line
    ru = cells[3]
    new_ru = ru.replace('『', '«').replace('』', '»')
    new_ru = wrap_ru(new_ru)
    if new_ru != ru:
        stats['cells'] += 1
        if '『' in ru or '』' in ru:
            stats['brackets'] += 1
        stats['lines_added'] += new_ru.count('\\n') - ru.count('\\n')
        cells[3] = new_ru
        if not dry:
            # пересобрать: ячейки без экранированных | внутри — split_row
            # уже вернул «сырые» куски; соединяем обратно
            return '| ' + ' | '.join(cells) + (' |' if line.endswith('|') else '')
    return line


def fix_file(path, stats, dry=False):
    out = []
    with open(path, encoding='utf-8') as f:
        for line in f:
            out.append(fix_line(line.rstrip('\r\n'), stats, dry))
    if not dry:
        with open(path, 'w', encoding='utf-8') as f:
            f.write('\n'.join(out) + '\n')


def main():
    args = sys.argv[1:]
    dry = '--dry' in args
    args = [a for a in args if a != '--dry']
    if args:
        paths = [os.path.abspath(args[0])]
    else:
        paths = all_md()
    stats = {'files': 0, 'cells': 0, 'brackets': 0, 'lines_added': 0}
    for p in paths:
        before = stats['cells']
        fix_file(p, stats, dry)
        if stats['cells'] != before:
            stats['files'] += 1
    print(('DRY-RUN. ' if dry else '') +
          f'файлов изменено: {stats["files"]}/{len(paths)}, '
          f'ячеек поправлено: {stats["cells"]} '
          f'(из них с 『』: {stats["brackets"]}), '
          f'вставлено переносов \\n: {stats["lines_added"]}')


if __name__ == '__main__':
    main()
