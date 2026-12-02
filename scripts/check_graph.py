#!/usr/bin/env python3
"""Check a book project's relationship / event / timeline graph (v2.5.0).
Stdlib only. Usage:
  python3 scripts/check_graph.py <book_dir> [--derive] [--render <out.md>] [--init]

The graph is the first layer of the v2.5.0 relation/event/timeline tables
(see docs/GRAPH.md): state/relations.json (typed edges between characters),
state/events.json (numbered events with chapter/day/place/participants and
cause -> effect), and state/timeline.md (one clock, one line per chapter).
The graph tables are part of state: relations and events are registered
only in CHAPTER_COMMIT and rolled back together with the chapter that
registered them (Hard rule 18) — there is no second, hand-editable truth.

Blocking checks (exit 1 on any failure):
  G1  a relation / event points at a person, foreshadowing thread, event id
      or relation that does not exist (dangling reference)
  G2  family age inversion: a blood-relation edge whose senior side is not
      old enough to be the parent (>= 15 years) or grandparent (>= 30 years)
      of the junior side, when both ages are stated in bible/characters.md
      (or born/died years are given in relations.json `people`); a death
      year before a birth year also fails
  G3  one person in two events on the same day in the same time slot
      (events carry an optional `time` slot, e.g. 清晨 / 上午 / 晚上; two
      events on one day in different places are normal — a character may
      travel, so day granularity alone is never a collision)
  G4  a knows-list line that cites a foreshadowing thread (Fxx) as known
      by a character who took part in no event that planted or touched
      that thread — they cannot know what they were never shown
      (only F-cited lines are machine-checkable; the rest is human review)
  G5  a relation without a type, a type outside the enum, or without a
      since_chapter / status; an ended relation without until_chapter;
      an event without id / chapter / day / place / participants / cause
      / effect, or with a duplicate id
Warnings (do not fail):
  G6  dead assets: a registered character / thread / prop last referenced
      >= 30 chapters ago (props are checked only if state/props.json exists)
  G7  a relation marked ended but both people still appear together in a
      later chapter or event — the ending may not have landed in the prose

state/characters.json is a GENERATED mirror of bible/characters.md
(name / aliases / age), written by --derive and never hand-edited.
If it exists and no longer matches the derivation, that is a failure
(stale mirror — regenerate with --derive). If it is missing, that is
only a warning.

--init writes empty relations.json / events.json skeletons for a book
that predates v2.5.0; --render writes a Mermaid relation graph plus a
timeline list derived from the JSON tables (the picture is derived,
never the source of truth).
"""
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from check_continuity import parse_ledger  # noqa: E402

RELATION_TYPES = {"血缘", "姻亲", "师徒", "主仆", "仇敌", "盟友", "恋人", "上下级"}
RELATION_STATUSES = {"active", "ended"}
DEAD_AFTER = 30

# Senior -> junior kinship words found in a relation's `detail`. A parent
# must be >= 15 years older, a grandparent >= 30 years older. Siblings
# and spouses carry no age constraint.
_PARENT_WORDS = ("父亲", "爸爸", "母亲", "妈妈", "爹", "娘", "父", "母")
_GRANDPARENT_WORDS = ("爷爷", "奶奶", "祖父", "祖母", "外公", "外婆", "爷", "奶")


def read(path):
    return open(path, encoding="utf-8").read() if os.path.exists(path) else ""


def _is_int(v):
    return isinstance(v, int) and not isinstance(v, bool)


def parse_characters(text):
    """Return {canonical_name: {"aliases": [...], "age": int|None}}.

    Names come from `## ` headings; aliases from an `Aliases:` /
    `别名：` line under the heading. Ages from an `Age N` line.
    """
    chars = {}
    current = None
    for line in text.splitlines():
        m = re.match(r"^##\s+(.+?)\s*$", line)
        if m:
            current = m.group(1).strip()
            chars[current] = {"aliases": [], "age": None}
            continue
        if current is None:
            continue
        m = re.match(r"^[-*]\s+(?:Aliases|别名)[：:]\s*(.+?)\s*$", line)
        if m:
            chars[current]["aliases"] = [
                a.strip().rstrip("。") for a in re.split(r"[，,、]", m.group(1))
                if a.strip().rstrip("。")
            ]
            continue
        m = re.search(r"\bAge\s+(\d+)", line)
        if m:
            chars[current]["age"] = int(m.group(1))
    return chars


