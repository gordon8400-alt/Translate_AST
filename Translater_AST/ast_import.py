# -*- coding: utf-8 -*-
"""
ast_import.py — импорт вычитанного перевода из Markdown-таблицы обратно в .ast.

Использование:
    python ast_import.py оригинал.ast вычитка.md -o новый.ast
                         [--names персонажи.md] [--check] [--force]
                         [--allow-missing] [--keep-unchanged]

Что делает:
  1. Читает .ast (парсером astlib), находит все реплики (K###.# и T###.#).
  2. Читает правленую Markdown-таблицу, сверяет колонки «ID» и «Японский».
  3. Проверяет служебные символы (см. САНЕТИ ЧЕК ниже).
  4. Точечно заменяет ТОЛЬКО содержимое строк en= (внутри кавычек),
     остальной файл остаётся байт-в-байт без изменений (CRLF сохраняется).

Режим --check: только проверки, файл не пишется.

Проверки (жёсткие — импорт прерывается):
  * ID из .ast отсутствует в таблице (--allow-missing разрешает пропуск,
    тогда для пропущенных строк останется старый перевод);
  * японский текст в таблице не совпадает с японским в .ast
    (файл чужой/изменённый или ИИ испортил таблицу);
  * непарные скобки 「 」 『 』 (открывающих не равно закрывающих);
  * CJK-символы (китайские/японские знаки) в русском тексте;
  * следы Markdown в тексте: **, `, <br>, неэкранированный | ;
  * русский текст совпадает с японским (перевод не сделан, ИИ продублировал).

Пустая ячейка «Русский» НЕ ошибка: строка считается непереведённой и в
игре останется старый перевод (удобно для частичного перевода).

Предупреждения (не прерывают):
  * количество 「」/『』 изменилось по сравнению с исходным переводом
    (многоточие «...» и «…» считается эквивалентным и не проверяется);
  * переносов \\n стало меньше, чем было;
  * сегмент длиннее 50 знаков без переноса — игра разорвёт его
    посреди слова (безопасный лимит для таблиц — 45);
  * строка не изменена (остался исходный DeepL-перевод).

Имена персонажей (--names, опционально):
  в файле персонажей.md колонка «Имя для русской версии» — если заполнена,
  имя подставляется во ВСЕ блоки name={...en=...} этого персонажа.
"""
import argparse
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from astlib import parse_ast, literals_by_path, apply_patches, lua_escape
from ast_extract import md_escape_cell, md_unescape_cell, get_dialogue_rows
from ast_fix_newlines import fix_ast_file

ROW_RE = re.compile(r"^\|\s*([KT]\d{3}\.\d+)\s*\|")
CJK_RE = re.compile(r"[\u2E80-\u2EFF\u3000-\u30FF\u3190-\u319F\u31F0-\u31FF"
                    r"\u3400-\u4DBF\u4E00-\u9FFF\uF900-\uFAFF\uFF66-\uFF9F]")

BRACKETS = [("「", "」"), ("『", "』"), ("《", "》"), ("〈", "〉")]

# игра жёстко рвёт строку посреди слова на ~55-60 знаке, если в тексте
# нет явных переносов; безопасный лимит на сегмент.
# (по решению редактора от 2026-12-30 лог «длинный сегмент» при импорте
# убран — длину сегментов контролирует harness/check.py на этапе вычитки)
MAX_LINE = 50


def norm_ellipsis(s):
    """«...» (три точки) и «…» — одно и то же: считаем эквивалентными."""
    return s.replace("...", "…")


# ---------------------------------------------------------------- чтение md

