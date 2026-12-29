# -*- coding: utf-8 -*-
"""
astlib.py — парсер Lua-подобного формата .ast (файлы сценария игры).

Формат: корень ast={ ... }, внутри блоки {...} со вложенными таблицами,
строки в двойных кавычках, числа, ключи name=..., [1]=... и т.д.
Все строки файла в UTF-8, переводы строк CRLF.

Парсер строит дерево значений И запоминает абсолютные смещения (в символах
декодированной строки) каждой строковой литералы — это позволяет при импорте
заменить только нужные строки, не трогая остальной байтовый поток.
"""
import re
import json


class AstParseError(Exception):
    pass


class StrLit:
    """Одна строковая литерала в файле."""
    __slots__ = ("value", "start", "end", "path")
    # start/end — смещения строки в тексте файла (включая кавычки);
    # path — адрес в дереве, например ('ast', 'text', ('idx', 5), 'en', ('idx', 0))

    def __init__(self, value, start, end):
        self.value = value
        self.start = start  # смещение открывающей кавычки
        self.end = end      # смещение ЗА закрывающей кавычкой
        self.path = ()      # заполняется парсером

    def __repr__(self):
        return "StrLit(%r, %d..%d, path=%r)" % (self.value, self.start,
                                                self.end, self.path)


def tokenize(text):
    """Разбивает текст файла на токены: строки, числа, идентификаторы, символы."""
    tokens = []  # (kind, value, start, end)
    i, n = 0, len(text)
    while i < n:
        c = text[i]
        if c in " \t\r\n":
            i += 1
            continue
        if c == '"':
            j = i + 1
            buf = []
            while j < n:
                ch = text[j]
                if ch == "\\" and j + 1 < n:
                    nxt = text[j + 1]
                    mapping = {"n": "\n", "t": "\t", '"': '"', "\\": "\\",
                               "'": "'", "r": "\r"}
                    buf.append(mapping.get(nxt, nxt))
                    j += 2
                    continue
                if ch == '"':
                    break
                buf.append(ch)
                j += 1
            else:
                raise AstParseError("Незакрытая строка на смещении %d" % i)
            tokens.append(("str", "".join(buf), i, j + 1))
            i = j + 1
            continue
        if c.isdigit() or (c == "-" and i + 1 < n and text[i + 1].isdigit()):
            m = re.match(r"-?\d+(\.\d+)?", text[i:])
            val = m.group(0)
            tokens.append(("num", float(val) if "." in val else int(val),
                           i, i + len(val)))
            i += len(val)
            continue
        if c.isalpha() or c == "_":
            m = re.match(r"[A-Za-z_][A-Za-z_0-9]*", text[i:])
            tokens.append(("id", m.group(0), i, i + len(m.group(0))))
            i += m.end()
            continue
        if c == "[":
            m = re.match(r"\[(\d+)\]", text[i:])
            if m:  # ключ вида [12]
                tokens.append(("idxkey", int(m.group(1)), i, i + m.end()))
                i += m.end()
                continue
            tokens.append(("punct", c, i, i + 1))
            i += 1
            continue
        if c in "{}=,:":
            tokens.append(("punct", c, i, i + 1))
            i += 1
            continue
        raise AstParseError("Неожиданный символ %r на смещении %d" % (c, i))
    return tokens


def parse_tokens(tokens):
    """Строит дерево. Таблица {} -> dict (если есть ключи) или list (если нет).
    Возвращает (value, все_строковые_литералы_плоским_списком)."""
    literals = []

    def parse_table(pos, path):
        # tokens[pos] == '{'
        assert tokens[pos][0] == "punct" and tokens[pos][1] == "{"
        pos += 1
        entries = []      # (key_or_None, value)
        keyed = False
        idx_counter = 0
        while True:
            if pos >= len(tokens):
                raise AstParseError("Неожиданный конец файла внутри { }")
            kind, val, s, e = tokens[pos]
            if kind == "punct" and val == "}":
                pos += 1
                break
            if kind == "punct" and val == ",":
                pos += 1
                continue
            # возможные формы: key=value | [N]=value | value
            key = None
            if kind == "id" and pos + 1 < len(tokens) and \
               tokens[pos + 1][0] == "punct" and tokens[pos + 1][1] == "=":
                key = val
                pos += 2
                keyed = True
            elif kind == "idxkey" and pos + 1 < len(tokens) and \
                 tokens[pos + 1][0] == "punct" and tokens[pos + 1][1] == "=":
                key = ("idx", val)
                idx_counter = max(idx_counter, val + 1)
                pos += 2
                keyed = True
            value, pos = parse_value(pos, path + (key if key is not None
                                                  else ("idx", idx_counter),))
            if key is None:
                idx_counter += 1
            entries.append((key, value))
        if not keyed:
            return [v for _, v in entries], pos
        d = {}
        for k, v in entries:
            if k is None:
                d[("idx", len(d))] = v  # безымянные элементы в смешанной таблице
            else:
                d[k] = v
        return d, pos

    def parse_value(pos, path):
        kind, val, s, e = tokens[pos]
        if kind == "str":
            lit = StrLit(val, s, e)
            lit.path = path
            literals.append(lit)
            return val, pos + 1
        if kind == "num":
            return val, pos + 1
        if kind == "punct" and val == "{":
            return parse_table(pos, path)
        raise AstParseError("Ожидалось значение, получено %r на смещении %d"
                            % (val, s))

    def parse_top(pos):
        # верхний уровень файла: набор key=value (на практике один ast={...})
        d = {}
        while pos < len(tokens):
            kind, val, s, e = tokens[pos]
            if kind == "id" and pos + 1 < len(tokens) and \
               tokens[pos + 1][0] == "punct" and tokens[pos + 1][1] == "=":
                key = val
                pos += 2
            else:
                raise AstParseError("Неожиданный токен %r на смещении %d"
                                    % (val, s))
            value, pos = parse_value(pos, (key,))
            d[key] = value
        return d, pos

    root, pos = parse_top(0)
    if pos != len(tokens):
        raise AstParseError("Лишние данные после конца корневой таблицы: "
                            "токен %r" % (tokens[pos][1],))
    return root, literals


