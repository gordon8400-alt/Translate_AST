# -*- coding: utf-8 -*-
"""Сводка прогресса по всем таблицам for_translate.

    python harness/stats.py
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import all_md, done_list, parse_file


def main():
    done = set(done_list())
    print(f'{"файл":<50} {"строк":>6} {"готово":>7} {"%":>4}  в done-списке')
    total = filled_total = 0
    for p in all_md():
        rows = parse_file(p)
        filled = sum(1 for r in rows if r['ru'])
        total += len(rows)
        filled_total += filled
        name = os.path.basename(p)
        flag = 'да' if name in done else '-'
        print(f'{name:<50} {len(rows):>6} {filled:>7} {100 * filled // max(len(rows), 1):>3}%  {flag}')
    print(f'\nвсего: {filled_total}/{total}')
    missing = [d for d in done if not any(os.path.basename(p) == d for p in all_md())]
    if missing:
        print(f'в done-списке, но файла нет в for_translate: {len(missing)} (переведены ранее)')


if __name__ == '__main__':
    main()
