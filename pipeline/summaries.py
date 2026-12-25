"""Short summaries for the video pages: data/summaries/<id>.json.

  summaries.py todo              # ids without an up-to-date summary, newest first, with ~tokens
  summaries.py batches [N]       # split the todo list into jobs of about BATCH tokens; write the first N
  summaries.py prepare NAME IDS  # one job for these ids: work/summaries/NAME.txt
  summaries.py check FILE        # validate a writer's JSON and write data/summaries/<id>.json

A writer (a Claude subagent following SUMMARIES.md) reads a job and writes
{id: {"summary": str, "sections": [str, …]}}, one sentence per section. The
sections are the video's chapters as the site shows them (data/chapters, else
YouTube's), so a video whose chapters change needs a new summary: `todo` lists it.
"""
import json
import re
import sys
import textwrap

from common import CHANNEL, DATA, ROOT, SITE_TRANSCRIPTS, VIDEOS, WORK, read_json, write_json

SUMMARIES = DATA / "summaries"
CHAPTERS = DATA / "chapters"
JOBS = WORK / "summaries"
BATCH = 70_000    # tokens of transcript per job
MAX_WORDS = 30    # per sentence
SHORT = 300       # seconds: up to this, a video without sections gets one sentence
WIDTH = 900       # characters per line in a job, so no line is cut when it is read
EMPTY = 80        # a section with fewer characters than this may stay blank without a note
# Whisper loops over silence and music: "A'a'a'a…", or one phrase said dozens of times.
LOOP = re.compile(r"(.{1,8}?)\1{5,}|(\S.{8,80}?)\2{3,}", re.S)
VAGUE = re.compile(r"^(in this (section|part|video|clip)|this (section|part|video|clip)|(he|the speaker|the shaykh|shaykh yasir|yasir qadhi) "
                   r"(also |then |briefly )?(talks|speaks|discusses|covers|touches|goes over|goes on)\b)", re.I)
# A full stop followed by a capital ends a sentence, except after an initial or a title.
SENTENCE = re.compile(r"(?<!\b[A-Za-z])(?<!\bDr)(?<!\bSt)(?<!\bMr)(?<!\bSh)(?<!\bvs)[.!?][\"”’')]*\s+(?=[\"“‘'(]?[A-Z\d])")


def clean(text: str) -> str:
    return LOOP.sub(lambda m: (m[1] or m[2]) * 2 + "…" if len(m[0]) >= 16 else m[0], text)


def marks(v: dict) -> list[dict]:
    """The video's sections, chosen as chaptersOf() in site/src/lib/data.ts does."""
    p = CHAPTERS / f"{v['id']}.json"
    made = read_json(p)["chapters"] if p.exists() else []
    if made:
        return made
    yt = [{"start": c["start"], "title": "Opening" if re.fullmatch(r"<Untitled Chapter \d+>", c["title"]) else c["title"]}
          for c in v.get("chapters") or []]
    return yt if len(yt) > 1 else []


def split(v: dict) -> list[str]:
    """The transcript cut at the sections: [before the first one, section 1, section 2, …]."""
    out, ms = [[]], marks(v)
    for start, _, text in read_json(SITE_TRANSCRIPTS / f"{v['id']}.json")["segments"]:
        while len(out) <= len(ms) and start >= ms[len(out) - 1]["start"] - 0.001:
            out.append([])
        out[-1].append(text.strip())
    out += [[] for _ in range(len(ms) + 1 - len(out))]
    return [clean(" ".join(x)) for x in out]


def fresh(v: dict) -> bool:
    p = SUMMARIES / f"{v['id']}.json"
    return p.exists() and [s["start"] for s in read_json(p)["sections"]] == [m["start"] for m in marks(v)]


def tokens(vid: str) -> int:
    return sum(len(s[2]) for s in read_json(SITE_TRANSCRIPTS / f"{vid}.json")["segments"]) // 4


def todo() -> list[tuple[str, int]]:
    order = {u[0]: i for i, u in enumerate(read_json(CHANNEL).get("uploads") or [])}
    vids = [v for p in VIDEOS.glob("*.json") if (SITE_TRANSCRIPTS / p.name).exists() and not fresh(v := read_json(p))]
    vids.sort(key=lambda v: (v.get("uploadDate") or "", -order.get(v["id"], 10**6)), reverse=True)
    return [(v["id"], tokens(v["id"])) for v in vids]


