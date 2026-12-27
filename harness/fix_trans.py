# -*- coding: utf-8 -*-
"""Канонизация словарей переводов trans/<имя>/partN.py — починка переносов \\n.

Проблема, которую решает:
  в partN.py переводы иногда писались с НАСТОЯЩИМ переносом строки
  (в Python-источнике "текст\\nтекст" даёт реальный перенос в значении),
  а merge.py/игра ждут ЛИТЕРАЛЬНЫЙ \\n — два символа backslash+n.
  Настоящий перенос попадает в ячейку таблицы и ломает её строку,
  из-за чего «смещаются» все последующие строки.

Что делает скрипт:
  * читает каждый partN.py (ast-парсинг, надёжно для любых экранирований);
  * НАСТОЯЩИЙ перенос в значении -> литеральный \\n;
  * перезаписывает файл канонически (repr-строки, прежний порядок ключей);
  * сообщает о дубликатах ключей между словарями одного файла
    (merge при дубле берёт последний — это почти всегда ошибка);
  * идемпотентен: повторный запуск ничего не меняет.

Запуск:
    python harness/fix_trans.py                     # все папки trans/
    python harness/fix_trans.py trans/<имя>         # одна папка
    python harness/fix_trans.py --dry               # только показать, без записи
"""
import ast
import os
import sys
from collections import Counter

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TRANS = os.path.join(ROOT, 'trans')


def canon_value(v):
    """Любую порчу экранирования -> литеральный \\n (backslash+n в значении).

    Виды порчи (все встречались в реальных partN.py):
      * источник `\\n`     -> в значении НАСТОЯЩИЙ перенос;
      * источник `\\\\\\n`  (двойной sed) -> backslash + настоящий перенос;
      * источник `\\\\\\\\n` (двойной sed на уже правильном) -> ДВА backslash + n.
    """
    if not isinstance(v, str):
        return v
    v = v.replace('\\\\n', '\\n')     # два backslash + n -> один backslash + n
    v = v.replace('\\\n', '\n')       # backslash + настоящий перенос -> перенос
    v = v.replace('\r\n', '\n').replace('\r', '\n')
    v = v.replace('\n', '\\n')        # настоящий перенос -> литеральный \n
    return v


def parse_dicts(path):
    """[(имя_словаря, [(ключ, значение), ...]), ...] в порядке объявления."""
    src = open(path, encoding='utf-8').read()
    tree = ast.parse(src)
    out = []
    for node in tree.body:
        if not isinstance(node, ast.Assign):
            continue
        if len(node.targets) != 1 or not isinstance(node.targets[0], ast.Name):
            continue
        name = node.targets[0].id
        if not name.startswith('TRANSLATIONS'):
            continue
        try:
            d = ast.literal_eval(node.value)
        except Exception as e:   # сломанный литерал — не трогаем файл молча
            raise SystemExit(f'{path}: не удалось разобрать {name}: {e}')
        if not isinstance(d, dict):
            continue
        out.append((name, list(d.items())))
    return out


def fix_file(path, dry=False):
    """-> (fixed_values, changed, dict_name, dup_keys)"""
    dicts = parse_dicts(path)
    if not dicts:
        return 0, False, 0, []
    fixed_values = 0
    keys = []
    for name, items in dicts:
        for k, v in items:
            keys.append(k)
            if canon_value(v) != v:
                fixed_values += 1
    dups = [k for k, c in Counter(keys).items() if c > 1]
    # перезаписываем файл ТОЛЬКО если найдены реальные проблемы:
    # косметическое переформатирование без дефектов даёт шум в git
    changed = fixed_values > 0
    if changed and not dry:
        rebuilt = []
        for name, items in dicts:
            rebuilt.append(f'{name} = {{')
            for k, v in items:
                rebuilt.append(f'    {k!r}: {canon_value(v)!r},')
            rebuilt.append('}')
        new_src = '# -*- coding: utf-8 -*-\n' + '\n'.join(rebuilt) + '\n'
        with open(path, 'w', encoding='utf-8') as f:
            f.write(new_src)
    return fixed_values, changed, len(keys), dups


def main():
    args = sys.argv[1:]
    dry = '--dry' in args
    args = [a for a in args if not a.startswith('--')]
    if args:
        folders = [args[0] if os.path.isabs(args[0])
                   else os.path.join(ROOT, args[0])]
    else:
        folders = sorted(os.path.join(TRANS, d) for d in os.listdir(TRANS)
                         if os.path.isdir(os.path.join(TRANS, d)))
    total_vals = total_files = total_keys = 0
    dup_report = []
    for folder in folders:
        if not os.path.isdir(folder):
            print(f'не найдена папка: {folder}')
            continue
        fvals = ffiles = fkeys = 0
        dups = []
        for fn in sorted(os.listdir(folder)):
            if not fn.endswith('.py'):
                continue
            path = os.path.join(folder, fn)
            try:
                vals, changed, nkeys, kdups = fix_file(path, dry)
            except SystemExit as e:
                print(f'  !! {e}')
                continue
            fvals += vals
            fkeys += nkeys
            if changed:
                ffiles += 1
            if kdups:
                dups.append((fn, kdups))
        name = os.path.relpath(folder, ROOT)
        mark = 'DRY-RUN: ' if dry else ''
        print(f'{name}: {mark}файлов поправлено {ffiles}, значений с настоящим '
              f'переносом -> \\n: {fvals}, ключей всего {fkeys}')
        if dups:
            for fn, kd in dups:
                dup_report.append(f'{name}/{fn}: дубль ключей {", ".join(kd[:8])}')
        total_vals += fvals
        total_files += ffiles
        total_keys += fkeys
    print(f'ИТОГО: {mark}файлов {total_files}, значений исправлено {total_vals}, '
          f'ключей {total_keys}')
    if dup_report:
        print('--- ДУБЛИ КЛЮЧЕЙ (merge возьмёт последний — проверить!) ---')
        for line in dup_report:
            print(f'  {line}')
        sys.exit(1)


if __name__ == '__main__':
    main()
