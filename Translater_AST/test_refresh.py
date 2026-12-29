# -*- coding: utf-8 -*-
"""Тест контекстного шлейфа, глоссария, справочника родов и ast_refresh."""
import glob
import os
import shutil
import sys

BASE = "/home/z/my-project"
S = os.path.join(BASE, "scripts")
TMP = os.path.join(S, "tmp_test4")
UP = os.path.join(BASE, "upload")
SRC = os.path.join(UP, "クラリスルートその７.ast")
sys.path.insert(0, S)

from ast_extract import (extract_files, parse_characters_md,    # noqa: E402
                         read_glossary)
from ast_refresh import refresh_files                           # noqa: E402
from ast_import import parse_review_md, import_one              # noqa: E402

shutil.rmtree(TMP, ignore_errors=True)
out = os.path.join(TMP, "for_translate")

# --- 1. извлечение с контекстом и глоссарием (куски по 100)
extract_files([SRC], out, chunk_size=100, log=lambda s: None)
c1, c2 = (os.path.join(out, f) for f in
          ("クラリスルートその７_вычитка_01из03.md",
           "クラリスルートその７_вычитка_02из03.md"))
t1, t2 = open(c1, encoding="utf-8").read(), open(c2, encoding="utf-8").read()
assert "Контекст (2 предыдущие реплики)" in t1 and "Контекст" in t2
assert ("| ID | Автор | Японский (оригинал) | Русский (перевод, "
        "заполнить) | Китайский (справка) | Контекст (2 предыдущие "
        "реплики) |") in t1
assert "| 見知らぬ天井が目の前にあった。 |  |" in t1  # колонка перевода пуста
assert "Глоссарий и обязательные правила" in t1
assert os.path.exists(os.path.join(out, "глоссарий.md"))
# у первой строки куска 2 шлейф = последние строки куска 1
first_data_row_c2 = [l for l in t2.splitlines() if l.startswith("| K")][0]
last_id_c1 = [l for l in t1.splitlines() if l.startswith("| K")][-1].split("|")[1].strip()
assert last_id_c1 in first_data_row_c2, (last_id_c1, first_data_row_c2[:120])
print("1. Контекст есть и переходит через границу кусков: OK "
      "(%s -> контекст %s…)" % (first_data_row_c2.split("|")[1].strip(),
                                last_id_c1))

# --- 2. пользователь заполняет персонажи.md и правит 2 строки
t = open(os.path.join(out, "персонажи.md"), encoding="utf-8").read()
lines = t.splitlines()
new_lines = []
for ln in lines:
    if ln.startswith("| （рассказчик）"):
        ln = ("| （рассказчик） | — | — | — | — | М | Ruka | "
              "повествование от первого лица, разговорный стиль |")
    elif ln.startswith("| ルカ |"):
        ln = ln.replace(" | ? |  |", " | М |  | обращается к Кларис на «ты», "
                        "грубовато |")
    elif ln.startswith("| ストライコス |"):
        ln = ln.replace(" | ? |  |", " | Ж |  | обращается к Руке «Вы»/"
                        "«сэмпай» (в китайской колонке 前辈) |")
    new_lines.append(ln)
open(os.path.join(out, "персонажи.md"), "w", encoding="utf-8").write(
    "\n".join(new_lines) + "\n")

chars = parse_characters_md(os.path.join(out, "персонажи.md"))
assert chars["（рассказчик）"]["пол"] == "М", chars
assert chars["ルカ"]["пол"] == "М" and "«ты»" in chars["ルカ"]["note"]
assert chars["ストライコス"]["пол"] == "Ж"
print("2. персонажи.md читается: рассказчик=%s, ルカ=%s, ストライコス=%s"
      % (chars["（рассказчик）"], chars["ルカ"], chars["ストライコス"]))

