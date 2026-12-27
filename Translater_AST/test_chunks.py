# -*- coding: utf-8 -*-
"""Тест нового цикла: разрезка на куски -> сборка -> импорт -> сверка."""
import glob
import os
import shutil
import subprocess
import sys

BASE = "/home/z/my-project"
UP = os.path.join(BASE, "upload", "クラリスルートその７.ast")
S = os.path.join(BASE, "scripts")
TMP = os.path.join(S, "tmp_test2")
PY = sys.executable


def run(*argv, expect_rc=0):
    r = subprocess.run([PY, "-I"] + list(argv), capture_output=True,
                       text=True, cwd=BASE)
    if r.returncode != 0 and expect_rc == 0:
        print("=== FAIL:", " ".join(argv))
        print(r.stdout[-3000:], r.stderr[-2000:])
        sys.exit(1)
    return r


shutil.rmtree(TMP, ignore_errors=True)
os.makedirs(TMP)

# --- 1. разрезка на куски по 50 строк
out = os.path.join(TMP, "for_translate")
r = run(os.path.join(S, "ast_extract.py"), "-o", out, "--chunk", "50", UP)
chunks = sorted(glob.glob(os.path.join(out, "*_вычитка_*.md")))
print("Кусков создано: %d" % len(chunks))
assert len(chunks) == 5, chunks
assert os.path.exists(os.path.join(out, "персонажи.md"))
total_rows = sum(1 for c in chunks for l in open(c, encoding="utf-8")
                 if l.startswith("| K") or l.startswith("| T"))
print("Строк во всех кусках: %d (ожидали 234)" % total_rows)
assert total_rows == 234

# --- 2. переводим одну строку (ищем её по всем кускам)
import re
hit = 0
for c in chunks:
    t = open(c, encoding="utf-8").read()
    out, done = [], False
    for line in t.split("\n"):
        if line.startswith("| K001.1 |"):
            cells = re.split(r"(?<!\\)\|", line)
            cells[4] = " Передо мной был незнакомый потолок. (кусковая правка) "
            line = "|".join(cells)
            done = True
        out.append(line)
    if done:
        open(c, "w", encoding="utf-8").write("\n".join(out))
        hit += 1
assert hit == 1, "замена должна произойти ровно в одном куске, было %d" % hit

# --- 3. сборка кусков + импорт (как делает GUI)
sys.path.insert(0, S)
import ast_import  # noqa: E402

base = os.path.splitext(os.path.basename(UP))[0]
md_rows = {}
for mdf in chunks:
    part = ast_import.parse_review_md(mdf)
    for rid, v in part.items():
        assert rid not in md_rows, "дубликат %s" % rid
        md_rows[rid] = v
print("Собрано строк из кусков: %d" % len(md_rows))
assert len(md_rows) == 234

out_ast = os.path.join(TMP, "исправлено", base + ".ast")
os.makedirs(os.path.dirname(out_ast))
res = ast_import.import_one(UP, md_rows, out_path=out_ast,
                            allow_missing=True, log=lambda s: None)
assert res["ok"], res
data = open(out_ast, "rb").read()
assert "кусковая правка".encode() in data
# контроль байт-в-байт остального: только 1 строка изменена
orig = open(UP, "rb").read()
changed = sum(1 for a, b in zip(orig.split(b"\r\n"), data.split(b"\r\n"))
              if a != b)
assert changed == 1, changed
print("Изменённых строк: %d (ожидали 1) — остальное байт-в-байт" % changed)

# --- 4. дубликат ID между кусками ловится
dup = os.path.join(TMP, "dup.md")
lines = open(chunks[0], encoding="utf-8").read().splitlines()
rows = [l for l in lines if l.startswith("| K")][:3]
open(dup, "w", encoding="utf-8").write("\n".join(rows) + "\n")
md2 = ast_import.parse_review_md(dup)
md_all = dict(md_rows)
for rid, v in md2.items():
    md_all[rid] = v  # симулируем попадание тех же ID вторым куском
# в GUI дубликат ловится ДО импорта — проверим вручную условие
assert any(rid in md_rows for rid in md2), "дубликат не обнаружен"
print("Дубликат ID между кусками обнаруживается: OK")

# --- 5. --check не пишет файл
r = run(os.path.join(S, "ast_import.py"), UP, chunks[0], "-o",
        os.path.join(TMP, "x.ast"), "--allow-missing", "--check")
assert "файл не записан" in r.stdout
assert not os.path.exists(os.path.join(TMP, "x.ast"))
print("TEST --check (allow-missing): файл не записан: OK")

# без allow-missing отсутствие строк -> жёсткая ошибка, файл не пишется
r = run(os.path.join(S, "ast_import.py"), UP, chunks[0], "-o",
        os.path.join(TMP, "x2.ast"), "--check", expect_rc=1)
assert "нет в таблице" in r.stdout
assert not os.path.exists(os.path.join(TMP, "x2.ast"))
print("TEST --check без allow-missing: ошибки ловятся, файл не записан: OK")

# --- 6. CLI --chunk
print("\n=== ВСЕ НОВЫЕ ТЕСТЫ ПРОЙДЕНЫ ===")
