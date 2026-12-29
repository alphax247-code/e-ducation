"""Native-speaker review of the machine translations, without needing a developer in the loop.

  python3 tools/i18n_review.py export pt            writes tools/review/pt.csv  (open in any spreadsheet)
  python3 tools/i18n_review.py import pt FILE.csv   reads the corrected CSV into tools/reviewed/pt.json
  python3 tools/i18n_review.py status               how much of each language a person has checked
  python3 tools/i18n_review.py glossary             writes tools/review/glossary.csv: the school terms to keep consistent

The reviewer edits only the column "correction" (leave it empty when the machine text is fine, put the text in when it is not)
and may write OK in "status" for lines they confirmed. Then run python3 tools/build_i18n.py to rebuild the language files."""
import csv, json, os, re, sys

HERE = os.path.dirname(__file__)
sys.path.insert(0, HERE)
LANGS = ["pt", "es", "fr", "ar", "zh", "sw"]
GLOSSARY = ["Class", "Course", "Lesson", "Credits", "Wallet", "Board", "Director", "Vice-director", "Clerk", "Subject director", "Class director",
            "Teacher", "Student", "Guardian", "Report card", "Transcript", "Certificate", "Term", "Plan"]


def merged():
    import build_i18n  # noqa: F401  (rebuilding is harmless and keeps files current)
    from tr_core import CORE; from tr_more import MORE; from tr_rest import REST; from tr_v4 import V4; from tr_v5 import V5; from tr_v6 import V6
    return {**CORE, **MORE, **REST, **V4, **V5, **V6}


def paths(lang):
    os.makedirs(os.path.join(HERE, "review"), exist_ok=True); os.makedirs(os.path.join(HERE, "reviewed"), exist_ok=True)
    return os.path.join(HERE, "review", f"{lang}.csv"), os.path.join(HERE, "reviewed", f"{lang}.json"), os.path.join(HERE, "reviewed", f"{lang}.checked.json")


def export(lang):
    i = LANGS.index(lang)
    csv_path, rev_path, chk_path = paths(lang)
    reviewed = json.load(open(rev_path, encoding="utf-8")) if os.path.exists(rev_path) else {}
    checked = set(json.load(open(chk_path, encoding="utf-8"))) if os.path.exists(chk_path) else set()
    with open(csv_path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["english", "machine", "correction", "status"])
        for k, v in merged().items():
            w.writerow([k, reviewed.get(k, v[i]), "", "OK" if k in checked else ""])
    print("Wrote", csv_path, "- keep anything in {braces} exactly as it is.")


def load(lang, src):
    csv_path, rev_path, chk_path = paths(lang)
    base = merged()
    reviewed = json.load(open(rev_path, encoding="utf-8")) if os.path.exists(rev_path) else {}
    checked = set(json.load(open(chk_path, encoding="utf-8"))) if os.path.exists(chk_path) else set()
    bad = 0
    with open(src, newline="", encoding="utf-8-sig") as f:
        for row in csv.DictReader(f):
            k, fix, ok = row["english"], (row.get("correction") or "").strip(), (row.get("status") or "").strip().upper() == "OK"
            if k not in base:
                continue
            if fix:
                if set(re.findall(r"\{\w+\}", k)) != set(re.findall(r"\{\w+\}", fix)):
                    print("Placeholders differ, line not taken:", k[:60]); bad += 1; continue
                reviewed[k] = fix; checked.add(k)
            elif ok:
                checked.add(k)
    json.dump(reviewed, open(rev_path, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    json.dump(sorted(checked), open(chk_path, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(f"{len(reviewed)} corrections, {len(checked)} lines confirmed, {bad} refused. Now run: python3 tools/build_i18n.py")


def status():
    total = len(merged())
    for lang in LANGS:
        _, _, chk = paths(lang)
        n = len(json.load(open(chk, encoding="utf-8"))) if os.path.exists(chk) else 0
        print(f"{lang}: {n}/{total} checked by a person ({100 * n // total}%)")


def glossary():
    base = merged()
    with open(os.path.join(HERE, "review", "glossary.csv"), "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f); w.writerow(["english"] + LANGS)
        for term in GLOSSARY:
            w.writerow([term] + (base[term] if term in base else [""] * 6))
    paths("pt"); print("Wrote tools/review/glossary.csv")


if __name__ == "__main__":
    a = sys.argv[1:]
    if a[:1] == ["export"] and len(a) == 2 and a[1] in LANGS: export(a[1])
    elif a[:1] == ["import"] and len(a) == 3 and a[1] in LANGS: load(a[1], a[2])
    elif a[:1] == ["status"]: status()
    elif a[:1] == ["glossary"]: glossary()
    else: sys.exit(__doc__)
