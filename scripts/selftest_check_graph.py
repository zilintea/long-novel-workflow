#!/usr/bin/env python3
"""Self-test for scripts/check_graph.py (v2.5.1). Stdlib only, no model,
no network: builds throwaway book fixtures in a temp dir and asserts
each G-rule fires (or does not fire) as specified in docs/GRAPH.md.
Usage: python3 scripts/selftest_check_graph.py  (exit 0 = all pass)
"""
import json
import os
import shutil
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import check_graph as cg  # noqa: E402

PASSED = 0


def ok(name, cond):
    global PASSED
    if not cond:
        raise AssertionError(f"selftest FAILED: {name}")
    PASSED += 1
    print(f"  ok: {name}")


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


def write_json(path, data):
    write(path, json.dumps(data, ensure_ascii=False, indent=2) + "\n")


def make_book(root, n_chapters=3, characters=None, relations=None,
              events=None, knows=None, ledger=None):
    """Minimal book: 3 one-line chapters, bible + state files."""
    characters = characters if characters is not None else (
        "# Characters\n\n## 阿甲\n\n- Age 30.\n\n## 阿乙\n\n- Age 28.\n\n")
    relations = relations if relations is not None else {"version": 1, "relations": []}
    events = events if events is not None else {"version": 1, "events": []}
    knows = knows if knows is not None else (
        "# Knows Lists\n\n## 阿甲\n\n- Knows the plan (chapter 1).\n\n"
        "## 阿乙\n\n- Knows the plan (chapter 1).\n\n")
    ledger = ledger if ledger is not None else (
        "# Foreshadowing Ledger\n\n- F01 | planted: 1 | payoff_due: 5 | "
        "status: open | thread: the plan\n")
    write(os.path.join(root, "bible", "characters.md"), characters)
    write(os.path.join(root, "state", "foreshadowing.md"), ledger)
    write(os.path.join(root, "state", "knows.md"), knows)
    write(os.path.join(root, "state", "summary.md"), "# Summary\n")
    write(os.path.join(root, "state", "timeline.md"), "# Timeline\n")
    write(os.path.join(root, "state", "progress.md"),
          "".join(f"- committed: {i}\n" for i in range(1, n_chapters + 1)))
    write_json(os.path.join(root, "state", "relations.json"), relations)
    write_json(os.path.join(root, "state", "events.json"), events)
    for i in range(1, n_chapters + 1):
        write(os.path.join(root, "chapters", f"{i:03d}.md"),
              f"---\nchapter: {i}\ntitle: 第{i}章\ncharacters: 阿甲, 阿乙\n"
              f"foreshadowing_planted: -\nforeshadowing_paid: -\n---\n\n正文。\n")
    return root


def run(book):
    return cg.check_book(book)


