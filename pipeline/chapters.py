"""Chapters made from a video's transcript: data/chapters/<id>.json.

  chapters.py prepare IDS        # work/chapters/<id>.txt: "<start>\t<text>", one transcript line per row
  chapters.py check ID FILE      # validate an editor's chapter list and write data/chapters/<id>.json

An editor (a Claude subagent following CHAPTERS.md) reads the job and writes a
JSON list of {"start", "title"}. `check` accepts only starts that are the exact
start of a transcript line, ascending and at least MIN_GAP apart, so a chapter
link lands on the sentence where the topic begins.
"""
import json
import sys

from common import DATA, SITE_TRANSCRIPTS, WORK, VIDEOS, read_json, write_json

CHAPTERS = DATA / "chapters"
JOBS = WORK / "chapters"
MIN_GAP = 45      # seconds between chapter starts
MAX_TITLE = 70    # characters


def segments(vid: str) -> list[list]:
    return read_json(SITE_TRANSCRIPTS / f"{vid}.json")["segments"]


def prepare(ids: list[str]) -> None:
    JOBS.mkdir(parents=True, exist_ok=True)
    for vid in ids:
        v = read_json(VIDEOS / f"{vid}.json")
        rows = [f"{s[0]:g}\t{s[2]}" for s in segments(vid)]
        head = f"# {v['title']}\n# {vid} · {v.get('duration') or 0} s · {len(rows)} lines\n"
        (JOBS / f"{vid}.txt").write_text(head + "\n".join(rows) + "\n")
        print(f"{vid}: {len(rows)} lines -> {JOBS / f'{vid}.txt'}")


def check(vid: str, path: str) -> None:
    starts = {round(s[0], 3) for s in segments(vid)}
    duration = read_json(VIDEOS / f"{vid}.json").get("duration") or 0
    chs = json.loads(open(path).read())
    errors, prev = [], None
    for i, c in enumerate(chs):
        start, title = c.get("start"), (c.get("title") or "").strip()
        if not isinstance(start, (int, float)) or round(start, 3) not in starts:
            errors.append(f"#{i + 1} {start}: not the start of a transcript line")
        elif prev is not None and start - prev < MIN_GAP:
            errors.append(f"#{i + 1} {start}: {start - prev:.0f} s after the previous chapter (min {MIN_GAP})")
        elif duration and start >= duration:
            errors.append(f"#{i + 1} {start}: past the end of the video")
        if not title or len(title) > MAX_TITLE or title.endswith("."):
            errors.append(f"#{i + 1} title {title!r}: empty, over {MAX_TITLE} chars, or ends with a full stop")
        prev = start if isinstance(start, (int, float)) else prev
    if len(chs) < 2:
        errors.append("fewer than 2 chapters")
    if errors:
        sys.exit(f"{vid}: " + "; ".join(errors))
    write_json(CHAPTERS / f"{vid}.json",
               {"id": vid, "chapters": [{"start": c["start"], "title": c["title"].strip()} for c in chs]})
    print(f"{vid}: {len(chs)} chapters -> {CHAPTERS / f'{vid}.json'}")


if __name__ == "__main__":
    cmd, args = sys.argv[1], sys.argv[2:]
    if cmd == "prepare":
        prepare(args)
    elif cmd == "check":
        check(*args)
    else:
        sys.exit(__doc__)
