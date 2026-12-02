#!/usr/bin/env python3
"""Per-beat word budgets for a chapter (v2.4.0, P2).
Stdlib only. A beat budget answers, before any prose is written, whether a
chapter has enough story to fill its length: each must_happen beat gets a
target length, the budgets sum to the chapter target, and a beat below the
minimum cannot carry a scene.

Defaults follow the chapter-length rule (SKILL.md Parameters): zh chapters
are 2100-4000 characters (target 3000), en chapters 1500-2500 words
(target 2000). A beat may carry an explicit `budget:` in user_outline.yaml;
beats without one split the remainder evenly (round_half_up, remainder to
the earliest beats). The chapter target may be overridden per book with
`book.chapter_target_chars` (zh) / `book.chapter_target_words` (en).

v2.5.0 adds the pre-draft beats gate (Hard rule 18): before any chapter
is drafted — and before contracts are generated from the outline — the
whole outline must pass `beat_budget.py gate`. The gate checks every
chapter in the outline: consecutive chapter numbers from 1, a hook of
>= 10 chars, a known desire, >= 1 must_happen beat with text, and the
per-beat budgets from check_budgets. It is a blocking gate: a chapter
that cannot fill its length, or has no hook, is caught before drafting,
not after the prose is written. Usage:
  python3 scripts/beat_budget.py gate <user_outline.yaml>
  python3 scripts/beat_budget.py gate --book <book_dir>
"""
import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import user_outline as uo  # noqa: E402

ZH = {"target": 3000, "floor": 2100, "max": 4000, "beat_min": 200}
EN = {"target": 2000, "floor": 1500, "max": 2500, "beat_min": 100}


def round_half_up(x):
    return math.floor(x + 0.5)


def limits(language):
    return EN if language == "en" else ZH


def chapter_target(book, language):
    lim = limits(language)
    key = "chapter_target_words" if language == "en" else "chapter_target_chars"
    target = (book or {}).get(key)
    if isinstance(target, int) and not isinstance(target, bool) and target > 0:
        return target
    return lim["target"]


def compute_budgets(chapter, language="zh", target=None):
    """Return a list of per-beat budgets aligned with chapter.must_happen."""
    beats = chapter.get("must_happen") or []
    if target is None:
        target = limits(language)["target"]
    explicit = [b.get("budget") if isinstance(b, dict) else None for b in beats]
    auto_idx = [i for i, b in enumerate(explicit) if b is None]
    used = sum(b for b in explicit if isinstance(b, int))
    budgets = [0] * len(beats)
    for i, b in enumerate(explicit):
        if isinstance(b, int):
            budgets[i] = b
    if auto_idx:
        remaining = target - used
        share = remaining // len(auto_idx)
        extra = remaining - share * len(auto_idx)
        for j, i in enumerate(auto_idx):
            budgets[i] = share + (1 if j < extra else 0)
    return budgets


def check_budgets(chapter, language="zh", target=None):
    """Return (failures, warnings) for one chapter's beat budgets."""
    lim = limits(language)
    if target is None:
        target = lim["target"]
    failures, warnings = [], []
    beats = chapter.get("must_happen") or []
    label = f"chapter {chapter.get('chapter')}"
    for beat in beats:
        if not isinstance(beat, dict):
            continue
        b = beat.get("budget")
        if b is not None and (not isinstance(b, int) or isinstance(b, bool) or b <= 0):
            failures.append(f"{label}: beat {str(beat.get('beat'))[:20]!r} has "
                            f"a non-positive budget {b!r} (want a positive int)")
    budgets = compute_budgets(chapter, language, target)
    for beat, budget in zip(beats, budgets):
        if budget < lim["beat_min"]:
            failures.append(f"{label}: beat {str(beat.get('beat'))[:20]!r} "
                            f"budget is {budget} — below the {lim['beat_min']} "
                            f"minimum for one scene (write a fuller beat, or "
                            "merge it into another)")
    total = sum(budgets)
    if total < lim["floor"]:
        warnings.append(f"{label}: beat budgets sum to {total}, below the "
                        f"chapter floor {lim['floor']} — the chapter will "
                        "come out short unless beats are expanded")
    if total > lim["max"]:
        warnings.append(f"{label}: beat budgets sum to {total}, above the "
                        f"chapter max {lim['max']} — over-max prose is a "
                        "warning, never blocking, but check the beats are "
                        "not over-planned")
    return failures, warnings


