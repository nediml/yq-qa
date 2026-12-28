"""Check data/questions against videos and taxonomy. Exit 1 on errors.

Also prints pipeline status per stage and warnings worth a human look.
"""
import re
import sys
from collections import Counter

import summaries
import themes
from common import (CHANNEL, QUESTIONS, ROOT, SITE_TRANSCRIPTS, UNREADABLE, duplicates, has_questions, load_yaml,
                    qa_ids, qa_section, read_json, stage, videos)

REQUIRED = {"id", "videoId", "index", "slug", "question", "answer", "start", "end",
            "category", "subcategory", "tags"}
OPTIONAL = {"asked"}
SLUG_RE = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")


def main() -> int:
    tax = {c["slug"]: {s["slug"] for s in c["subs"]} for c in load_yaml("taxonomy.yaml")}
    vids = {v["id"]: v for v in videos()}
    errors: list[str] = []
    warns: list[str] = []
    slugs: Counter = Counter()

    files = sorted(QUESTIONS.glob("*.json"))
    for f in files:
        rel = f.relative_to(ROOT)
        try:
            q = read_json(f)
        except ValueError as e:
            errors.append(f"{rel}: bad JSON ({e})")
            continue
        err = lambda msg: errors.append(f"{rel}: {msg}")  # noqa: E731

        keys = set(q)
        if missing := REQUIRED - keys:
            err(f"missing {sorted(missing)}")
            continue
        if extra := keys - REQUIRED - OPTIONAL:
            err(f"unknown keys {sorted(extra)}")
        if f.stem != q["id"] or q["id"] != f"{q['videoId']}-{q['index']:02d}":
            err(f"id/filename/index mismatch ({q['id']})")
        v = vids.get(q["videoId"])
        if not v:
            err(f"unknown video {q['videoId']}")
            continue
        if not (0 <= q["start"] < q["end"] <= (v["duration"] or 0) + 1):
            err(f"bad range {q['start']}–{q['end']} (duration {v['duration']})")
        if (sec := qa_section(q["videoId"])) is not None and q["start"] < sec - 180:
            warns.append(f"{rel}: starts {q['start']}s, before the Q&A section ({sec}s) — lecture content?")
        if q["category"] not in tax:
            err(f"unknown category {q['category']}")
        elif q["subcategory"] not in tax[q["category"]]:
            err(f"unknown subcategory {q['category']}/{q['subcategory']}")
        if not SLUG_RE.match(q["slug"]) or len(q["slug"]) > 80:
            err(f"bad slug {q['slug']!r}")
        slugs[q["slug"]] += 1
        if not q["question"].strip().endswith("?"):
            warns.append(f"{rel}: question doesn't end with '?'")
        if not (2 <= len(q["tags"]) <= 6) or any(t != t.lower() for t in q["tags"]):
            err(f"tags must be 2–6 lowercase strings: {q['tags']}")
        words = len(q["answer"].split())
        if words == 0:
            err("empty answer")
        elif words < 40:
            warns.append(f"{rel}: very short answer ({words} words)")
        span = q["end"] - q["start"]
        if span > 60 and words / (span / 60) < 60:
            warns.append(f"{rel}: {words} words for {span}s — possibly over-trimmed")

    for slug, n in slugs.items():
        if n > 1:
            errors.append(f"duplicate slug {slug!r} ({n}×)")

    # data/duplicates.json (dedupe.py): every reference must resolve.
    dups = duplicates()
    for clip, d in dups.items():
        err = lambda msg: errors.append(f"duplicates.json {clip}: {msg}")  # noqa: E731
        src = vids.get(d.get("of"))
        if clip not in vids:
            err("clip has no data/videos file")
        if not src:
            err(f"unknown session {d.get('of')}")
            continue
        if has_questions(clip):
            err("clip still has its own question files")
        if not (0 <= d["from"] < d["to"] <= (src["duration"] or 0) + 1):
            err(f"bad range {d['from']}–{d['to']} (duration {src['duration']})")
        for q in d["questions"]:
            if not (QUESTIONS / f"{q['id']}.json").exists() or not q["id"].startswith(f"{d['of']}-"):
                err(f"question {q['id']} missing or not in {d['of']}")
            if clip in vids and not 0 <= q["clipStart"] <= (vids[clip]["duration"] or 0):
                err(f"clipStart {q['clipStart']} outside the clip")

    # data/summaries (summaries.py): one per transcribed video, written for its current sections.
    have = {p.stem for p in summaries.SUMMARIES.glob("*.json")}
    for i in sorted(have - set(vids)):
        errors.append(f"data/summaries/{i}.json: unknown video")
    if left := [i for i, _ in summaries.todo()]:
        old = [i for i in left if i in have]
        warns.append(f"{len(left)} videos need a summary (summaries.py todo), {len(old)} of them because "
                     f"their sections changed: {' '.join(old[:10])}")
    transcribed = {p.stem for p in SITE_TRANSCRIPTS.glob("*.json")}
    print(f"summaries: {len(have & transcribed)} of {len(transcribed)} transcribed videos")
    for i in sorted(set(read_json(UNREADABLE)) & transcribed | set(read_json(UNREADABLE)) - set(vids)):
        errors.append(f"data/unreadable.json: {i} has a transcript or is not a video")

    # data/channel.json (channel.py): every listed video has a file, every file's
    # playlists are known.
    if CHANNEL.exists():
        ch = read_json(CHANNEL)
        known = {p["id"] for p in ch["playlists"] + ch["extra"]}
        listed = {i for p in ch["playlists"] + ch["extra"] for i in p["videos"]} | set(ch["other"])
        for i in sorted(listed - set(vids)):
            errors.append(f"channel.json: {i} has no data/videos file")
        for v in vids.values():
            if "playlist" in v:
                errors.append(f"data/videos/{v['id']}.json: old `playlist` field (run channel.py)")
            for p in v.get("playlists") or []:
                if p not in known:
                    errors.append(f"data/videos/{v['id']}.json: unknown playlist {p}")
        have = {p.stem for p in SITE_TRANSCRIPTS.glob("*.json")}
        h = lambda ids: sum(vids[i]["duration"] or 0 for i in ids if i in vids) / 3600  # noqa: E731
        print(f"index: {len(listed & have)}/{len(listed)} videos transcribed "
              f"({h(listed & have):.0f} of {h(listed):.0f} h), {len(ch['playlists'])} playlists")

    # themes.yaml, data/themes.json (themes.py), data/same_talk.json (same_talk.py).
    conf, sorted_, copies = load_yaml("themes.yaml"), themes.load(), themes.copies()
    known_themes = themes.slugs(conf)
    if len(set(known_themes)) != len(known_themes):
        errors.append("themes.yaml: a theme slug is used twice")
    for t in {t for ts in conf["series"].values() for t in ts} | set(conf["topics"].values()):
        if t not in known_themes:
            errors.append(f"themes.yaml: unknown theme {t}")
    for key in conf["topics"]:
        cat, _, s = key.partition("/")
        if cat not in tax or s and s not in tax[cat]:
            errors.append(f"themes.yaml: unknown topic {key}")
    for i, ts in sorted_.items():
        if i not in vids:
            errors.append(f"themes.json: unknown video {i}")
        if set(ts) - set(known_themes) or not len(set(ts)) == len(ts) <= themes.MAX:
            errors.append(f"themes.json {i}: bad themes {ts}")
    for c, m in copies.items():
        if c not in vids or m not in vids or m in copies:
            errors.append(f"same_talk.json: bad pair {c} -> {m}")
        elif sorted_.get(c) != sorted_.get(m):
            errors.append(f"themes.json {c}: differs from {m}, the same talk (themes.py rules)")
    if left := [i for i in vids if i not in sorted_]:
        warns.append(f"{len(left)} videos not sorted into themes yet (themes.py todo): {' '.join(left[:10])}")
    print(f"themes: {len(known_themes)}, {sum(bool(t) for t in sorted_.values())}/{len(vids)} videos in one, "
          f"{len(copies)} second uploads")

    qa = qa_ids(list(vids.values()))
    st = Counter(stage(v, dups) for v in vids if v in qa or has_questions(v))
    print(f"q&a videos: {len(qa)}  " + "  ".join(f"{k}={n}" for k, n in sorted(st.items())))
    print(f"questions: {len(files)}")
    for w in warns:
        print(f"WARN  {w}")
    for e in errors:
        print(f"ERROR {e}")
    print("OK" if not errors else f"{len(errors)} error(s)")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
