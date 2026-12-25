"""Sort videos into the themes of themes.yaml: data/themes.json ({id: [theme, …]}, main theme first).

  themes.py rules              # fill in every video that a rule decides (series, titles, Q&A topics)
  themes.py todo               # ids still without an entry
  themes.py prepare [SIZE]     # work/themes/NN.txt: the todo videos, SIZE per batch (default 170)
  themes.py check FILE [FILE]  # validate sorters' answers (work/themes/NN.out.txt) and save them
  themes.py set ID THEME [THEME]   # set one by hand ("-" for no theme)
  themes.py stats              # videos per theme

A sorter (a Claude subagent) reads a batch and writes one line per video: the id, a tab, then
one or two theme slugs separated by a comma, the main one first, or "-" for no theme.

No theme ([]) is for announcements and for Q&A sessions on several subjects, whose answers are
under the Q&A topics. A copy of a talk (data/same_talk.json) takes the themes of its main video.
`rules` never changes an entry that is already there.
"""
import json
import re
import sys
from collections import Counter

from common import CHANNEL, DATA, SITE_TRANSCRIPTS, WORK, duplicates, load_yaml, qa_ids, qa_section, \
    questions_by_video, read_json, videos

THEMES = DATA / "themes.json"
SAME_TALK = DATA / "same_talk.json"
JOBS = WORK / "themes"
MAX = 2           # themes per video
SHORT_QA = 3      # a Q&A video with more questions than this is a session, not a clip


def slugs(conf: dict) -> list[str]:
    return [t["slug"] for h in conf["headings"] for t in h["themes"]]


def load() -> dict[str, list[str]]:
    return read_json(THEMES) if THEMES.exists() else {}


def save(themes: dict[str, list[str]]) -> None:
    """One line per video, so a daily run changes only its own lines."""
    rows = [f"  {json.dumps(i)}: {json.dumps(t)}" for i, t in sorted(themes.items())]
    THEMES.write_text("{\n" + ",\n".join(rows) + "\n}\n")


def copies() -> dict[str, str]:
    return read_json(SAME_TALK) if SAME_TALK.exists() else {}


def by_topic(qs: list[dict], topics: dict[str, str]) -> list[str] | None:
    """Themes of a Q&A video from its questions; [] = several subjects; None = has to be read."""
    found = Counter(topics.get(f"{q['category']}/{q['subcategory']}") or topics.get(q["category"]) for q in qs)
    if not found or None in found and len(qs) <= SHORT_QA:
        return None
    if len(found) == 1:
        return list(found)          # one subject, however many questions
    names = [t for t, _ in found.most_common()]
    return names if len(qs) <= SHORT_QA and len(names) <= MAX else []


def rules() -> None:
    conf, themes, vids = load_yaml("themes.yaml"), load(), videos()
    qa, qs, dups, copy = qa_ids(vids), questions_by_video(), duplicates(), copies()
    by_id = {q["id"]: q for l in qs.values() for q in l}
    titles = {k: re.compile(p) for k, p in conf["titles"].items()}
    how: Counter = Counter()
    for v in vids:
        i = v["id"]
        if i in themes:
            continue
        got, why = None, ""
        if series := next((conf["series"][p] for p in v.get("playlists") or [] if p in conf["series"]), None):
            got, why = series, "series"
        elif hit := next((k for k, p in titles.items() if p.search(v["title"])), None):
            got, why = [hit], "title"
        elif i in qa and qa_section(i) is None:
            own = qs.get(i) or [by_id[q["id"]] for q in dups.get(i, {}).get("questions", []) if q["id"] in by_id]
            got, why = by_topic(own, conf["topics"]), "Q&A topic"
        if got is not None:
            themes[i] = got
            how[why] += 1
    # The main video decides for its copies. A new main (his channel often uploads a talk after
    # EPIC did) takes over the themes its older copy already has.
    for c, m in copy.items():
        if m not in themes and c in themes:
            themes[m] = themes[c]
            how["copy"] += 1
        if m in themes and themes.get(c) != themes[m]:
            themes[c] = themes[m]
            how["copy"] += 1
    save(themes)
    print(f"sorted by rule: {dict(how)}; {len(themes)}/{len(vids)} done")


def todo() -> list[dict]:
    themes, copy = load(), copies()
    return [v for v in videos() if v["id"] not in themes and copy.get(v["id"]) is None]


def words(video_id: str) -> str:
    """Where a video has no chapters: some of what is said near the start and in the middle.
    The first minutes of a khutbah are the same Arabic formula every week."""
    path = SITE_TRANSCRIPTS / f"{video_id}.json"
    if not path.exists():
        return ""
    text = " ".join(s[2] for s in read_json(path)["segments"])
    if len(text) < 1100:
        return text[:900]
    cut = lambda at, n: text[int(len(text) * at):][:n].split(" ", 1)[-1]  # noqa: E731
    return f"{cut(0.08, 380)} […] {cut(0.45, 380)}"