def clock(s: float) -> str:
    h, m = divmod(int(s) // 60, 60)
    return f"{h}:{m:02d}:{int(s) % 60:02d}" if h else f"{m}:{int(s) % 60:02d}"


def prepare(name: str, ids: list[str]) -> None:
    names = {p["id"]: p["title"] for k in ("playlists", "extra") for p in read_json(CHANNEL)[k]}
    out = []
    for vid in ids:
        v = read_json(VIDEOS / f"{vid}.json")
        ms, parts = marks(v), split(v)
        lists = ", ".join(names[p] for p in (v.get("playlists") or [])[:2] if p in names)
        out.append(f"=== {vid}\ntitle: {' | '.join(filter(None, [v['title'], clock(v.get('duration') or 0), lists, f'{len(ms)} sections' if ms else 'no sections']))}")
        if ms and parts[0]:
            out.append("[before the first section: no sentence for this]")
        out += textwrap.wrap(parts[0], WIDTH)
        for i, m in enumerate(ms):
            out.append(f"## {i + 1}. {m['title']}")
            out += textwrap.wrap(parts[i + 1], WIDTH) or ["[nothing said]"]
        out.append("")
    JOBS.mkdir(parents=True, exist_ok=True)
    (JOBS / f"{name}.txt").write_text("\n".join(out))
    n = sum(max(1, len(marks(read_json(VIDEOS / f"{i}.json")))) for i in ids)
    print(f"{name}: {len(ids)} videos, {n} sentences, ~{sum(map(tokens, ids)) // 1000}k tokens, {len(out)} lines -> {JOBS / f'{name}.txt'}")


def batches(limit: int) -> None:
    """Whole videos only; a job closes once it reaches BATCH tokens."""
    jobs, size = [[]], 0
    for vid, n in todo():
        if jobs[-1] and size + n > BATCH:
            jobs.append([])
            size = 0
        jobs[-1].append(vid)
        size += n
    for ids in jobs[:limit]:
        if ids:
            prepare(ids[0], ids)   # named after its first video, so a name is never reused for other videos
    print(f"{len(jobs)} jobs in all")


def sentence_errors(text: str, most: int = 1) -> list[str]:
    parts = [p for p in SENTENCE.split(text) if p]
    errs = []
    if text != text.strip() or "\n" in text:
        errs.append("extra white space")
    if not re.search(r"[.!?][\"”’')]*$", text):
        errs.append("no full stop at the end")
    if len(parts) > most:
        errs.append(f"{len(parts)} sentences (at most {most})")
    if any(len(p.split()) > MAX_WORDS for p in parts):
        errs.append(f"{max(len(p.split()) for p in parts)} words in a sentence (at most {MAX_WORDS})")
    if ";" in text:
        errs.append("semicolon")
    if VAGUE.match(text):
        errs.append("says what he talks about, not what he says")
    if re.search(r"\*\*|^#|^- ", text):
        errs.append("markdown")
    return errs


def check(path: str) -> None:
    done, blank, bad = 0, [], []
    for vid, s in json.loads(open(path).read()).items():
        v = read_json(VIDEOS / f"{vid}.json")
        ms, errs = marks(v), []
        summary, texts = (s.get("summary") or ""), s.get("sections")
        parts = split(v)
        if not isinstance(texts, list) or len(texts) != len(ms):
            errs.append(f"{len(texts or [])} section sentences for {len(ms)} sections")
        else:
            for i, t in enumerate(texts):
                if t == "":
                    if len(parts[i + 1]) >= EMPTY:
                        blank.append(f"{vid} #{i + 1} {ms[i]['title']}")
                else:
                    errs += [f"#{i + 1}: {e}" for e in sentence_errors(t)]
            said = [t.lower() for t in texts if t]
            if len(set(said)) < len(said):
                errs.append("two sections have the same sentence")
        if summary or sum(map(len, parts)) >= EMPTY:
            errs += [f"summary: {e}" for e in sentence_errors(summary, 1 if ms or (v.get("duration") or 0) <= SHORT else 3)]
        if errs:
            bad.append(f"{vid}: " + "; ".join(errs))
            continue
        write_json(SUMMARIES / f"{vid}.json",
                   {"id": vid, "summary": summary, "sections": [{"start": m["start"], "text": t} for m, t in zip(ms, texts)]})
        done += 1
    print(f"{done} videos written to {SUMMARIES.relative_to(ROOT)}")
    for b in blank:
        print(f"left blank: {b}")
    if bad:
        sys.exit("ERRORS\n" + "\n".join(bad))


if __name__ == "__main__":
    cmd, args = (sys.argv[1] if len(sys.argv) > 1 else ""), sys.argv[2:]
    if cmd == "todo":
        rows = todo()
        for vid, n in rows:
            print(f"{vid}\t{n}")
        print(f"{len(rows)} videos, ~{sum(n for _, n in rows) / 1e6:.1f}M tokens", file=sys.stderr)
    elif cmd == "batches":
        batches(int(args[0]) if args else 10**6)
    elif cmd == "prepare" and len(args) > 1:
        prepare(args[0], args[1:])
    elif cmd == "check" and args:
        check(args[0])
    else:
        sys.exit(__doc__)
