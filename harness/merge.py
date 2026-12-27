# -*- coding: utf-8 -*-
"""Влить переводы из .py-словарей (ID -> русский текст) в таблицу вычитки.

Формат словаря (как у QWEN, файл trans/<имя>/partN.py):
    TRANSLATIONS_1 = {"K001.1": "текст", ...}

Ключей может быть несколько имён в одном файле; загружаются все dict-переменные.
Правила при вливании:
  * символ | экранируется (\\|)
  * кавычки 「」『』 по умолчанию убираются (стиль проекта; --keep-brackets отменяет)
  * сегменты длиннее WIDTH (52) знаков рвутся на строки \\n по границам слов
    (иначе игра переносит текст посреди слова)
  * непустую ячейку перевода скрипт не трогает без --force

Запуск:
    python harness/merge.py trans/小町ルートその５ "for_translate/小町ルートその５_вычитка.md"
    python harness/merge.py trans/файл/ for_translate/файл_вычитка.md --force
"""
import importlib.util
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import parse_file, split_row
from wrap import wrap_ru


def load_translations(src):
    """Загрузить все TRANSLATIONS* dict'а из файла или папки .py-файлов."""
    items = []
    if os.path.isdir(src):
        files = sorted(os.path.join(src, f) for f in os.listdir(src)
                       if f.endswith('.py'))
    else:
        files = [src]
    for path in files:
        spec = importlib.util.spec_from_file_location('trans_' + re.sub(r'\W', '_', path), path)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        count = 0
        for attr in dir(mod):
            if attr.startswith('TRANSLATIONS'):
                d = getattr(mod, attr)
                if isinstance(d, dict):
                    items.extend(d.items())
                    count += len(d)
        print(f'  {os.path.basename(path)}: {count} записей')
    return dict(items)   # поздний дубль перекрывает ранний — но дубли не должны допускаться


def esc(text, keep_brackets=False):
    text = text.strip()
    # любая порча экранирования в словаре -> литеральный \n (backslash+n):
    # двойной sed мог оставить "два backslash + n" или "backslash + перенос"
    text = text.replace('\\\\n', '\\n').replace('\\\n', '\n')
    # реальный перенос строки в значении словаря -> литеральный \n
    # (в partN.py \n в обычной строке Python даёт НАСТОЯЩИЙ перенос, а игра
    #  и таблица ждут два символа backslash+n; без нормализации ячейка
    #  ломает строку таблицы и все последующие строки «смещаются»)
    text = text.replace('\r\n', '\n').replace('\r', '\n').replace('\n', '\\n')
    if not keep_brackets:
        text = text.replace('「', '').replace('」', '').replace('『', '').replace('』', '')
    text = text.replace('|', '\\|')
    # игра рвёт длинные строки посреди слова — бить по границам слов заранее
    return wrap_ru(text)


def merge(trans_src, md_path, out_path=None, force=False, keep_brackets=False):
    trans = load_translations(trans_src)
    print(f'словарей загружено: {len(trans)}')
    rows = parse_file(md_path)
    out_lines = []
    merged = skipped_unmatched = kept = 0
    ids_in_md = set()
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
            if not force and cells[3]:
                kept += 1
                out_lines.append(line)
                continue
            if rid in trans:
                cells[3] = esc(str(trans[rid]), keep_brackets)
                merged += 1
                # пересобрать строку: максимум 6 колонок, остальное — контекст
                rebuilt = '| ' + ' | '.join(cells[:5]) + ' |'
                if len(cells) > 5:
                    rebuilt += ' ' + ' '.join(cells[5:]) + ' |'
                else:
                    rebuilt += ' |'
                out_lines.append(rebuilt)
            else:
                skipped_unmatched += 1
                out_lines.append(line)
    unknown = [k for k in trans if k not in ids_in_md]
    out_path = out_path or md_path
    with open(out_path, 'w', encoding='utf-8') as f:
        f.write('\n'.join(out_lines) + '\n')
    print(f'влито: {merged}, оставлено как было: {kept}, '
          f'нет в словаре: {skipped_unmatched}, лишних ключей в словаре: {len(unknown)}')
    if unknown:
        for k in unknown[:20]:
            print(f'  лишний ключ: {k}')
    if skipped_unmatched:
        print('ВНИМАНИЕ: часть строк не нашлась в словарях (файл остался неполным)')
    return merged


def main():
    args = sys.argv[1:]
    force = '--force' in args
    keep = '--keep-brackets' in args
    args = [a for a in args if not a.startswith('--')]
    if len(args) < 2:
        print(__doc__)
        sys.exit(2)
    out = None
    if len(args) > 2:
        out = args[2]
    merge(args[0], args[1], out_path=out, force=force, keep_brackets=keep)


if __name__ == '__main__':
    main()