def resolve(name, chars):
    """Resolve a name or alias to its canonical character name, or None."""
    if name in chars:
        return name
    for canon, info in chars.items():
        if name in info["aliases"]:
            return canon
    return None


def chapter_fields(text):
    m = re.match(r"^---\n(.*?)\n---\n", text, re.S)
    fields = {}
    if m:
        for line in m.group(1).splitlines():
            if ":" in line:
                k, v = line.split(":", 1)
                fields[k.strip()] = v.strip()
    return fields


def load_book(book):
    """Load every graph input. Returns (data, failures) where data holds
    the parsed tables; failures are load errors (missing/unparseable)."""
    failures = []
    state = os.path.join(book, "state")
    chars = parse_characters(read(os.path.join(book, "bible", "characters.md")))
    if not chars:
        failures.append("bible/characters.md: no `## ` character headings found")
    relations = events = None
    for fname, key in (("relations.json", "relations"), ("events.json", "events")):
        path = os.path.join(state, fname)
        if not os.path.exists(path):
            failures.append(f"state/{fname} is missing — run "
                            f"`check_graph.py <book_dir> --init` to create "
                            f"the empty v2.5.0 graph tables")
            continue
        try:
            data = json.loads(read(path))
        except json.JSONDecodeError as e:
            failures.append(f"state/{fname}: invalid JSON: {e}")
            continue
        if not isinstance(data, dict) or not isinstance(data.get(key), list):
            failures.append(f"state/{fname}: want a JSON object with a "
                            f"`{key}` list at the top level")
            continue
        if key == "relations":
            relations = data
        else:
            events = data
    ledger = parse_ledger(read(os.path.join(state, "foreshadowing.md")))
    ch_dir = os.path.join(book, "chapters")
    files = sorted(f for f in os.listdir(ch_dir) if re.match(r"^\d{3}\.md$", f)) \
        if os.path.isdir(ch_dir) else []
    chapters = {}
    for fname in files:
        num = int(fname[:3])
        chapters[num] = chapter_fields(read(os.path.join(ch_dir, fname)))
    return {
        "chars": chars,
        "relations": relations,
        "events": events,
        "ledger": ledger,
        "chapters": chapters,
        "max_ch": max(chapters) if chapters else 0,
        "book": book,
    }, failures


def derive_characters(chars):
    """The generated characters.json mirror, derived from bible/characters.md."""
    return {
        "_generated": "DO NOT HAND-EDIT — derived from bible/characters.md "
                     "by check_graph.py --derive; stale mirrors fail the check",
        "characters": [
            {"name": name,
             "aliases": info["aliases"],
             "age": info["age"]}
            for name, info in chars.items()
        ],
    }


