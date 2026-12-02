#!/usr/bin/env python3
"""Self-test for scripts/beat_budget.py (v2.5.0), including the pre-draft
beats gate. Stdlib only, no model, no network: asserts the budget maths
and the gate's blocking rules on inline fixtures and one throwaway
user_outline.yaml.
Usage: python3 scripts/selftest_beat_budget.py  (exit 0 = all pass)
"""
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import beat_budget as bb  # noqa: E402

PASSED = 0


def ok(name, cond):
    global PASSED
    if not cond:
        raise AssertionError(f"selftest FAILED: {name}")
    PASSED += 1
    print(f"  ok: {name}")


def chapter(num, beats, hook="钩子钩子钩子钩子钩子钩子", desire="curiosity"):
    return {"chapter": num, "title": f"第{num}章", "hook": hook,
            "desire": desire, "must_happen": beats}


def beat(text, budget=None, keywords=None):
    b = {"beat": text, "keywords": keywords or ["词"]}
    if budget is not None:
        b["budget"] = budget
    return b


def main():
    # 1. Budgets split the target evenly; explicit budgets are kept.
    budgets = bb.compute_budgets(chapter(1, [beat("a"), beat("b"), beat("c")]))
    ok("budgets split 3000 across 3 beats", budgets == [1000, 1000, 1000])
    budgets = bb.compute_budgets(
        chapter(1, [beat("a", budget=1200), beat("b"), beat("c")]))
    ok("explicit budget kept, remainder split", budgets == [1200, 900, 900])

    # 2. A beat below the 200-char minimum fails.
    failures, _ = bb.check_budgets(chapter(1, [beat("a", budget=100)]))
    ok("thin beat fails check_budgets",
       any("below the 200" in f for f in failures))
    failures, _ = bb.check_budgets(chapter(1, [beat("a", budget=1200),
                                               beat("b", budget=1200),
                                               beat("c", budget=1200)]))
    ok("budgets summing above max only warn, never fail", not failures)

    # 3. Gate passes on a well-formed outline.
    chapters = [chapter(1, [beat("回村", budget=1200), beat("点灯"),
                            beat("多摆一副碗筷")]),
                chapter(2, [beat("翻底片"), beat("第九张全黑")])]
    failures, _ = bb.check_beats_gate(chapters)
    ok("gate passes on a well-formed outline", not failures)

    # 4. Gate blocks: missing hook, unknown desire, no beats, gap in numbers.
    failures, _ = bb.check_beats_gate([chapter(1, [beat("a")], hook="太短")])
    ok("gate blocks a too-short hook",
       any("hook" in f for f in failures))
    failures, _ = bb.check_beats_gate(
        [chapter(1, [beat("a")], desire="not-a-desire")])
    ok("gate blocks an unknown desire",
       any("desire" in f for f in failures))
    failures, _ = bb.check_beats_gate([chapter(1, [])])
    ok("gate blocks a chapter with no beats",
       any("must_happen" in f for f in failures))
    failures, _ = bb.check_beats_gate(
        [chapter(1, [beat("a")]), chapter(3, [beat("b")])])
    ok("gate blocks non-consecutive chapter numbers",
       any("consecutive" in f for f in failures))

    # 5. Gate CLI on a real user_outline.yaml file.
    tmp = tempfile.mkdtemp(prefix="selftest_beats_")
    try:
        path = os.path.join(tmp, "user_outline.yaml")
        with open(path, "w", encoding="utf-8") as f:
            f.write("book:\n  title: 测\n  language: zh\n  mode: user-driven\n"
                    "chapters:\n"
                    "  - chapter: 1\n    title: 第一章\n    hook: 钩子钩子钩子钩子钩子钩子\n"
                    "    desire: curiosity\n    must_happen:\n"
                    "      - beat: 回村\n        keywords: [中巴]\n"
                    "      - beat: 点灯\n        keywords: [灯]\n")
        outline, language, target = bb._load_gate_input([path])
        ok("gate loads a user_outline.yaml", language == "zh" and target == 3000)
        import user_outline as uo
        failures, _ = bb.check_beats_gate(uo.outline_chapters(outline),
                                          language, target)
        ok("gate passes on the file outline", not failures)
        # And the CLI entry point itself.
        old_argv = sys.argv
        try:
            sys.argv = ["beat_budget.py", "gate", path]
            try:
                bb.main()
            except SystemExit as e:
                ok("gate CLI exits 0 on a good outline", e.code == 0)
        finally:
            sys.argv = old_argv
    finally:
        import shutil
        shutil.rmtree(tmp, ignore_errors=True)
    print(f"selftest_beat_budget: PASS ({PASSED} assertions)")
    sys.exit(0)


if __name__ == "__main__":
    main()