import re
def _fill(path, rid, ru):
    tx = open(path, encoding="utf-8").read()
    done = False
    res = []
    for line in tx.split("\n"):
        if line.startswith("| %s |" % rid):
            cells = re.split(r"(?<!\\)\|", line)
            cells[4] = " %s " % ru
            line = "|".join(cells)
            done = True
        res.append(line)
    assert done, (path, rid)
    open(path, "w", encoding="utf-8").write("\n".join(res))

_fill(c1, "K001.1", "Передо мной был НОВЫЙ потолок. (правка 1)")
glo = os.path.join(out, "глоссарий.md")
open(glo, "a", encoding="utf-8").write("\n## Пользовательское\n"
                                       "- ピクシー = пикси, женский род.\n")

# --- 3. обновление шапок
upd, kept, skip = refresh_files([SRC], out, log=lambda s: None)
assert upd == 1 and kept == 1 and skip == 0, (upd, kept, skip)
t1 = open(c1, encoding="utf-8").read()
t2 = open(c2, encoding="utf-8").read()
assert "правка 1" in t1
assert "Справочник родов и обращений для этого файла" in t1
assert "от первого лица от имени **Ruka (М)**" in t1
assert "— [Рассказчик: Ruka (М)]" in t1
assert "| Ruka (М) |" in t1
both = t1 + t2
assert "| Strichoss (Ж) |" in both
assert "обращается к Руке «Вы»/«сэмпай»" in both  # примечание в справочнике
assert "пол не указан" in t1  # Сагамивара без данных
assert "## Пользовательское" in t1 and "Пользовательское" in t2
assert "Глоссарий и обязательные правила" in t2
# правки не потерялись, остальные строки на месте
rows1 = parse_review_md(c1)
assert len(rows1) == 100, len(rows1)
rid1 = [rid for rid, (j, r) in rows1.items()
        if "правка 1" in r]
assert len(rid1) == 1
print("3. Обновление шапок: справочник, пол авторов, рассказчик, "
      "глоссарий, правка сохранена: OK")

# --- 4. импорт после обновления
md_rows = {}
for mdf in sorted(glob.glob(os.path.join(out, "*_вычитка*.md"))):
    for rid, v in parse_review_md(mdf).items():
        assert rid not in md_rows
        md_rows[rid] = v
assert len(md_rows) == 234
out_ast = os.path.join(TMP, "исправлено", "クラリスルートその７.ast")
os.makedirs(os.path.dirname(out_ast))
res = import_one(SRC, md_rows, out_path=out_ast, log=lambda s: None)
assert res["ok"] and res["replaced"] == 1, res
orig = open(SRC, "rb").read()
new = open(out_ast, "rb").read()
changed = sum(1 for a, b in zip(orig.split(b"\r\n"), new.split(b"\r\n"))
              if a != b)
assert changed == 1, changed
print("4. Импорт после обновления: 1 правка, остальное байт-в-байт: OK")

# --- 5. глоссарий не дублируется при повторном обновлении
refresh_files([SRC], out, log=lambda s: None)
t1 = open(c1, encoding="utf-8").read()
assert t1.count("## Пользовательское") == 1
assert t1.count("Глоссарий и обязательные правила") == 1
print("5. Повторное обновление: глоссарий не задублирован: OK")

# --- 6. пересоздание списка персонажей сохраняет заполненные колонки
from ast_extract import extract_files as _ef                      # noqa: E402
_ef([SRC], out, chunk_size=100, log=lambda s: None)
p = open(os.path.join(out, "персонажи.md"), encoding="utf-8").read()
assert " | М |  | обращается к Кларис на «ты»" in p
assert "| （рассказчик） | — | — | — | — | М | Ruka |" in p
assert "обращается к Руке «Вы»/«сэмпай»" in p
assert "？？？" not in p          # заглушки отфильтрованы
assert "имя в игре меняется по сценам" not in p  # тут варианты одни
print("6. Пересоздание персонажи.md сохраняет заполнение, ？？？ "
      "отфильтрованы: OK")

shutil.rmtree(TMP, ignore_errors=True)
print("=== ВСЕ ТЕСТЫ ШАПОК/КОНТЕКСТА ПРОЙДЕНЫ ===")