def check_book(book):
    failures, warnings = [], []
    data, load_failures = load_book(book)
    failures.extend(load_failures)
    chars, ledger = data["chars"], data["ledger"]
    max_ch = data["max_ch"]
    rel_data = data["relations"] or {"relations": []}
    ev_data = data["events"] or {"events": []}
    relations = rel_data.get("relations", [])
    events = ev_data.get("events", [])
    people = rel_data.get("people") or {}

    # --- G5: shape of the relations table -------------------------------
    rel_keys = set()
    for i, rel in enumerate(relations):
        label = f"relations[{i}]"
        if not isinstance(rel, dict):
            failures.append(f"{label}: not an object")
            continue
        frm, to = rel.get("from"), rel.get("to")
        typ = rel.get("type")
        if typ not in RELATION_TYPES:
            failures.append(f"{label}: type {typ!r} is not in the enum "
                            f"{sorted(RELATION_TYPES)}")
        if not _is_int(rel.get("since_chapter")):
            failures.append(f"{label}: missing int `since_chapter` "
                            f"(when the relation starts)")
        elif rel["since_chapter"] > max_ch:
            failures.append(f"{label}: since_chapter {rel['since_chapter']} "
                            f"is past the latest chapter {max_ch}")
        if rel.get("status") not in RELATION_STATUSES:
            failures.append(f"{label}: status must be active|ended, "
                            f"got {rel.get('status')!r}")
        elif rel["status"] == "ended" and not _is_int(rel.get("until_chapter")):
            failures.append(f"{label}: status ended needs an int "
                            f"`until_chapter` (ending a relation deletes "
                            f"nothing — it is recorded, not removed)")
        elif rel["status"] == "active" and rel.get("until_chapter") is not None:
            failures.append(f"{label}: active relation must not carry "
                            f"`until_chapter`")
        if frm and to:
            rel_keys.add((resolve(frm, chars) or frm,
                          resolve(to, chars) or to, typ))

    # --- G1: dangling references ----------------------------------------
    for i, rel in enumerate(relations):
        if not isinstance(rel, dict):
            continue
        for side in ("from", "to"):
            name = rel.get(side)
            if name and resolve(name, chars) is None:
                failures.append(f"G1 relations[{i}]: {side} {name!r} is not "
                                f"a character in bible/characters.md "
                                f"(register the character first, or fix "
                                f"the alias in the character table)")
    event_ids = set()
    for i, ev in enumerate(events):
        if not isinstance(ev, dict):
            failures.append(f"G1 events[{i}]: not an object")
            continue
        eid = ev.get("id")
        if eid:
            if eid in event_ids:
                failures.append(f"G1 events[{i}]: duplicate event id {eid!r}")
            event_ids.add(eid)
    for i, ev in enumerate(events):
        if not isinstance(ev, dict):
            continue
        label = f"events[{i}] ({ev.get('id') or '?'})"
        for name in ev.get("participants") or []:
            if resolve(name, chars) is None:
                failures.append(f"G1 {label}: participant {name!r} is not "
                                f"a character in bible/characters.md")
        for tid in ev.get("foreshadowing") or []:
            if tid not in ledger:
                failures.append(f"G1 {label}: foreshadowing {tid!r} is not "
                                f"in state/foreshadowing.md")
        cause = ev.get("cause")
        if cause not in (None, "", "—", "—".strip()) and cause not in event_ids:
            failures.append(f"G1 {label}: cause {cause!r} is not an event "
                            f"id in events.json (use '—' for an origin event)")
        for formed in ev.get("relations_formed") or []:
            m = re.match(r"(.+)[—\-](.+)[：:](.+)", str(formed))
            if not m or (resolve(m.group(1).strip(), chars) or m.group(1).strip(),
                         resolve(m.group(2).strip(), chars) or m.group(2).strip(),
                         m.group(3).strip()) not in rel_keys:
                failures.append(f"G1 {label}: relations_formed {formed!r} "
                                f"does not match any relation in "
                                f"relations.json (write it as "
                                f"`A—B：type`)")
        if _is_int(ev.get("chapter")) and ev["chapter"] not in data["chapters"]:
            failures.append(f"G1 {label}: chapter {ev['chapter']} has no "
                            f"chapter file in chapters/")

    # --- G5: shape of the events table ----------------------------------
    for i, ev in enumerate(events):
        if not isinstance(ev, dict):
            continue
        label = f"events[{i}] ({ev.get('id') or '?'})"
        if not ev.get("id"):
            failures.append(f"{label}: missing `id` (want E01, E02, ...)")
        for key in ("chapter", "day"):
            if not _is_int(ev.get(key)):
                failures.append(f"{label}: missing int `{key}`")
        if not (ev.get("place") or "").strip():
            failures.append(f"{label}: missing `place`")
        parts = ev.get("participants")
        if not isinstance(parts, list) or not parts:
            failures.append(f"{label}: missing `participants` (need >=1)")
        if not (ev.get("cause") or "").strip():
            failures.append(f"{label}: missing `cause` (use '—' for an "
                            f"origin event, never leave it blank)")
        if not (ev.get("effect") or "").strip():
            failures.append(f"{label}: missing `effect` (every event must "
                            f"change something — otherwise it is not an event)")

    # --- G2: family age inversion ---------------------------------------
    def _age(name):
        canon = resolve(name, chars)
        return chars[canon]["age"] if canon else None

    def _seniority(detail):
        detail = detail or ""
        if any(w in detail for w in _GRANDPARENT_WORDS):
            return "grandparent", 30
        if any(w in detail for w in _PARENT_WORDS):
            return "parent", 15
        return None, 0

    # Kinship words, longest first so "爷爷" wins over "爷" in the regex.
    _KIN_ALT = "|".join(re.escape(w) for w in sorted(
        _GRANDPARENT_WORDS + _PARENT_WORDS, key=len, reverse=True))

    def _clean_name(name):
        # "祖孙：沈老爷子" -> "沈老爷子"; drop trailing clauses.
        name = re.split(r"[：:]", name)[-1].strip()
        return re.split(r"[，。、；;]", name)[0].strip()

    def _senior_in_detail(detail, frm, to):
        """Return (senior_name, junior_name, read_from_detail).

        The edge direction does not say who is senior — the sample book
        writes its grandparent edge junior -> senior (沈昭 -> 沈老爷子),
        so assuming from = senior misfires the moment the senior's age
        is stated. Read the senior side from the detail wording instead:
        "X 是 Y 的爷爷/父亲…" (X is senior) or "Y 的爷爷是 X" (X is
        senior, Y junior). If the detail names no senior, fall back to
        the old assumption (from = senior).
        """
        detail = detail or ""
        m = re.search(r"(.+?)\s*是\s*(.+?)\s*的(?:" + _KIN_ALT + r")", detail)
        if m:
            return _clean_name(m.group(1)), _clean_name(m.group(2)), True
        m = re.search(r"(.+?)\s*的(?:" + _KIN_ALT + r")\s*是\s*(.+)", detail)
        if m:
            return _clean_name(m.group(2)), _clean_name(m.group(1)), True
        return frm, to, False

    for i, rel in enumerate(relations):
        if not isinstance(rel, dict) or rel.get("type") != "血缘":
            continue
        kind, gap = _seniority(rel.get("detail"))
        if not kind:
            continue
        senior, junior, from_detail = _senior_in_detail(
            rel.get("detail"), rel.get("from"), rel.get("to"))
        a, b = _age(senior), _age(junior)
        if a is not None and b is not None and a - b < gap:
            how = ("senior read from detail" if from_detail else
                   "senior assumed from edge direction — "
                   "detail names no senior")
            failures.append(f"G2 relations[{i}]: {senior} (age {a}) "
                            f"cannot be the {kind} of {junior} "
                            f"(age {b}) — needs a gap of >= {gap} years "
                            f"({how})")
    for name, info in people.items():
        if not isinstance(info, dict):
            continue
        born, died = info.get("born"), info.get("died")
        if _is_int(born) and _is_int(died) and died < born:
            failures.append(f"G2 people[{name}]: died {died} before born {born}")

    # --- G3: one person, two places, same time slot ----------------------
    by_person = {}
    for ev in events:
        if not isinstance(ev, dict):
            continue
        for name in ev.get("participants") or []:
            canon = resolve(name, chars)
            if canon:
                by_person.setdefault(canon, []).append(ev)
    for person, evs in by_person.items():
        seen = {}
        for ev in evs:
            slot = ev.get("time")
            if not slot:
                continue
            key = (ev.get("day"), str(slot))
            if key in seen:
                failures.append(f"G3 {person}: in two events on day "
                                f"{ev.get('day')} at {slot!r} "
                                f"({seen[key].get('id')} in "
                                f"{seen[key].get('place')} and "
                                f"{ev.get('id')} in {ev.get('place')}) — "
                                f"one person cannot be in two places at once")
            else:
                seen[key] = ev
        # The same person listed twice inside one event is a data error.
        for ev in evs:
            parts = ev.get("participants") or []
            if len(parts) != len(set(parts)):
                failures.append(f"G3 {ev.get('id')}: participant {person!r} "
                                f"listed twice in one event")

    # --- G4: knows vs event participation --------------------------------
    # Planting event per thread: the event whose foreshadowing list holds it.
    planted_event = {}
    for ev in events:
        if not isinstance(ev, dict):
            continue
        for tid in ev.get("foreshadowing") or []:
            planted_event.setdefault(tid, ev.get("id"))

    def _touches(person, tid):
        """True if person took part in the planting event of tid, or in any
        event that lists tid, or in any event whose cause chain descends
        from the planting event."""
        target = planted_event.get(tid)
        if target is None:
            return True  # unknown thread is G1's job, not G4's
        seen, frontier = set(), [target]
        while frontier:
            cur = frontier.pop()
            if cur in seen:
                continue
            seen.add(cur)
            for ev in events:
                if not isinstance(ev, dict):
                    continue
                if ev.get("cause") == cur:
                    frontier.append(ev.get("id"))
        for ev in events:
            if not isinstance(ev, dict):
                continue
            if ev.get("id") in seen or tid in (ev.get("foreshadowing") or []):
                parts = [resolve(p, chars) for p in ev.get("participants") or []]
                if person in parts:
                    return True
        return False

    knows_text = read(os.path.join(book, "state", "knows.md"))
    current = None
    for line in knows_text.splitlines():
        m = re.match(r"^##\s+(.+?)\s*$", line)
        if m:
            current = m.group(1).strip()
            continue
        if current is None or "Knows" not in line:
            continue
        canon = resolve(current, chars)
        if canon is None:
            continue
        for tid in re.findall(r"F\d+", line):
            if tid in ledger and not _touches(canon, tid):
                failures.append(f"G4 {canon}: knows-list cites {tid} as "
                                f"known, but {canon} took part in no event "
                                f"that planted or touched {tid} — a "
                                f"character may guess or suspect, never "
                                f"*know* what they were never shown")

    # --- G6: dead assets (warnings) --------------------------------------
    last_mention = {}
    for num, fields in data["chapters"].items():
        for name in fields.get("characters", "").split(","):
            canon = resolve(name.strip(), chars)
            if canon:
                last_mention[canon] = max(last_mention.get(canon, 0), num)
    for ev in events:
        if not isinstance(ev, dict) or not _is_int(ev.get("chapter")):
            continue
        for name in ev.get("participants") or []:
            canon = resolve(name, chars)
            if canon:
                last_mention[canon] = max(last_mention.get(canon, 0),
                                          ev["chapter"])
    for rel in relations:
        if not isinstance(rel, dict) or not _is_int(rel.get("since_chapter")):
            continue
        for side in ("from", "to"):
            canon = resolve(rel.get(side), chars)
            if canon:
                last_mention[canon] = max(last_mention.get(canon, 0),
                                          rel["since_chapter"])
    for name in chars:
        last = last_mention.get(name, 0)
        if max_ch - last >= DEAD_AFTER:
            warnings.append(f"G6 {name}: registered but not referenced in "
                            f"any chapter, event or relation for "
                            f"{max_ch - last} chapters (last at chapter "
                            f"{last}) — dead asset: give them a scene or "
                            f"retire them")
    for tid, t in ledger.items():
        if t["status"] in ("open", "progressing") and \
                max_ch - t["planted"] >= DEAD_AFTER:
            warnings.append(f"G6 {tid}: {t['status']} for "
                            f"{max_ch - t['planted']} chapters since planted "
                            f"(chapter {t['planted']}) — dead thread")
    props_path = os.path.join(book, "state", "props.json")
    if os.path.exists(props_path):
        try:
            props = json.loads(read(props_path)).get("props", [])
        except json.JSONDecodeError:
            props = []
        body = " ".join(read(os.path.join(book, "chapters", f))
                        for f in os.listdir(os.path.join(book, "chapters"))
                        if f.endswith(".md")) if os.path.isdir(
                            os.path.join(book, "chapters")) else ""
        for prop in props:
            pname = prop.get("name", "") if isinstance(prop, dict) else ""
            if pname and pname not in body:
                warnings.append(f"G6 prop {pname!r}: registered in "
                                f"state/props.json but never mentioned in "
                                f"any chapter — dead asset")

    # --- G7: ended relations still acted on (warnings) -------------------
    for i, rel in enumerate(relations):
        if not isinstance(rel, dict) or rel.get("status") != "ended":
            continue
        until = rel.get("until_chapter")
        if not _is_int(until):
            continue
        pair = {resolve(rel.get("from"), chars), resolve(rel.get("to"), chars)}
        for ev in events:
            if not isinstance(ev, dict) or not _is_int(ev.get("chapter")):
                continue
            parts = {resolve(p, chars) for p in ev.get("participants") or []}
            if ev["chapter"] > until and pair <= parts:
                warnings.append(f"G7 relations[{i}]: {rel.get('from')}—"
                                f"{rel.get('to')} ended at chapter {until} "
                                f"but both appear in event {ev.get('id')} "
                                f"(chapter {ev['chapter']}) — the ending "
                                f"may not have landed in the prose")
        for num, fields in data["chapters"].items():
            names = {resolve(n.strip(), chars)
                     for n in fields.get("characters", "").split(",")
                     if n.strip()}
            if num > until and pair <= names:
                warnings.append(f"G7 relations[{i}]: {rel.get('from')}—"
                                f"{rel.get('to')} ended at chapter {until} "
                                f"but both are listed in chapter {num} — "
                                f"check the prose still treats them as ended")

    # --- generated mirror: stale is a failure, missing is a warning ------
    mirror_path = os.path.join(book, "state", "characters.json")
    derived = derive_characters(chars)
    if os.path.exists(mirror_path):
        try:
            existing = json.loads(read(mirror_path))
        except json.JSONDecodeError as e:
            failures.append(f"state/characters.json: invalid JSON: {e}")
            existing = None
        if existing is not None and existing != derived:
            failures.append("state/characters.json is stale — it no longer "
                            "matches bible/characters.md; regenerate with "
                            "`check_graph.py <book_dir> --derive` (never "
                            "hand-edit a generated mirror)")
    else:
        warnings.append("state/characters.json is missing — run "
                        "`check_graph.py <book_dir> --derive` to generate "
                        "the mirror from bible/characters.md")
    return failures, warnings, data


