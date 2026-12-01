"""List lectures that seem to end with a Q&A, for screening into qa_sections.yaml.

  find_qa_sections.py               # every transcribed lecture not screened yet
  find_qa_sections.py --chapters    # only those with a Q&A chapter (the reliable ones)
  find_qa_sections.py --ids         # ids only

A lecture is a candidate when a chapter title says Q&A / questions, or when a cue
("open the floor for Q&A", "first question"…) appears in its last 60%. Cues also
occur inside lectures ("the first question in the grave"), so every row needs a
human look: write the second the Q&A starts into qa_sections.yaml, or `none`.
"""
import argparse
import re

from common import ROOT, TRANSCRIPTS, load_yaml, mmss, qa_sections, read_json, videos

MIN_DURATION = 900   # shorter videos are clips, not lectures with a Q&A
MIN_TAIL = 180       # a Q&A shorter than this is not worth a job
CHAPTER = re.compile(r"(?i)\bq ?(&|and) ?a\b|\bquestions?\b")
CUE = re.compile(
    r"(?i)\b(q ?(&|and) ?a( session)?|question[- ]and[- ]answer|take (some|a few) questions"
    r"|first question|any questions|online questions|questions from online"
    r"|open (it|the floor) (up )?(for|to) (some )?(q|questions)|questions? from the (audience|floor))\b")


def candidate(v: dict) -> dict | None:
    dur = v.get("duration") or 0
    if dur < MIN_DURATION:
        return None
    if ch := next((c for c in v.get("chapters") or [] if CHAPTER.search(c["title"])), None):
        start, how = ch["start"], f"chapter: {ch['title']}"
    else:
        segs = read_json(TRANSCRIPTS / f"{v['id']}.json")["segments"]
        hit = next((s for s in segs if s["start"] > 0.4 * dur and CUE.search(s["text"])), None)
        if not hit:
            return None
        start, how = hit["start"], f"cue: {CUE.search(hit['text']).group(0)}"
    if dur - start < MIN_TAIL:
        return None
    return {"id": v["id"], "start": int(start), "duration": dur, "how": how, "title": v["title"]}


def snippet(video_id: str, start: float, chars: int = 320) -> str:
    segs = read_json(TRANSCRIPTS / f"{video_id}.json")["segments"]
    return " ".join(s["text"] for s in segs if s["end"] > start - 20)[:chars]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--chapters", action="store_true", help="only lectures with a Q&A chapter")
    ap.add_argument("--ids", action="store_true", help="print ids only")
    args = ap.parse_args()

    src = load_yaml("sources.yaml")
    qa_lists = set(src.get("qa_playlists") or [])
    skip = set(src.get("qa_videos") or {}) | set(src.get("no_qa") or {}) | set(qa_sections())
    rows = []
    for v in videos():
        if (v["id"] in skip or qa_lists & set(v.get("playlists") or [])
                or not (TRANSCRIPTS / f"{v['id']}.json").exists()):
            continue
        if (c := candidate(v)) and (not args.chapters or c["how"].startswith("chapter")):
            rows.append(c)
    for c in rows:
        if args.ids:
            print(c["id"])
            continue
        print(f"{c['id']}  {mmss(c['start'])} ({c['start']}s) of {mmss(c['duration'])}  {c['how'][:40]}  | {c['title'][:70]}")
        print(f"    {snippet(c['id'], c['start'])}")
    if not args.ids:
        print(f"{len(rows)} candidate(s); screened so far: {len(qa_sections())} in {(ROOT / 'qa_sections.yaml').name}")


if __name__ == "__main__":
    main()