def main():
    tmp = tempfile.mkdtemp(prefix="selftest_graph_")
    try:
        # 1. Valid minimal graph passes.
        book = make_book(os.path.join(tmp, "valid"), relations={
            "version": 1, "relations": [
                {"from": "阿甲", "to": "阿乙", "type": "盟友",
                 "detail": "一起做局", "since_chapter": 1, "status": "active"}]},
            events={"version": 1, "events": [
                {"id": "E01", "chapter": 1, "day": 1, "time": "上午",
                 "place": "茶馆", "participants": ["阿甲"],
                 "summary": "阿甲定下计划", "cause": "—",
                 "effect": "F01 立项", "foreshadowing": ["F01"]}]})
        failures, warnings, _ = run(book)
        ok("valid graph passes", not failures)

        # 2. G1: relation points at an unregistered person.
        book = make_book(os.path.join(tmp, "g1"), relations={
            "version": 1, "relations": [
                {"from": "阿甲", "to": "阿丙", "type": "盟友",
                 "since_chapter": 1, "status": "active"}]})
        failures, _, _ = run(book)
        ok("G1 dangling relation person fails",
           any("G1" in f and "阿丙" in f for f in failures))

        # 3. G1: event cites an unknown thread.
        book = make_book(os.path.join(tmp, "g1b"), events={
            "version": 1, "events": [
                {"id": "E01", "chapter": 1, "day": 1, "place": "茶馆",
                 "participants": ["阿甲"], "summary": "x", "cause": "—",
                 "effect": "y", "foreshadowing": ["F99"]}]})
        failures, _, _ = run(book)
        ok("G1 dangling foreshadowing fails",
           any("G1" in f and "F99" in f for f in failures))

        # 4. G2: father 5 years older than his son.
        book = make_book(os.path.join(tmp, "g2"), characters=(
            "# Characters\n\n## 阿父\n\n- Age 30.\n\n## 阿子\n\n- Age 25.\n\n"),
            knows="# Knows Lists\n\n## 阿父\n\n- Knows the plan (chapter 1).\n\n"
                  "## 阿子\n\n- Knows the plan (chapter 1).\n\n",
            relations={"version": 1, "relations": [
                {"from": "阿父", "to": "阿子", "type": "血缘",
                 "detail": "父子：阿父是阿子的父亲",
                 "since_chapter": 1, "status": "active"}]})
        failures, _, _ = run(book)
        ok("G2 parent age inversion fails",
           any("G2" in f for f in failures))

        # 4a. G2 (v2.5.1): junior -> senior edge, both ages stated, gap
        # enough — the sample book's own wording ("祖孙：阿爷是阿子的爷爷").
        # Old code assumed `from` was senior and would fail this.
        book = make_book(os.path.join(tmp, "g2a"), characters=(
            "# Characters\n\n## 阿子\n\n- Age 25.\n\n## 阿爷\n\n- Age 70.\n\n"),
            knows="# Knows Lists\n\n## 阿子\n\n- Knows the plan (chapter 1).\n\n"
                  "## 阿爷\n\n- Knows the plan (chapter 1).\n\n",
            relations={"version": 1, "relations": [
                {"from": "阿子", "to": "阿爷", "type": "血缘",
                 "detail": "祖孙：阿爷是阿子的爷爷",
                 "since_chapter": 1, "status": "active"}]})
        failures, _, _ = run(book)
        ok("G2 junior-to-senior edge with stated ages passes",
           not any("G2" in f for f in failures))

        # 4b. G2 (v2.5.1): the other wording — "阿子的爷爷是阿爷".
        book = make_book(os.path.join(tmp, "g2b"), characters=(
            "# Characters\n\n## 阿子\n\n- Age 25.\n\n## 阿爷\n\n- Age 70.\n\n"),
            knows="# Knows Lists\n\n## 阿子\n\n- Knows the plan (chapter 1).\n\n"
                  "## 阿爷\n\n- Knows the plan (chapter 1).\n\n",
            relations={"version": 1, "relations": [
                {"from": "阿子", "to": "阿爷", "type": "血缘",
                 "detail": "阿子的爷爷是阿爷",
                 "since_chapter": 1, "status": "active"}]})
        failures, _, _ = run(book)
        ok("G2 'X 的爷爷是 Y' wording passes",
           not any("G2" in f for f in failures))

        # 4c. G2 (v2.5.1): senior -> junior edge, gap too small — still
        # fails, and the message names the senior side.
        book = make_book(os.path.join(tmp, "g2c"), characters=(
            "# Characters\n\n## 阿爷\n\n- Age 40.\n\n## 阿子\n\n- Age 25.\n\n"),
            knows="# Knows Lists\n\n## 阿爷\n\n- Knows the plan (chapter 1).\n\n"
                  "## 阿子\n\n- Knows the plan (chapter 1).\n\n",
            relations={"version": 1, "relations": [
                {"from": "阿爷", "to": "阿子", "type": "血缘",
                 "detail": "祖孙：阿爷是阿子的爷爷",
                 "since_chapter": 1, "status": "active"}]})
        failures, _, _ = run(book)
        ok("G2 senior-to-junior edge with small gap fails",
           any("G2" in f and "阿爷" in f and "阿子" in f for f in failures))

        # 4d. G2 (v2.5.1): detail names no senior — falls back to the old
        # assumption (from = senior) and says so in the message.
        book = make_book(os.path.join(tmp, "g2d"), characters=(
            "# Characters\n\n## 阿父\n\n- Age 30.\n\n## 阿子\n\n- Age 25.\n\n"),
            knows="# Knows Lists\n\n## 阿父\n\n- Knows the plan (chapter 1).\n\n"
                  "## 阿子\n\n- Knows the plan (chapter 1).\n\n",
            relations={"version": 1, "relations": [
                {"from": "阿父", "to": "阿子", "type": "血缘",
                 "detail": "父子",
                 "since_chapter": 1, "status": "active"}]})
        failures, _, _ = run(book)
        ok("G2 no senior in detail falls back to edge direction",
           any("G2" in f and "assumed from edge direction" in f
               for f in failures))

        # 5. G3: same person, same day, same time slot, two places.
        book = make_book(os.path.join(tmp, "g3"), events={
            "version": 1, "events": [
                {"id": "E01", "chapter": 1, "day": 1, "time": "上午",
                 "place": "茶馆", "participants": ["阿甲"], "summary": "x",
                 "cause": "—", "effect": "y", "foreshadowing": []},
                {"id": "E02", "chapter": 2, "day": 1, "time": "上午",
                 "place": "码头", "participants": ["阿甲"], "summary": "x",
                 "cause": "E01", "effect": "y", "foreshadowing": []}]})
        failures, _, _ = run(book)
        ok("G3 same-day same-slot collision fails",
           any("G3" in f for f in failures))
        # Same day, different slots: travelling is fine.
        book = make_book(os.path.join(tmp, "g3ok"), events={
            "version": 1, "events": [
                {"id": "E01", "chapter": 1, "day": 1, "time": "上午",
                 "place": "茶馆", "participants": ["阿甲"], "summary": "x",
                 "cause": "—", "effect": "y", "foreshadowing": []},
                {"id": "E02", "chapter": 2, "day": 1, "time": "晚上",
                 "place": "码头", "participants": ["阿甲"], "summary": "x",
                 "cause": "E01", "effect": "y", "foreshadowing": []}]})
        failures, _, _ = run(book)
        ok("G3 same day different slots passes", not failures)

        # 6. G4: knows cites F01 but the character never took part.
        book = make_book(os.path.join(tmp, "g4"), knows=(
            "# Knows Lists\n\n## 阿甲\n\n- Knows the plan (chapter 1).\n\n"
            "## 阿乙\n\n- Knows the secret of F01 (chapter 1).\n\n"),
            events={"version": 1, "events": [
                {"id": "E01", "chapter": 1, "day": 1, "place": "茶馆",
                 "participants": ["阿甲"], "summary": "x", "cause": "—",
                 "effect": "y", "foreshadowing": ["F01"]}]})
        failures, _, _ = run(book)
        ok("G4 knows-without-participation fails",
           any("G4" in f and "阿乙" in f for f in failures))

        # 7. G5: relation without a type; event without an effect.
        book = make_book(os.path.join(tmp, "g5"), relations={
            "version": 1, "relations": [
                {"from": "阿甲", "to": "阿乙",
                 "since_chapter": 1, "status": "active"}]},
            events={"version": 1, "events": [
                {"id": "E01", "chapter": 1, "day": 1, "place": "茶馆",
                 "participants": ["阿甲"], "summary": "x", "cause": "—",
                 "effect": "", "foreshadowing": []}]})
        failures, _, _ = run(book)
        ok("G5 typeless relation fails",
           any("type" in f for f in failures))
        ok("G5 effectless event fails",
           any("effect" in f for f in failures))

        # 8. G6: a registered character unreferenced for >= 30 chapters.
        book = make_book(os.path.join(tmp, "g6"), n_chapters=31,
                         characters=("# Characters\n\n## 阿甲\n\n- Age 30.\n\n"
                                     "## 阿乙\n\n- Age 28.\n\n"
                                     "## 阿闲\n\n- Age 40.\n\n"),
                         knows=("# Knows Lists\n\n## 阿甲\n\n- Knows the plan (chapter 1).\n\n"
                                "## 阿乙\n\n- Knows the plan (chapter 1).\n\n"
                                "## 阿闲\n\n- Knows nothing yet.\n\n"))
        _, warnings, _ = run(book)
        ok("G6 dead character warns",
           any("G6" in w and "阿闲" in w for w in warnings))

        # 9. G7: ended relation, both people in a later event.
        book = make_book(os.path.join(tmp, "g7"), relations={
            "version": 1, "relations": [
                {"from": "阿甲", "to": "阿乙", "type": "盟友",
                 "since_chapter": 1, "status": "ended", "until_chapter": 2}]},
            events={"version": 1, "events": [
                {"id": "E01", "chapter": 3, "day": 3, "place": "茶馆",
                 "participants": ["阿甲", "阿乙"], "summary": "x",
                 "cause": "—", "effect": "y", "foreshadowing": []}]})
        _, warnings, _ = run(book)
        ok("G7 ended relation still acted on warns",
           any("G7" in w for w in warnings))

        # 10. Derive round-trip, and a stale mirror fails.
        book = make_book(os.path.join(tmp, "derive"))
        failures, _, _ = run(book)
        ok("missing mirror is a warning, not a failure", not failures)
        mirror = os.path.join(book, "state", "characters.json")
        with open(mirror, "w", encoding="utf-8") as f:
            json.dump(cg.derive_characters(cg.parse_characters(
                open(os.path.join(book, "bible", "characters.md"),
                     encoding="utf-8").read())), f, ensure_ascii=False, indent=2)
        failures, warnings, _ = run(book)
        ok("fresh mirror passes", not failures)
        with open(mirror, "w", encoding="utf-8") as f:
            json.dump({"characters": [{"name": "阿甲", "aliases": [],
                                       "age": 99}]}, f, ensure_ascii=False)
        failures, _, _ = run(book)
        ok("stale mirror fails",
           any("stale" in f for f in failures))

        # 11. --init creates empty tables for a pre-v2.5.0 book.
        book = os.path.join(tmp, "init")
        os.makedirs(os.path.join(book, "state"), exist_ok=True)
        made = cg.init_tables(book)
        ok("--init writes both tables",
           made == ["relations.json", "events.json"])
        ok("--init tables parse",
           json.load(open(os.path.join(book, "state", "relations.json"),
                          encoding="utf-8")) == {"version": 1, "relations": []})

        # 12. Alias resolution: a relation may use an alias.
        book = make_book(os.path.join(tmp, "alias"), characters=(
            "# Characters\n\n## 阿甲\n\n- Aliases: 甲哥。\n- Age 30.\n\n"
            "## 阿乙\n\n- Age 28.\n\n"),
            relations={"version": 1, "relations": [
                {"from": "甲哥", "to": "阿乙", "type": "盟友",
                 "since_chapter": 1, "status": "active"}]})
        failures, _, _ = run(book)
        ok("alias resolves to canonical name", not failures)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print(f"selftest_check_graph: PASS ({PASSED} assertions)")
    sys.exit(0)


if __name__ == "__main__":
    main()
