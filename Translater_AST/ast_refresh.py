# -*- coding: utf-8 -*-
"""
ast_refresh.py — «Обновить шапки и авторов»: перегенерирует шапку,
колонку «Автор» (пол), контекстный шлейф и глоссарий во ВСЕХ таблицах
вычитки, сохранив уже сделанные правки колонки «Русский (править)».

Когда запускать: после заполнения персонажи.md (пол, имена, обращения,
рассказчик) и, при желании, правки глоссарий.md в папке вычитки.

Использование:
    python ast_refresh.py -a ПАПКА_AST -m ПАПКА_ТАБЛИЦ
"""
import argparse
import glob
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from ast_extract import (get_dialogue_rows, build_context, write_review_md,
                         write_glossary_template, read_glossary,
                         parse_characters_md)                     # noqa: E402
from ast_import import parse_review_md                            # noqa: E402

COMMENT_RE = re.compile(r"<!-- ast_extract \| файл: (.+?) \| sha256: ([0-9a-f]+)")


def refresh_files(ast_files, md_folder, log=print):
    """Обновляет шапки/авторов/контекст во всех таблицах. Возвращает
    (обновлено_файлов, строк_с_правками, пропущено_файлов)."""
    os.makedirs(md_folder, exist_ok=True)
    glossary_path = os.path.join(md_folder, "глоссарий.md")
    write_glossary_template(glossary_path)
    glossary = read_glossary(glossary_path)

    chars_path = os.path.join(md_folder, "персонажи.md")
    chars_map = {}
    if os.path.exists(chars_path):
        chars_map = parse_characters_md(chars_path)
        log("персонажи.md: %d записей" % len(chars_map))
        if not any(info["пол"] in ("М", "Ж") or info["new"] or info["note"]
                   for info in chars_map.values()):
            log("!! В персонажи.md пока ничего не заполнено: справочник "
                "родов будет с пометками «пол не указан».")
    else:
        log("!! персонажи.md не найден в %s — справочник родов будет "
            "пустым" % md_folder)

    updated = edits_kept = skipped = 0
    for ast_path in ast_files:
        base = os.path.splitext(os.path.basename(ast_path))[0]
        md_files = sorted(glob.glob(os.path.join(
            md_folder, base + "_вычитка*.md")))
        if not md_files:
            continue  # служебный файл или ещё не извлечён
        try:
            rows, names, fname, sha = get_dialogue_rows(ast_path)
        except Exception as e:  # noqa: BLE001
            log("!! %s: ошибка чтения .ast (%r) — пропуск" % (base, e))
            skipped += 1
            continue
        if not rows:
            log("%s — служебный файл, пропуск" % base)
            skipped += 1
            continue

        # sha в комментариях таблиц должен совпадать с текущим .ast
        shas = set()
        for mdf in md_files:
            head = open(mdf, "r", encoding="utf-8").readline()
            m = COMMENT_RE.search(head)
            if m:
                shas.add(m.group(2))
        if shas and sha[:16] not in {s[:16] for s in shas}:
            log("!! %s: .ast изменился с момента извлечения — обновление "
                "ШАПОК пропущено (таблицы могли стать чужими)" % base)
            skipped += 1
            continue

        # существующие правки «Русский (править)»
        edits = {}          # id -> ru_из_таблицы
        ja_check = {}       # id -> ja_из_таблицы (для валидации)
        first_chunk_rows = 0
        for pi, mdf in enumerate(md_files, 1):
            part = parse_review_md(mdf)
            if pi == 1:
                first_chunk_rows = len(part)
            for rid, (ja_md, ru_md) in part.items():
                if rid in edits:
                    log("!! %s: дубликат ID %s в кусках — пропуск файла"
                        % (base, rid))
                    edits = None
                    break
                edits[rid] = ru_md
                ja_check[rid] = ja_md
            if edits is None:
                break
        if edits is None:
            skipped += 1
            continue

        kept = 0
        for r in rows:
            rid = r["id"]
            if rid in edits:
                if ja_check[rid] == r["ja"]:
                    if edits[rid] != r["ru"]:
                        r["ru"] = edits[rid]
                        kept += 1
                else:
                    log("!! %s %s: японский текст в таблице не совпадает "
                        "с .ast — правка этой строки НЕ применена"
                        % (base, rid))

        ctxs = build_context(rows)
        if len(md_files) > 1 and first_chunk_rows > 0:
            n = max(1, first_chunk_rows)
            parts = [rows[i:i + n] for i in range(0, len(rows), n)]
            ctx_parts = [ctxs[i:i + n] for i in range(0, len(ctxs), n)]
            for pi, part in enumerate(parts, 1):
                out_md = os.path.join(
                    md_folder, "%s_вычитка_%02dиз%02d.md"
                    % (base, pi, len(parts)))
                write_review_md(out_md, part, fname, sha,
                                part_no=pi, part_total=len(parts),
                                chars_map=chars_map, glossary=glossary,
                                context=ctx_parts[pi - 1])
        else:
            out_md = os.path.join(md_folder, base + "_вычитка.md")
            write_review_md(out_md, rows, fname, sha, chars_map=chars_map,
                            glossary=glossary, context=ctxs)
        updated += 1
        edits_kept += kept
        log("%s: шапка/авторы/контекст обновлены, правок сохранено %d"
            % (base, kept))

    log("-" * 60)
    log("Итого: обновлено таблиц %d (файлов с правками сохранено %d "
        "строк правок), пропущено %d" % (updated, edits_kept, skipped))
    return updated, edits_kept, skipped


def main():
    ap = argparse.ArgumentParser(
        description="Обновление шапок/авторов/контекста таблиц вычитки")
    ap.add_argument("-a", "--astdir", required=True,
                    help="папка с файлами .ast")
    ap.add_argument("-m", "--mddir", required=True,
                    help="папка с таблицами вычитки (for_translate)")
    args = ap.parse_args()

    ast_files = []
    for pat in ("*.ast", "*/*.ast", "*/*/*.ast"):
        ast_files.extend(glob.glob(os.path.join(args.astdir, pat)))
    ast_files = sorted(set(ast_files))
    if not ast_files:
        sys.exit("В %s не найдено файлов .ast" % args.astdir)
    refresh_files(ast_files, args.mddir)


if __name__ == "__main__":
    main()
