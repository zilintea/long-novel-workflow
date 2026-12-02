# Relationship / Event / Timeline Graph (v2.5.0)

The graph is the first layer of the relation/event/timeline tables. It
answers the three questions the prose tables cannot answer by machine:
who is related to whom, what happened when, and whether the book
contradicts itself about either. It is **not** a full genealogy — that
layer is reserved for epic multi-family books, and only then.

## The three tables

| Table | File | Source of truth |
|---|---|---|
| Relations | `state/relations.json` | The JSON itself: one typed edge per relation |
| Events | `state/events.json` | The JSON itself: one numbered event per change |
| Timeline | `state/timeline.md` | The Markdown line per chapter, with event ids |
| Characters (mirror) | `state/characters.json` | **Generated** from `bible/characters.md`, never hand-edited |

Principles:

- **The picture is derived, the relation is the source.** The Mermaid
  graph (`check_graph.py --render`) is generated from the JSON tables.
  Never hand-draw a picture and treat it as canon.
- **One clock.** The whole book uses one timeline. A cross-chapter event
  states its start and end chapters. Flashbacks and inserts must be
  marked “叙事时间 ≠ 故事时间” — unmarked, they are not allowed.
- **No edge means no relation.** Two people with no edge between them
  have no direct relation. Do not make the reader (or the next chapter)
  guess it from the prose.
- **Ending a relation records it, it does not delete it.** Set
  `status: ended` + `until_chapter`. Deleted edges hide contradictions.

## Relations — `state/relations.json`

```json
{"from": "沈昭", "to": "陆明远", "type": "仇敌",
 "detail": "商业对立：陆明远要吞掉沈家码头生意",
 "since_chapter": 1, "status": "active"}
```

- `type` is one of the enum only: 血缘 / 姻亲 / 师徒 / 主仆 / 仇敌 /
  盟友 / 恋人 / 上下级.
- Edges are directed (`from` → `to`) and carry `since_chapter`.
  For a 血缘 edge, `detail` must say which side is senior
  （父亲/母亲/爷爷/奶奶/儿子/女儿……） — the age check (G2) reads the
  senior side from that wording ("X 是 Y 的爷爷/父亲…" or
  "Y 的爷爷是 X"), never from the edge direction: the sample book
  writes its grandparent edge junior -> senior. If the detail names
  no senior, G2 falls back to from = senior and says so.
- Aliases are settled in `bible/characters.md` first (`Aliases:` line
  under the heading). Relations may use an alias; the checker resolves
  it to the canonical name. Two people sharing a surname are never
  merged on that alone — parent/child and siblings are different people.

## Events — `state/events.json`

```json
{"id": "E01", "chapter": 1, "day": 1, "time": "上午",
 "place": "沈家老宅", "participants": ["沈昭"],
 "summary": "沈昭重生回到三年前，回到沈家老宅",
 "cause": "—", "effect": "发现书房抽屉的钥匙不见了（F01 立项）",
 "foreshadowing": ["F01"]}
```

- `id` is E01, E02, … in story order. `cause` is the id of the event
  that caused this one, or `—` for an origin event. `effect` must say
  what changed — an event with no effect is not an event.
- `time` is a coarse slot （清晨 / 上午 / 下午 / 晚上）, not a clock
  reading. It exists for one check only (G3): the same person in two
  events on the same day in the same slot. Two events on one day in
  different places are normal — a character may travel.
- `relations_formed` lists relations this event created, written as
  `A—B：type`, and must match an edge in `relations.json`.

## Timeline — `state/timeline.md`

One line per chapter: `Day N（第 M 章，E..）：…。—— X 线 [+ Y 线交汇]`.
The line names the thread(s) running in that chapter so parallel
threads are visible instead of silently interleaved.

## The checks — `scripts/check_graph.py`

```
python3 scripts/check_graph.py <book_dir> [--derive] [--render <out.md>] [--init]
```

| Rule | What it checks | Level |
|---|---|---|
| G1 | Dangling references: relation/event points at an unknown person, thread, event id or relation; event chapter has no chapter file | Blocking |
| G2 | Family age inversion: parent < 15 years older, grandparent < 30 years older (only when both ages are stated; senior side read from the detail wording, edge direction is not trusted); died before born | Blocking |
| G3 | One person in two events, same day, same time slot | Blocking |
| G4 | Knows-list line citing a thread (Fxx) as known by a character who took part in no event that planted or touched that thread | Blocking |
| G5 | Relation without type / outside the enum / without since_chapter / status; ended without until_chapter; event without id / chapter / day / place / participants / cause / effect; duplicate event id | Blocking |
| G6 | Dead assets: character / thread / prop (props only if `state/props.json` exists) unreferenced for >= 30 chapters | Warning |
| G7 | Ended relation, but both people still appear together in a later chapter or event | Warning |

G4 is deliberately narrow: only knows-lines that cite a thread id are
machine-checkable. The rest of the knows audit stays human (see
`checklists/continuity_audit.md`).

## Registration and rollback (Hard rule 18)

Relations and events are registered only in `CHAPTER_COMMIT`, together
with the chapter that created them, and the generated mirror
(`state/characters.json`) is regenerated in the same commit
(`check_graph.py --derive`). Revising a chapter rolls its graph
entries back first — a rolled-back relation or event must leave no
orphan edge behind. The rollback test in the v2.5.0 acceptance run
proves this on a scratch copy of the sample book.

## Pre-draft beats gate (v2.5.0)

Before any chapter is drafted — and before contracts are generated
from the outline — the whole outline must pass:

```
python3 scripts/beat_budget.py gate <user_outline.yaml>
python3 scripts/beat_budget.py gate --book <book_dir>
```

The gate checks every chapter: consecutive numbers from 1, a hook of
>= 10 chars, a known desire, >= 1 must_happen beat with text, and the
per-beat budgets (a beat below 200 chars zh / 100 words en fails).
It is blocking. A chapter that cannot fill its length is caught here,
not in the chapter audit after the prose is written. Self-test:
`python3 scripts/selftest_beat_budget.py`.
