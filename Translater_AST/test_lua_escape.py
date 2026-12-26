# -*- coding: utf-8 -*-
"""Регрессионный тест бага «сырой перенос строки внутри литерала .ast».

Баг: md_unescape_cell превращал «\\n» таблицы в настоящий 0x0A,
lua_escape не возвращал его в escape-последовательность, и в .ast
внутри строкового литерала оказывался сырой перевод строки — парсер
игры на этом падал (например, 第１話・『冷酷なる無法者』その１_01.ast).
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from astlib import lua_escape, apply_patches
from ast_extract import md_unescape_cell


def test_unescape():
    assert md_unescape_cell("абв\\nгде") == "абв\nгде"
    assert md_unescape_cell("труба \\| внутри") == "труба | внутри"
    assert md_unescape_cell("двойной \\\\n остаётся") == "двойной \\n остаётся"
    print("test_unescape: OK")


def test_lua_escape_no_raw_newline():
    # настоящий перенос -> escape-последовательность «backslash + n»
    esc = lua_escape("Стоило войти.\nДальше — больше.")
    assert esc == '"Стоило войти.\\nДальше — больше."', repr(esc)
    assert "\n" not in esc
    # \\r тоже
    assert lua_escape("a\rb") == '"a\\nb"', repr(lua_escape("a\rb"))
    assert lua_escape("a\r\nb") == '"a\\nb"', repr(lua_escape("a\r\nb"))
    # прочие экранирования не сломались
    assert lua_escape('он сказал "привет"\\н') == \
        '"он сказал \\"привет\\"\\\\н"', repr(lua_escape('он сказал "привет"\\н'))
    # и \n, и \" и \\ одновременно
    mixed = 'строка\\с бэкслешем\n"в кавычках"\nконец'
    esc = lua_escape(mixed)
    assert "\n" not in esc and esc.startswith('"') and esc.endswith('"')
    print("test_lua_escape_no_raw_newline: OK")


def test_patch_pipeline():
    # имитация импорта: литерал в файле с \\n заменяется правкой с \\n
    text = ('name={\nen={\n"старый текст с \\n переносом",\n},\n}\n'
            "tail\n")
    start = text.index('"старый')
    end = text.index('"', start + 1) + 1
    ru = md_unescape_cell("новая строка один\\nстрока два")   # -> реальный \n
    new_text = apply_patches(text, [(start, end, lua_escape(ru))])
    assert new_text.count("\n") == text.count("\n"), \
        "число сырых \\n изменилось — регрессия!"
    assert "\\n".encode() in new_text.encode()
    assert "новая строка один\\nстрока два".encode() in new_text.encode()
    print("test_patch_pipeline: OK")


if __name__ == "__main__":
    test_unescape()
    test_lua_escape_no_raw_newline()
    test_patch_pipeline()
    print("ВСЕ ТЕСТЫ ПРОЙДЕНЫ")
