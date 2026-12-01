"""List lectures that seem to end with a Q&A, for screening into qa_sections.yaml.

  find_qa_sections.py               # every transcribed lecture not screened yet
  find_qa_sections.py --chapters    # only those with a Q&A chapter (the reliable ones)
  find_qa_sections.py --ids         # ids only

A lecture is a candidate when a late chapter says Q&A / questions, or when a cue
("open the floor for Q&A", "first question"…) appears in its last 60%. Cues also
occur inside lectures ("the first question in the grave"), so every row needs a
human look: write the second the Q&A starts into qa_sections.yaml, or `none`.
"""
import argparse
import re

from common import ROOT, TRANSCRIPTS, load_yaml, mmss, qa_sections, read_json, videos

MIN_DURATION = 900   # shorter videos are clips, not lectures with a Q&A
MIN_TAIL = 180       # a Q&A shorter than this is not worth a job
QA_CHAPTER = re.compile(r"(?i)\bq ?(&|and) ?a\b|questions? (and|&) answers?")
Q_CHAPTER = re.compile(r"(?i)\bquestions?\b|\bq\d")  # "Question 3: Who grants…" can structure a lecture
CUE = re.compile(
    r"(?i)\b(q ?(&|and) ?a( session)?|question[- ]and[- ]answer|take (some|a few) questions"
    r"|any (quick )?questions|online questions|questions from online"
    r"|open (it|the floor) (up )?(for|to) (some |a few )?(q|questions)|questions? from the (audience|floor))\b")
WEAK_CUE = re.compile(r"(?i)\bfirst question\b")  # often a teaching device; used only without a CUE


def candidate(v: dict) -> dict | None:
    dur = v.get("duration") or 0
    if dur < MIN_DURATION:
        return None
    # Early "question" chapters are lecture topics ("Question 2: Why am I here?"); a closing
    # Q&A sits late. "Q&A" chapters count after 30% of the video, other "question" ones after 50%.
    if ch := next((c for c in v.get("chapters") or []
                   if (QA_CHAPTER.search(c["title"]) and c["start"] > 0.3 * dur)
                   or (Q_CHAPTER.search(c["title"]) and c["start"] > 0.5 * dur)), None):
        start, how = ch["start"], f"chapter: {ch['title']}"
    else:
        segs = read_json(TRANSCRIPTS / f"{v['id']}.json")["segments"]
        tail = [s for s in segs if s["start"] > 0.4 * dur]
        cue = next((s for s in tail if CUE.search(s["text"])), None) and CUE
        cue = cue or (next((s for s in tail if WEAK_CUE.search(s["text"])), None) and WEAK_CUE)
        if not cue:
            return None
        hit = next(s for s in tail if cue.search(s["text"]))
        start, how = hit["start"], f"cue: {cue.search(hit['text']).group(0)}"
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