def prepare(size: int = 170) -> None:
    conf, need = load_yaml("themes.yaml"), todo()
    names = {p["id"]: p["title"] for k in ("playlists", "extra") for p in read_json(CHANNEL)[k]}
    qs = questions_by_video()
    guide = ["# Themes: slug — what belongs there"]
    for h in conf["headings"]:
        guide += [f"## {h['name']}"]
        guide += [f"- {t['slug']} — {t['name']}. {t['about']} {t.get('sort', '')}".rstrip() for t in h["themes"]]
    JOBS.mkdir(parents=True, exist_ok=True)
    for old in JOBS.glob("*.txt"):
        old.unlink()
    (JOBS / "guide.txt").write_text("\n".join(guide) + "\n")
    need.sort(key=lambda v: (v.get("playlists") or ["~"])[0])
    n = 0
    for at in range(0, len(need), size):
        rows = []
        for v in need[at:at + size]:
            i = v["id"]
            made = DATA / "chapters" / f"{i}.json"
            marks = read_json(made)["chapters"] if made.exists() else []
            marks = marks or (v.get("chapters") if len(v.get("chapters") or []) > 1 else []) or []
            where = ", ".join(names.get(p, p)[:40] for p in v.get("playlists") or []) or "no playlist"
            rows.append(f"### {i} | {v['title']}\n{round((v['duration'] or 0) / 60)} min, {where}")
            if marks:
                rows.append("Chapters: " + "; ".join(m["title"] for m in marks[:16]))
            if qs.get(i) and len(marks) < 2:
                rows.append("Questions: " + " / ".join(q["question"][:140] for q in qs[i][:4]))
            elif len(marks) < 4:
                rows.append("Said: " + words(i))
        n += 1
        (JOBS / f"{n:02d}.txt").write_text("\n".join(rows) + "\n")
    print(f"{len(need)} videos in {n} batches -> {JOBS}")


def check(paths: list[str]) -> None:
    known, themes, ids = set(slugs(load_yaml("themes.yaml"))), load(), {v["id"] for v in videos()}
    bad = 0
    for path in paths:
        job = path.replace(".out.txt", ".txt")
        want = re.findall(r"^### (\S+) \|", open(job).read(), re.M)
        got, errors = {}, []
        for line in open(path).read().splitlines():
            if not line.strip():
                continue
            vid, _, rest = line.partition("\t")
            ts = [] if rest.strip() == "-" else [t.strip() for t in rest.split(",")]
            if vid not in ids:
                errors.append(f"unknown id {vid!r}")
            elif rest.strip() == "" or len(ts) > MAX or len(set(ts)) != len(ts) or set(ts) - known:
                errors.append(f"{vid}: bad themes {rest!r}")
            else:
                got[vid] = ts
        errors += [f"{i}: missing" for i in want if i not in got]
        errors += [f"{i}: not in this batch" for i in got if i not in want]
        if errors:
            bad += 1
            print(f"{path}: " + "; ".join(errors[:20]))
            continue
        themes |= got
        print(f"{path}: {len(got)} videos sorted")
    if bad:
        sys.exit(1)
    save(themes)
    rules()   # copies take over the new themes


def set_one(vid: str, ts: list[str]) -> None:
    ts = [] if ts == ["-"] else ts
    if set(ts) - set(slugs(load_yaml("themes.yaml"))) or len(ts) > MAX or vid not in {v["id"] for v in videos()}:
        sys.exit(f"{vid}: unknown video or bad themes {ts}")
    themes = load()
    themes[vid] = ts
    themes |= {c: ts for c, m in copies().items() if m == vid}
    save(themes)


def stats() -> None:
    conf, themes, copy = load_yaml("themes.yaml"), load(), copies()
    main, both = Counter(), Counter()
    for i, ts in themes.items():
        if i not in copy and ts:
            main[ts[0]] += 1
            both.update(ts)
    for h in conf["headings"]:
        print(h["name"])
        for t in h["themes"]:
            print(f"  {both[t['slug']]:4} ({main[t['slug']]:3} main)  {t['name']}")
    print(f"no theme: {sum(not t for t in themes.values())}; copies: {len(copy)}; todo: {len(todo())}")


if __name__ == "__main__":
    cmd, args = (sys.argv + [""])[1], sys.argv[2:]
    if cmd == "rules":
        rules()
    elif cmd == "todo":
        print("\n".join(f"{v['id']}\t{v['title']}" for v in todo()))
    elif cmd == "prepare":
        prepare(*map(int, args))
    elif cmd == "check" and args:
        check(args)
    elif cmd == "set" and len(args) > 1:
        set_one(args[0], args[1:])
    elif cmd == "stats":
        stats()
    else:
        sys.exit(__doc__)