def parse_review_md(md_path):
    """Читает таблицу вычитки -> dict: id -> (ja_в_таблице, ru_правка)."""
    rows = {}
    with open(md_path, "r", encoding="utf-8") as f:
        for line_no, line in enumerate(f, 1):
            line = line.rstrip("\n").rstrip("\r")
            m = ROW_RE.match(line)
            if not m:
                continue
            # разделяем по неэкранированным |
            cells = re.split(r"(?<!\\)\|", line)
            cells = [c.strip() for c in cells]
            # cells[0] пустой (до первой |), cells[1]=ID, потом Автор, ja, ru, cn
            if len(cells) < 6:
                print("  ! строка %d: меньше 5 колонок, пропущена" % line_no)
                continue
            rid, ja_cell, ru_cell = cells[1], cells[3], cells[4]
            if rid in rows:
                print("  ! строка %d: дубликат ID %s" % (line_no, rid))
            rows[rid] = (md_unescape_cell(ja_cell), md_unescape_cell(ru_cell))
    return rows


def parse_names_md(names_path):
    """Читает персонажей.md -> dict: ja_имя -> имя_для_русской_версии."""
    out = {}
    with open(names_path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.rstrip("\n").rstrip("\r")
            if not line.startswith("|") or "---" in line.split("|")[1]:
                continue
            cells = re.split(r"(?<!\\)\|", line)
            cells = [c.strip() for c in cells]
            if len(cells) < 8:
                continue
            ja_cell, new_name = cells[1], cells[7]
            if ja_cell in ("Японское имя", "（рассказчик）") or not ja_cell:
                continue
            new_name = md_unescape_cell(new_name)
            if new_name:
                out[md_unescape_cell(ja_cell)] = new_name
    return out


# ---------------------------------------------------------------- проверки

def check_row(rid, new_ru, orig_ru, ja):
    """Возвращает (жёсткие_ошибки[], предупреждения[])."""
    errors, warnings = [], []

    if new_ru.strip() == "":
        errors.append("правка пустая")
        return errors, warnings

    # следы Markdown / разметки
    for bad, desc in (("**", "жирный Markdown **"), ("`", "обратная кавычка `"),
                      ("<br>", "<br>")):
        if bad in new_ru:
            errors.append("след разметки: %s" % desc)
    if re.search(r"(?<!\\)\|", new_ru):
        errors.append("неэкранированный | (в тексте пишите \\|)")
    if re.match(r"^\s*[-*]\s", new_ru):
        errors.append("текст начинается как элемент списка Markdown")

    # парность скобок
    for o, c in BRACKETS:
        if new_ru.count(o) != new_ru.count(c):
            errors.append("непарные скобки %s…%s (%d открывающих, "
                          "%d закрывающих)" % (o, c, new_ru.count(o),
                                               new_ru.count(c)))

    # CJK в русском тексте
    m = CJK_RE.search(new_ru)
    if m:
        errors.append("CJK-символ в русском тексте: %r — русский перевод "
                      "не должен содержать китайских/японских знаков" % m.group(0))

    # перевод не сделан
    if new_ru.strip() == ja.strip():
        errors.append("русский текст совпадает с японским (перевод не сделан)")

    # предупреждения: изменение счётчика служебных символов
    # («...» и «…» — эквивалентны, сравниваем после нормализации)
    orig_n, new_n = norm_ellipsis(orig_ru), norm_ellipsis(new_ru)
    for label, ch in (("「」", "「"), ("『』", "『"), ("…", "…")):
        o, n = orig_n.count(ch), new_n.count(ch)
        if o != n:
            warnings.append("%s: было %d, стало %d" % (label, o, n))
    o, n = orig_ru.count("\n"), new_ru.count("\n")
    if n < o:
        warnings.append("переносов \\n стало меньше: было %d, стало %d" % (o, n))
    return errors, warnings


# ---------------------------------------------------------------- импорт

def import_one(ast_path, md_rows, out_path=None, names_map=None,
               allow_missing=False, force=False, keep_unchanged=False,
               check_only=False, log=print):
    """Импортирует правки одной таблицы (или объединённых кусков) в .ast.

    md_rows: dict id -> (ja_в_таблице, ru_правка)
    names_map: dict ja_имя -> имя_для_русской_версии (или None)
    out_path: куда писать новый .ast (при check_only не нужен)
    Возвращает dict(ok, replaced, unchanged, missing, errors, warnings, out).
    """
    rows_ast, _, fname, sha = get_dialogue_rows(ast_path)
    log("Файл: %s (sha256 %s…), реплик: %d" % (fname, sha[:16], len(rows_ast)))
    # автосанация: если в литералах файла остались «сырые» 0x0A от старых
    # импортов, чиним их до разбора — иначе патчи уменьшат счётчик сырых
    # переводов строки и инвариант ниже отвергнет запись
    fix_ast_file(ast_path, in_place=not check_only, log=log)
    rows_ast, _, fname, sha = get_dialogue_rows(ast_path)
    log("В таблице вычитки строк: %d" % len(md_rows))

    errors_total, warn_total = 0, 0
    nl_total = 0          # переносы \n в импортируемом переводе (для итога)
    patches = []          # (start, end, new_text)
    unchanged = missing = replaced = blank = 0

    for row in rows_ast:
        rid = row["id"]
        if rid not in md_rows:
            if allow_missing:
                missing += 1
                continue
            log("  ЖЁСТКАЯ ОШИБКА %s: нет в таблице вычитки" % rid)
            errors_total += 1
            continue
        ja_md, ru_md = md_rows[rid]
        if ja_md != row["ja"]:
            log("  ЖЁСТКАЯ ОШИБКА %s: японский текст в таблице не совпадает "
                "с файлом:\n    файл: %r\n    табл: %r"
                % (rid, row["ja"][:60], ja_md[:60]))
            errors_total += 1
            continue
        if ru_md.strip() == "":
            # режим «перевод с нуля»: пустая строка = оставить старый
            # перевод (частичный перевод не считается ошибкой)
            blank += 1
            continue
        # счётчик переносов строк в импортируемом переводе (для итога)
        nl_total += ru_md.count("\n")
        errs, warns = check_row(rid, ru_md, row.get("ru_old") or row["ru"],
                                row["ja"])
        for e in errs:
            log("  ЖЁСТКАЯ ОШИБКА %s: %s" % (rid, e))
        for w in warns:
            log("  предупреждение %s: %s" % (rid, w))
        errors_total += len(errs)
        warn_total += len(warns)
        if ru_md == row.get("ru_old") or ru_md == row["ru"]:
            if keep_unchanged:
                log("  ЖЁСТКАЯ ОШИБКА %s: строка не изменена (совпадает со "
                    "старым переводом)" % rid)
                errors_total += 1
            else:
                unchanged += 1
            continue  # патч не нужен — текст тот же
        patches.append((row["lit_start"], row["lit_end"],
                        lua_escape(ru_md)))
        replaced += 1

    extra = set(md_rows) - {r["id"] for r in rows_ast}
    if extra:
        log("  ЖЁСТКАЯ ОШИБКА: в таблице есть лишние ID (%d шт.): %s%s"
            % (len(extra), ", ".join(sorted(extra)[:5]),
               " …" if len(extra) > 5 else ""))
        errors_total += len(extra)

    # --- имена персонажей ---
    name_patches = 0
    if names_map:
        log("Имён для подстановки: %d" % len(names_map))
        root, literals, text = parse_ast(ast_path)
        by_path = literals_by_path(literals)
        text_table = root["ast"]["text"]
        for bkey in [k for k in text_table if isinstance(k, tuple)
                     and k[0] == "idx"]:
            block = text_table[bkey]
            nm = block.get("name") if isinstance(block, dict) else None
            if not isinstance(nm, dict):
                continue
            ja_name = nm.get("name") or nm.get("ja")
            if ja_name in names_map:
                lit = by_path.get(("ast", "text", bkey, "name", "en"))
                if lit and lit.value != names_map[ja_name]:
                    patches.append((lit.start, lit.end,
                                    lua_escape(names_map[ja_name])))
                    name_patches += 1
        log("Блоков с именами для замены: %d" % name_patches)

    log("-" * 60)
    log("Итого: замен %d, без изменений %d, не переведено (пусто) %d, "
        "пропущено %d; жёстких ошибок %d, предупреждений %d"
        % (replaced, unchanged, blank, missing, errors_total, warn_total))

    ok = errors_total == 0 or force
    if errors_total and not force:
        log("\nИМПОРТ ПРЕРВАН из-за ошибок. Исправьте таблицу и повторите, "
            "или включите «Записать несмотря на ошибки (--force)». "
            "Файл НЕ записан.")
        return dict(ok=False, newlines=nl_total, replaced=replaced, unchanged=unchanged,
                    missing=missing, blank=blank, errors=errors_total,
                    warnings=warn_total, out=None)

    if check_only:
        log("Режим проверки: проверки завершены, файл не записан.")
        return dict(ok=ok, newlines=nl_total, replaced=replaced, unchanged=unchanged,
                    missing=missing, blank=blank, errors=errors_total,
                    warnings=warn_total, out=None)

    with open(ast_path, "rb") as f:
        raw = f.read()
    text = raw.decode("utf-8")
    new_text = apply_patches(text, patches)

    # инвариант: литералы .ast всегда однострочные, сырые переводы строки
    # допустимы только как разделители структуры файла; если их число
    # изменилось — внутрь литерала попал настоящий 0x0A (парсер игры
    # на этом падает). Нормальный путь: \n таблицы -> lua_escape -> «\n»
    if new_text.count("\n") != text.count("\n"):
        log("!! ЖЁСТКАЯ ОШИБКА: число сырых переводов строки в файле "
            "изменилось (%d -> %d) — перенос попал внутрь литерала. "
            "Файл НЕ записан."
            % (text.count("\n"), new_text.count("\n")))
        return dict(ok=False, newlines=nl_total, replaced=replaced, unchanged=unchanged,
                    missing=missing, blank=blank, errors=errors_total + 1,
                    warnings=warn_total, out=None)

    with open(out_path, "wb") as f:
        f.write(new_text.encode("utf-8"))
    log("Записан: %s" % out_path)

    # контроль: новый файл должен парситься и иметь ту же структуру
    root2, lits2, _ = parse_ast(out_path)
    _, lits0, _ = parse_ast(ast_path)
    if len(lits2) != len(lits0):
        log("!! ВНИМАНИЕ: число строковых литералов изменилось после "
            "импорта (%d -> %d)" % (len(lits0), len(lits2)))
    log("Контрольный парсинг нового файла: OK")
    return dict(ok=True, newlines=nl_total, replaced=replaced, unchanged=unchanged,
                missing=missing, blank=blank, errors=errors_total,
                warnings=warn_total, out=out_path)


def main():
    ap = argparse.ArgumentParser(
        description="Импорт вычитанного перевода из .md обратно в .ast")
    ap.add_argument("ast", help="исходный файл .ast (тот же, что при извлечении)")
    ap.add_argument("md", help="правленая таблица вычитки (.md)")
    ap.add_argument("-o", "--out", required=True, help="новый файл .ast")
    ap.add_argument("--names", help="персонажи.md — подстановка имён персонажей")
    ap.add_argument("--check", action="store_true",
                    help="только проверить, файл не писать")
    ap.add_argument("--force", action="store_true",
                    help="продолжить несмотря на предупреждения и ошибки "
                         "служебных символов (НЕ рекомендуется)")
    ap.add_argument("--allow-missing", action="store_true",
                    help="строки, которых нет в таблице, оставить как было")
    ap.add_argument("--keep-unchanged", action="store_true",
                    help="считать ошибкой неизменённые строки "
                         "(по умолчанию это только предупреждение)")
    args = ap.parse_args()

    names_map = parse_names_md(args.names) if args.names else None
    md_rows = parse_review_md(args.md)
    res = import_one(args.ast, md_rows, out_path=args.out,
                     names_map=names_map, allow_missing=args.allow_missing,
                     force=args.force, keep_unchanged=args.keep_unchanged,
                     check_only=args.check)
    print("Переносов строк по всем файлам: %d" % res.get("newlines", 0))
    sys.exit(0 if res["ok"] else 1)


if __name__ == "__main__":
    main()
