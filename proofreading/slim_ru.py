# -*- coding: utf-8 -*-
r"""Вычитка: компактная выгрузка таблицы С РУССКОЙ КОЛОНКОЙ.

Формат строки:  ID|Автор|японский|русский|китайский
(для перевода есть harness/slim.py — там русской колонки нет; здесь она нужна
редактору, который сверяет готовый перевод с оригиналом).

Запуск (из корня репозитория):
    python proofreading/slim_ru.py "for_translate/<имя>_вычитка.md"
Результат: proofreading/slim/<имя>_ru.txt  (папка в .gitignore).
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, 'harness'))
from common import parse_file

OUT_DIR = os.path.join(HERE, 'slim')


def main():
    path = sys.argv[1]
    if not os.path.exists(path):
        path = os.path.join(ROOT, 'for_translate', os.path.basename(path))
    rows = parse_file(path)
    os.makedirs(OUT_DIR, exist_ok=True)
    base = os.path.basename(path).replace('_вычитка.md', '')
    out = os.path.join(OUT_DIR, base + '_ru.txt')
    with open(out, 'w', encoding='utf-8') as f:
        for r in rows:
            ru = r['ru'] if r['ru'] else '<<ПУСТО>>'
            f.write(f"{r['id']}|{r['author']}|{r['ja']}|{ru}|{r['zh']}\n")
    print(f'{out}: {len(rows)} строк')


if __name__ == '__main__':
    main()
