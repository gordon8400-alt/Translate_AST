# -*- coding: utf-8 -*-
"""Общий парсер таблиц вычитки (формат ast_extract):

| ID | Автор | Японский (оригинал) | Русский (перевод) | Китайский (справка) | Контекст |

Используется всеми скриптами harness (check / merge / slim / stats).
"""
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HARNESS = os.path.dirname(os.path.abspath(__file__))
FOR_TRANSLATE = os.path.join(ROOT, 'for_translate')

if hasattr(sys.stdout, 'reconfigure'):
    sys.stdout.reconfigure(encoding='utf-8')

ROW_RE = re.compile(r'^\|\s*([A-Z]+\d+\.\d+)\s*\|')
# полноширинные цифры и знаки -> обычные
FULLWIDTH = str.maketrans('０１２３４５６７８９？！：；，。', '0123456789?!:;,.')
CJK_RE = re.compile(r'[\u3040-\u30ff\u31f0-\u31ff\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]')


def nfkc(s):
    return (s or '').translate(FULLWIDTH)


def split_row(line):
    """Разбить строку таблицы по неэкранированным `|` (экранирование: \\|)."""
    if not line.startswith('|'):
        return None
    cells, buf, i = [], [], 1
    while i < len(line):
        ch = line[i]
        if ch == '\\' and i + 1 < len(line) and line[i + 1] == '|':
            buf.append('\\|')
            i += 2
            continue
        if ch == '|':
            cells.append(''.join(buf).strip())
            buf = []
            i += 1
            continue
        buf.append(ch)
        i += 1
    tail = ''.join(buf).strip()
    if tail:
        cells.append(tail)
    return cells


def parse_file(path):
    """Список словарей-реплик файла (в порядке следования в таблице)."""
    rows = []
    with open(path, encoding='utf-8') as f:
        for lineno, line in enumerate(f, 1):
            line = line.rstrip('\r\n')
            if not ROW_RE.match(line):
                continue
            cells = split_row(line)
            if cells is None or len(cells) < 5:
                rows.append({'file': os.path.basename(path), 'path': path,
                             'line': lineno, 'id': '?', 'author': '?',
                             'ja': '', 'ru': '', 'zh': '', 'context': '',
                             'raw': line, 'bad': 'слишком мало колонок'})
                continue
            rows.append({
                'file': os.path.basename(path), 'path': path, 'line': lineno,
                'id': cells[0], 'author': cells[1], 'ja': cells[2],
                'ru': cells[3], 'zh': cells[4],
                'context': cells[5] if len(cells) > 5 else '',
                'raw': line, 'bad': None,
            })
    return rows


def all_md(folder=None):
    """Все таблицы *_вычитка*.md в папке (по умолчанию for_translate)."""
    folder = folder or FOR_TRANSLATE
    out = []
    for name in sorted(os.listdir(folder)):
        if name.endswith('_вычитка.md') or '_вычитка_' in name:
            out.append(os.path.join(folder, name))
    return out


def done_list():
    """Имена файлов из translation_done.txt."""
    p = os.path.join(ROOT, 'translation_done.txt')
    out = []
    if not os.path.exists(p):
        return out
    with open(p, encoding='utf-8') as f:
        for line in f:
            m = re.search(r'файл\s+(.+?)\s+переведен', line)
            if m:
                out.append(m.group(1).strip())
    return out


def mark_done(name):
    """Добавить файл в translation_done.txt (если строки ещё нет)."""
    p = os.path.join(ROOT, 'translation_done.txt')
    names = done_list()
    if name in names:
        return False
    with open(p, 'a', encoding='utf-8') as f:
        f.write(f'файл {name} переведен\n')
    return True


# --- имена персонажей -------------------------------------------------------

def load_names():
    """[(вариант_имени, русское_имя), ...] из персонажи.md.

    Варианты: японское, en, 简体中文, 繁體中文. Русское — из колонки
    «Имя для русской версии» (если заполнена).
    """
    path = os.path.join(ROOT, 'персонажи.md')
    pairs, ru_names = [], {}
    if not os.path.exists(path):
        return pairs, ru_names
    with open(path, encoding='utf-8') as f:
        for line in f:
            if not line.startswith('|'):
                continue
            c = split_row(line)
            if len(c) < 7 or not (c[4].strip().isdigit() if c[4].strip() else False):
                continue
            jp, en, cns, cnt, tw, ru = c[0], c[1], c[2], c[4], c[3], c[6]
            if not ru or ru == '—':
                continue
            for src in (jp, en, cns, tw):
                if src and src != '—' and len(src) >= 1:
                    pairs.append((src.strip(), ru.strip()))
            ru_names[ru.strip()] = jp.strip()
    return pairs, ru_names