def check_beats_gate(chapters, language="zh", target=None):
    """Pre-draft beats gate over a whole outline (v2.5.0, Hard rule 18).

    `chapters` is the list of chapter mappings from user_outline.yaml
    (see user_outline.outline_chapters). Returns (failures, warnings).
    Every chapter must: be numbered consecutively from 1, carry a hook
    of >= 10 chars, name a known desire (or auto), and have >= 1
    must_happen beat with text; the per-beat budgets must pass
    check_budgets. Nothing here looks at prose — the gate runs before
    any chapter is drafted, so a thin chapter is caught here, not in
    the chapter audit after the writing is done.
    """
    failures, warnings = [], []
    if target is None:
        target = limits(language)["target"]
    numbers = []
    for ch in chapters:
        if not isinstance(ch, dict):
            failures.append(f"chapter entry is not a mapping: {ch!r}")
            continue
        num = ch.get("chapter")
        if not isinstance(num, int) or isinstance(num, bool):
            failures.append(f"chapter entry missing int `chapter`: {ch!r}")
            continue
        numbers.append(num)
        label = f"chapter {num}"
        hook = (ch.get("hook") or "").strip()
        if len(hook) < 10:
            failures.append(f"{label}: missing or too-short `hook` "
                            f"(need >= 10 chars) — no drafting without a hook")
        desire = ch.get("desire", "auto")
        if desire not in uo.DESIRES and desire not in uo.DESIRE_ZH:
            failures.append(f"{label}: unknown desire {desire!r}")
        beats = ch.get("must_happen") or []
        if not isinstance(beats, list) or not beats:
            failures.append(f"{label}: missing `must_happen` beats "
                            f"(need >= 1) — a chapter with no beats has "
                            f"nothing to fill its length")
        else:
            for beat in beats:
                if not isinstance(beat, dict) or not (beat.get("beat") or "").strip():
                    failures.append(f"{label}: must_happen beat missing "
                                    f"text: {beat!r}")
        bf, bw = check_budgets(ch, language, target)
        failures.extend(bf)
        warnings.extend(bw)
    if numbers != list(range(1, len(numbers) + 1)):
        failures.append(f"chapter numbers {numbers} are not consecutive "
                        f"from 1 — a gap or duplicate means a chapter is "
                        f"missing from the outline")
    return failures, warnings


def _load_gate_input(argv):
    """Return (outline, language, target) for the gate CLI, or raise."""
    if argv == ["--book"]:
        raise ValueError("usage: beat_budget.py gate --book <book_dir>")
    if len(argv) == 2 and argv[0] == "--book":
        sub = uo.load_submission(argv[1])
        if sub["outline"] is None:
            raise ValueError(f"{argv[1]}: no user_submission/user_outline.yaml "
                             f"— the beats gate only applies to an outline; "
                             f"full-auto / author-gated books gate their "
                             f"beats in the chapter contract instead")
        outline = sub["outline"]
    elif len(argv) == 1:
        outline = uo.load_yaml_file(argv[0])
        if not isinstance(outline, dict):
            raise ValueError(f"{argv[0]}: top level must be a mapping")
    else:
        raise ValueError("usage: beat_budget.py gate <user_outline.yaml> | "
                         "gate --book <book_dir>")
    book = outline.get("book") or {}
    language = book.get("language") if isinstance(book.get("language"), str) else "zh"
    return outline, language, chapter_target(book, language)


def main():
    if len(sys.argv) < 2 or sys.argv[1] != "gate":
        print("usage: beat_budget.py gate <user_outline.yaml> | "
              "gate --book <book_dir>", file=sys.stderr)
        sys.exit(2)
    try:
        outline, language, target = _load_gate_input(sys.argv[2:])
        chapters = uo.outline_chapters(outline)
    except (ValueError, OSError) as e:
        print(f"beat_budget gate: FAIL: {e}", file=sys.stderr)
        sys.exit(1)
    failures, warnings = check_beats_gate(chapters, language, target)
    for w in warnings:
        print(f"WARN: {w}")
    for f in failures:
        print(f"FAIL: {f}")
    if failures:
        print(f"beat_budget gate: FAIL ({len(failures)} blocking, "
              f"{len(warnings)} warnings)")
        sys.exit(1)
    beats = sum(len(ch.get("must_happen") or []) for ch in chapters
                if isinstance(ch, dict))
    print(f"beat_budget gate: PASS ({len(chapters)} chapters, {beats} beats, "
          f"{len(warnings)} warnings)")
    sys.exit(0)


if __name__ == "__main__":
    main()