def render_graph(book, out_path):
    """Write a Mermaid relation graph + timeline list derived from the JSON
    tables. The picture is derived output, never the source of truth."""
    data, load_failures = load_book(book)
    if load_failures:
        return load_failures
    chars = data["chars"]
    relations = (data["relations"] or {}).get("relations", [])
    events = (data["events"] or {}).get("events", [])
    lines = ["<!-- GENERATED by check_graph.py --render — do not hand-edit; "
             "edit state/relations.json / state/events.json and re-render. -->",
             "",
             "# Graph — derived view",
             "",
             "## Relations",
             "",
             "```mermaid",
             "flowchart LR"]
    for rel in relations:
        if not isinstance(rel, dict):
            continue
        frm = resolve(rel.get("from"), chars) or rel.get("from")
        to = resolve(rel.get("to"), chars) or rel.get("to")
        status = "" if rel.get("status") == "active" else " (ended)"
        lines.append(f'    {frm} -->|"{rel.get("type")}{status}"| {to}')
    lines += ["```", "", "## Events (timeline)", ""]
    for ev in sorted(events, key=lambda e: (e.get("day", 0), e.get("chapter", 0))
                     if isinstance(e, dict) else (0, 0)):
        if not isinstance(ev, dict):
            continue
        lines.append(f"- Day {ev.get('day')} （第 {ev.get('chapter')} 章，"
                     f"{ev.get('place')}）：{ev.get('summary')} "
                     f"[{', '.join(ev.get('participants') or [])}]")
    lines.append("")
    with open(out_path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
    return []


def init_tables(book):
    state = os.path.join(book, "state")
    os.makedirs(state, exist_ok=True)
    made = []
    for fname, key in (("relations.json", "relations"),
                       ("events.json", "events")):
        path = os.path.join(state, fname)
        if not os.path.exists(path):
            with open(path, "w", encoding="utf-8") as f:
                json.dump({"version": 1, key: []}, f,
                          ensure_ascii=False, indent=2)
                f.write("\n")
            made.append(fname)
    return made


def main():
    if len(sys.argv) < 2 or sys.argv[1].startswith("-"):
        print("usage: check_graph.py <book_dir> [--derive] "
              "[--render <out.md>] [--init]", file=sys.stderr)
        sys.exit(2)
    book = sys.argv[1]
    args = sys.argv[2:]
    if "--init" in args:
        made = init_tables(book)
        print("check_graph: --init wrote " + (", ".join(made) if made
              else "nothing (tables already exist)"))
        if len(args) == 1:
            sys.exit(0)
    if "--derive" in args:
        # Derive first: a stale mirror is itself a failure, and --derive is
        # the fix for it, so it must run before the check, not after.
        _data, _load_failures = load_book(book)
        if _data["chars"]:
            path = os.path.join(book, "state", "characters.json")
            with open(path, "w", encoding="utf-8") as f:
                json.dump(derive_characters(_data["chars"]), f,
                          ensure_ascii=False, indent=2)
                f.write("\n")
            print(f"check_graph: --derive wrote state/characters.json "
                  f"({len(_data['chars'])} characters)")
        else:
            print("check_graph: --derive skipped — no characters parsed "
                  "from bible/characters.md", file=sys.stderr)
    failures, warnings, data = check_book(book)
    if "--render" in args:
        idx = args.index("--render")
        if idx + 1 >= len(args):
            print("usage: check_graph.py <book_dir> --render <out.md>",
                  file=sys.stderr)
            sys.exit(2)
        render_failures = render_graph(book, args[idx + 1])
        if render_failures:
            failures.extend(render_failures)
        else:
            print(f"check_graph: --render wrote {args[idx + 1]}")
    for w in warnings:
        print(f"WARN: {w}")
    for f in failures:
        print(f"FAIL: {f}")
    if failures:
        print(f"check_graph: FAIL ({len(failures)} blocking, "
              f"{len(warnings)} warnings)")
        sys.exit(1)
    print(f"check_graph: PASS ({len(warnings)} warnings)")
    sys.exit(0)


if __name__ == "__main__":
    main()
