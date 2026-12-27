# -*- coding: utf-8 -*-
"""Поменять местами «сэмпай Рука*» -> «Рука*-сэмпай» во всех таблицах.

В оригинале Кларисса (и не только) говорит ルカ先輩 — «Рука-сэмпай».
При переводе нередко выходило наоборот («Сэмпай Рука», «сэмпай Руке»).

Правила замены (только РУССКАЯ колонка, ячейка 4):
  * [Сс]эмпай + пробел + Рука/Руке/Руку/Руки/Рукой/Рукам... -> «Рука-сэмпай»
    (форма склонения Руки сохраняется; регистр «сэмпай» теряется,
    «Рука» всегда с заглавной — начало реплики это и требует);
  * «Рука-сан», «Рука-кун» и прочие с дефисом НЕ трогаются;
  * идемпотентно: после замены паттерн больше не совпадает.

Запуск:
    python harness/fix_senpai.py --dry     # только показать статистику
    python harness/fix_senpai.py           # исправить все таблицы for_translate
    python harness/fix_senpai.py файл_вычитка.md
"""
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import FOR_TRANSLATE, all_md, split_row

ROW_RE = re.compile(r'^\|\s*([A-Z]+\d+\.\d+)\s*\|')
# сэмпай + пробел + склонение «Рука…» (не за которым сразу дефис)
SENPAI_RE = re.compile(r'(?i)(сэмпай)\s+(рук[ауеи][а-яё]*)(?!-)')


def fix_ru(ru):
    def sub(m):
        return m.group(2)[:1].upper() + m.group(2)[1:] + '-сэмпай'
    return SENPAI_RE.sub(sub, ru)


def fix_line(line, stats, dry=False):
    m = ROW_RE.match(line)
    if not m:
        return line
    cells = split_row(line)
    if cells is None or len(cells) < 4 or not cells[3]:
        return line
    ru = cells[3]
    new_ru = fix_ru(ru)
    if new_ru != ru:
        stats['cells'] += 1
        cells[3] = new_ru
        if not dry:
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
    stats = {'files': 0, 'cells': 0}
    for p in paths:
        before = stats['cells']
        fix_file(p, stats, dry)
        if stats['cells'] != before:
            stats['files'] += 1
            print(f'  {os.path.basename(p)}: {stats["cells"] - before} ячеек')
    print(('DRY-RUN. ' if dry else '') +
          f'файлов изменено: {stats["files"]}/{len(paths)}, '
          f'ячеек поправлено: {stats["cells"]}')


if __name__ == '__main__':
    main()