def parse_ast(path):
    """Читает файл .ast и возвращает (дерево, литералы, исходный_текст)."""
    with open(path, "rb") as f:
        raw = f.read()
    text = raw.decode("utf-8")
    tokens = tokenize(text)
    root, literals = parse_tokens(tokens)
    return root, literals, text


# ---------------- работа со структурой текстовых блоков ----------------

def get_text_blocks(root):
    """Возвращает таблицу text={...} корневого ast.

    Блоки текста хранятся с ключами ('idx', N) — в порядке следования."""
    if not isinstance(root, dict):
        raise AstParseError("Корень файла — не таблица")
    if "ast" not in root:
        raise AstParseError("Не найден корневой ключ ast=")
    inner = root["ast"]
    if isinstance(inner, dict) and isinstance(inner.get("text"), dict):
        return inner["text"]
    if isinstance(inner, list):
        blocks = inner
    elif isinstance(inner, dict):
        # смешанная таблица: безымянные блоки + ключи crc/lang
        blocks = [v for k, v in inner.items() if k == ("idx", None) or
                  (isinstance(k, tuple) and k[0] == "idx")]
        if not blocks:
            blocks = list(inner.values())
    else:
        raise AstParseError("ast={...} — не список блоков")
    for block in blocks:
        if isinstance(block, dict) and "text" in block and \
           isinstance(block["text"], dict):
            return block["text"]
    raise AstParseError("Не найден блок text={...}")


def block_strings(block):
    """Плоский список строк реплики одного блока: все страницы ja/en/cn/tw
    разворачиваются в один порядок (страница, строка)."""
    out = {}
    for lang in ("ja", "en", "cn", "tw"):
        seq = []
        pages = block.get(lang, [])
        if isinstance(pages, list):
            for page in pages:
                if isinstance(page, list):
                    seq.extend(page)
                else:
                    seq.append(page)
        out[lang] = seq
    return out


def find_literal_for(literals, value, used_offsets):
    """Находит смещение литералы с данным значением (первую неиспользованную)."""
    for lit in literals:
        if lit.value == value and lit.start not in used_offsets:
            used_offsets.add(lit.start)
            return lit
    return None


def literals_by_path(literals):
    """Словарь: путь в дереве -> StrLit. Пути уникальны для каждой литералы."""
    out = {}
    for lit in literals:
        if lit.path in out:
            raise AstParseError("Дублирующийся путь литералы: %r" % (lit.path,))
        out[lit.path] = lit
    return out


def apply_patches(text, patches):
    """patches: список (start, end, new_text) — применяется к тексту."""
    patches = sorted(patches, key=lambda p: p[0])
    for a, b in zip(patches, patches[1:]):
        if a[1] > b[0]:
            raise ValueError("Пересечение патчей %d..%d и %d..%d"
                             % (a[0], a[1], b[0], b[1]))
    out, last = [], 0
    for start, end, new in patches:
        out.append(text[last:start])
        out.append(new)
        last = end
    out.append(text[last:])
    return "".join(out)


def lua_escape(s):
    """Экранирование строки для вставки в файл.

    Настоящие переводы строки (\\n, \\r) превращаются обратно в
    escape-последовательность из двух символов «backslash + n» —
    сырой 0x0A внутри строкового литерала .ast обрывает парсер игры.
    Порядок важен: бэкслеши удваиваются первыми, поэтому вставляемый
    «\\n» не будет повторно экранирован."""
    s = s.replace("\\", "\\\\").replace('"', '\\"')
    s = (s.replace("\r\n", "\\n")
          .replace("\n", "\\n")
          .replace("\r", "\\n"))
    return '"' + s + '"'


if __name__ == "__main__":
    import sys
    root, lits, text = parse_ast(sys.argv[1])
    print("Литерал строк:", len(lits))
    blocks = get_text_blocks(root)
    print("Текстовых блоков:", len(blocks))
