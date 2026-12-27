# -*- coding: utf-8 -*-
"""Дамп русских значений нужных ID для составления словаря правок."""
import re, sys

WANT = {
    "for_translate/メルルートその１_вычитка.md": ["K033.1"],
    "for_translate/メルルートその５_вычитка.md": ["K230.1", "K236.1", "K311.1"],
    "for_translate/メルルートその７_вычитка.md": ["K151.1", "K302.1", "K313.1"],
    "for_translate/メルルートその１１_вычитка.md": ["K062.1", "K063.1", "K064.1", "K105.1"],
    "for_translate/メルルートその１２_r18_вычитка.md": ["K328.1", "K329.1", "K333.1"],
    "for_translate/メルルートその１３_вычитка.md": [
        "K020.1", "K632.1", "K642.1", "K647.1", "K663.1", "K673.1", "K677.1",
        "K684.1", "K694.1", "K716.1", "K732.1", "K740.1", "K742.1", "K760.1",
        "K761.1", "K776.1", "K790.1", "K823.1",
    ],
    "for_translate/メルルートその１４_エンド_вычитка.md": ["K003.1"],
    "for_translate/小町ルートその１_01_вычитка.md": ["K456.1"],
    "for_translate/小町ルートその２_вычитка.md": ["K144.1"],
}

for path, ids in WANT.items():
    want = set(ids)
    print("#" * 5, path)
    with open(path, encoding="utf-8") as f:
        for line in f:
            if not line.startswith("| K"):
                continue
            parts = [p.strip() for p in line.split("|")]
            # parts: ['', 'K062.1', 'Ruka (М)', 'яп', 'рус', 'кит', 'контекст', '']
            if parts[1] in want:
                ru = parts[4]
                print(f"{parts[1]}\t{ru!r}")
