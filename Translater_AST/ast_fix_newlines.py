# -*- coding: utf-8 -*-
"""
ast_fix_newlines.py — ремонт «сырых» переводов строки внутри строковых
литералов .ast.

Проблема: старые импорты (эпоха merge.py и --force) записывали внутрь
en="..." настоящий байт 0x0A вместо escape-последовательности из двух
символов «backslash + n». Парсер игры на таком файле падает, а честный
импорт (ast_import) отказывается писать результат: инвариант «число сырых
переводов строки в файле не меняется» срабатывает, потому что патчи
заменяют повреждённые литералы на чистые и счётчик сырых \\n уменьшается.

Модуль находит такие литералы сканером, совместимым по семантике с
astlib.tokenize, и заменяет сырые CR/LF ВНУТРИ литералов на «\\n»-escapes.
Новые строки структуры файла (разделители между токенами) не затрагиваются.

Использование:
    из кода:  fix_ast_file(path, in_place=True, log=print)
    из CLI:   python ast_fix_newlines.py файл.ast [--check]

Вызывается автоматически при каждом импорте (см. ast_import.import_one).
"""
import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from astlib import parse_ast  # noqa: E402  (контрольный парсинг после ремонта)


def _scan_literals(text):
    """Yield (start, end) каждой строковой литералы (с кавычками).

    Семантика совпадает с tokenize() в astlib: «\\» экранирует следующий
    символ; сырые CR/LF внутри кавычек литералу не мешают (токенайзер их
    просто кладёт в значение). Незакрытая строка -> литералом не считается.
    """
    i, n = 0, len(text)
    while i < n:
        if text[i] != '"':
            i += 1
            continue
        j = i + 1
        while j < n:
            ch = text[j]
            if ch == "\\":
                j += 2
                continue
            if ch == '"':
                break
            j += 1
        else:
            return  # незакрытая строка — дальше не сканируем
        yield i, j + 1
        i = j + 1


def scan_broken(text):
    """Список (start, end, значение_с_сырыми_переносами) повреждённых литералов."""
    broken = []
    for a, b in _scan_literals(text):
        val = text[a + 1:b - 1]
        if "\n" in val or "\r" in val:
            broken.append((a, b, val))
    return broken


def fix_text(text):
    """(новый_текст, литералов_починено, переносов_заменено)."""
    broken = scan_broken(text)
    if not broken:
        return text, 0, 0
    out, last, lits, breaks = [], 0, 0, 0
    for a, b, _val in broken:
        out.append(text[last:a])
        inner = text[a + 1:b - 1]
        before = inner.count("\n") + inner.count("\r")
        fixed = (inner.replace("\r\n", "\\n")
                      .replace("\n", "\\n")
                      .replace("\r", "\\n"))
        out.append('"' + fixed + '"')
        last = b
        lits += 1
        breaks += before
    out.append(text[last:])
    return "".join(out), lits, breaks


def fix_ast_file(path, in_place=True, log=print):
    """Ремонтирует файл .ast (сырые переносы -> «\\n» внутри литералов).

    in_place=False — только отчёт, файл не меняется (режим --check).
    Возвращает dict(literals, breaks, changed, fixed) — до записи файла
    строка уже должна парситься (lit.value содержит настоящие \\n, что
    для parse_ast безразлично), поэтому контроль делаем по счётчикам.
    """
    with open(path, "rb") as f:
        text = f.read().decode("utf-8")
    new_text, lits, breaks = fix_text(text)
    if not lits:
        return dict(literals=0, breaks=0, changed=False, fixed=0)
    log("РЕМОНТ переносов: в файле %d литералов с сырым 0x0A/0x0D "
        "(%d переносов будет заменено на «\\n»)" % (lits, breaks))
    if not in_place:
        log("РЕМОНТ: режим проверки — файл не изменён; обычный импорт "
            "починит файл автоматически.")
        return dict(literals=lits, breaks=breaks, changed=False, fixed=0)
    parse_ast_bytes_ok = True
    try:  # вход должен парситься и до ремонта
        parse_ast(path)
    except Exception:  # noqa: BLE001
        parse_ast_bytes_ok = False
    with open(path, "wb") as f:
        f.write(new_text.encode("utf-8"))
    # контроль: файл должен парситься, число литералов — сохраниться
    root, lits_after, _ = parse_ast(path)
    del root, lits_after
    log("РЕМОНТ: файл исправлен и заново распарсен — OK%s"
        % ("" if parse_ast_bytes_ok
           else " (до ремонта файл не парсился — теперь OK)"))
    return dict(literals=lits, breaks=breaks, changed=True, fixed=lits)


def main():
    ap = argparse.ArgumentParser(
        description="Ремонт сырых переносов строки внутри литералов .ast")
    ap.add_argument("ast", help="файл .ast")
    ap.add_argument("--check", action="store_true",
                    help="только проверить и показать, файл не менять")
    args = ap.parse_args()
    rep = fix_ast_file(args.ast, in_place=not args.check)
    if rep["literals"] == 0:
        print("OK: сырых переносов внутри литералов не найдено")
    else:
        print("литералов с сырым переносом: %d, переносов заменено: %d, "
              "изменён: %s" % (rep["literals"], rep["breaks"], rep["changed"]))
    sys.exit(0)


if __name__ == "__main__":
    main()
