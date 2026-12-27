# -*- coding: utf-8 -*-
r"""Вычитка: применение правок к таблице по словарю FIXES.

Запуск (из корня репозитория):
    python proofreading/apply_fixes.py "for_translate/<имя>_вычитка.md" proofreading/fixes/<имя>.py

Словарь выглядит так:
    # -*- coding: utf-8 -*-
    FIXES = {
        "K001.1": "новый русский текст",
    }

Правила:
* меняется ТОЛЬКО колонка «Русский (перевод)» у перечисленных ID;
* ID, автора, японский, китайский, контекст скрипт не трогает;
* перенос в значении словаря — литеральный `\n` (в Python-источнике "\\n");
  нормализация и экранирование — те же, что в harness/merge.py (esc + wrap_ru);
* скрипт идемпотентен: можно перезапускать после правки словаря;
* после применения всегда гонять harness/check.py по файлу.
"""
import importlib.util
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, 'harness'))
from common import parse_file, split_row
import merge as M  # esc() из merge.py: та же нормализация переноса и экранирования


def main():
    if len(sys.argv) < 3:
        print(__doc__)
        sys.exit(2)
    md_path = sys.argv[1]
    fixes_path = sys.argv[2]
    if not os.path.exists(md_path):
        md_path = os.path.join(ROOT, 'for_translate', os.path.basename(md_path))
    if not os.path.exists(fixes_path):
        fixes_path = os.path.join(ROOT, fixes_path)

    spec = importlib.util.spec_from_file_location('fixes_mod', fixes_path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    FIXES = mod.FIXES

    applied = 0
    ids_in_md = set()
    out_lines = []
    with open(md_path, encoding='utf-8') as f:
        for line in f:
            line = line.rstrip('\r\n')
            m = re.match(r'^\|\s*([A-Z]+\d+\.\d+)\s*\|', line)
            if not m:
                out_lines.append(line)
                continue
            rid = m.group(1)
            ids_in_md.add(rid)
            cells = split_row(line)
            if cells is None or len(cells) < 5:
                out_lines.append(line)
                continue
            if rid in FIXES:
                cells[3] = M.esc(str(FIXES[rid]))
                rebuilt = '| ' + ' | '.join(cells[:5]) + ' |'
                if len(cells) > 5:
                    rebuilt += ' ' + ' '.join(cells[5:]) + ' |'
                else:
                    rebuilt += ' |'
                out_lines.append(rebuilt)
                applied += 1
            else:
                out_lines.append(line)
    with open(md_path, 'w', encoding='utf-8') as f:
        f.write('\n'.join(out_lines) + '\n')

    print(f'применено правок: {applied} из {len(FIXES)}')
    unknown = [k for k in FIXES if k not in ids_in_md]
    if unknown:
        print(f'ПРЕДУПРЕЖДЕНИЕ: {len(unknown)} ID не найдены в таблице '
              '(смещение строк? проверьте словарь!):')
        for k in unknown[:20]:
            print('  ', k)
        sys.exit(1)


if __name__ == '__main__':
    main()
