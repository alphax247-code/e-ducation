"""Builds static/i18n/<lang>.json from the three dictionaries. Run: python3 tools/build_i18n.py"""
import json, os, re, sys
sys.path.insert(0, os.path.dirname(__file__))
from tr_core import CORE
from tr_more import MORE
from tr_rest import REST
from tr_v4 import V4
from tr_v5 import V5
from tr_v6 import V6
LANGS = ["pt", "es", "fr", "ar", "zh", "sw"]
merged = {**CORE, **MORE, **REST, **V4, **V5, **V6}
for k, v in merged.items():
    assert len(v) == 6, k
    for i, x in enumerate(v):
        assert set(re.findall(r"\{\w+\}", k)) == set(re.findall(r"\{\w+\}", x)), (k, LANGS[i])
out = os.path.join(os.path.dirname(__file__), "..", "static", "i18n")
for i, code in enumerate(LANGS):
    table = {k: v[i] for k, v in merged.items()}
    rev = os.path.join(os.path.dirname(__file__), "reviewed", f"{code}.json")      # native-speaker corrections win over machine text
    if os.path.exists(rev):
        for k, x in json.load(open(rev, encoding="utf-8")).items():
            if k in table and set(re.findall(r"\{\w+\}", k)) == set(re.findall(r"\{\w+\}", x)):
                table[k] = x
            else:
                print("skipped reviewed entry (unknown key or placeholders differ):", code, k[:50])
    json.dump(table, open(f"{out}/{code}.json", "w"), ensure_ascii=False, indent=0)
print(len(merged), "strings x", len(LANGS), "languages")
