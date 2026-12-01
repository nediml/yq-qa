"""Find videos that repeat an already-published session, before they are edited.

  dedupe.py            # every transcribed Q&A-playlist video that isn't done yet
  dedupe.py ID [ID..]  # only these (done videos too: they are compared with the others)
  dedupe.py --audit    # compare done videos with each other; writes nothing

Many clips are cut from Q&A sessions, and some sessions were uploaded twice.
Two Whisper runs over the same audio give near-identical text, so we compare
6-word shingles. A candidate whose shingles mostly occur in one done video is
written to data/duplicates.json, and prepare_jobs skips it. The site then lists
it as "also on YouTube" on the matching question pages. Borderline scores are
printed for a human to decide.
"""
import argparse
import re
import statistics
import sys
from collections import defaultdict

from common import (DUPLICATES, QUESTIONS, TRANSCRIPTS, duplicates, qa_ids, qa_section, read_json,
                    stage, videos, write_json)

N = 6            # words per shingle
DUP = 0.5        # share of a candidate's shingles found in one session => duplicate
REVIEW = 0.15    # between REVIEW and DUP => a human decides
COMMON = 3       # shingles seen in this many sessions are boilerplate ("allah knows best…")
PARTIAL = 25     # shingles shared with one done video => a lecture Q&A question may already be published
WORD = re.compile(r"[a-z0-9']+")


def shingles(video_id: str) -> dict[tuple, float]:
    """shingle -> time (s) of its first occurrence. Word times are interpolated within segments.
    For a lecture with a Q&A section (qa_sections.yaml), only the section counts."""
    ws: list[tuple[str, float]] = []
    since = qa_section(video_id) or 0
    for s in read_json(TRANSCRIPTS / f"{video_id}.json")["segments"]:
        if s["end"] < since:
            continue
        toks = WORD.findall(s["text"].lower().replace("’", "'"))
        span = max(s["end"] - s["start"], 0)
        ws += [(w, s["start"] + span * i / max(len(toks), 1)) for i, w in enumerate(toks)]
    out: dict[tuple, float] = {}
    for i in range(len(ws) - N + 1):
        out.setdefault(tuple(w for w, _ in ws[i:i + N]), ws[i][1])
    return out


def build_index(ids: list[str]) -> dict[tuple, list[tuple[str, float]]]:
    index: dict[tuple, list[tuple[str, float]]] = defaultdict(list)
    for vid in ids:
        for k, t in shingles(vid).items():
            index[k].append((vid, t))
    return index


def questions_of(video_id: str) -> list[dict]:
    return [read_json(p) for p in sorted(QUESTIONS.glob(f"{video_id}-*.json"))]


def match(cand: dict[tuple, float], index, exclude: str) -> dict | None:
    """Best-matching session for a candidate's shingles, with the matched range and time offset."""
    keys = [k for k in cand if len(index.get(k, ())) < COMMON]
    hits: dict[str, list[tuple[float, float]]] = defaultdict(list)  # vid -> [(session t, clip t)]
    for k in keys:
        for vid, t in index.get(k, ()):
            if vid != exclude:
                hits[vid].append((t, cand[k]))
    if not keys or not hits:
        return None
    best = max(hits, key=lambda v: len(hits[v]))
    h = hits[best]
    ts = sorted(t for t, _ in h)
    # Trim stray matches at either end (a phrase he repeats elsewhere in the session).
    lo, hi = ts[int(len(ts) * 0.02)], ts[min(len(ts) - 1, int(len(ts) * 0.98))]
    offset = statistics.median(c - s for s, c in h)  # clip time - session time
    return {"of": best, "from": round(lo), "to": round(hi), "score": round(len(h) / len(keys), 2),
            "offset": offset}


def partials(cand: dict[tuple, float], index, exclude: str) -> list[dict]:
    """Done videos that share a stretch of a lecture's Q&A section: the questions there may
    already be published (e.g. as an Ask YQ clip), so the editor skips them."""
    hits: dict[str, list[tuple[float, float]]] = defaultdict(list)  # vid -> [(done t, cand t)]
    for k, t in cand.items():
        if len(index.get(k, ())) < COMMON:
            for vid, st in index.get(k, ()):
                if vid != exclude:
                    hits[vid].append((st, t))
    out = []
    for vid, h in hits.items():
        if len(h) < PARTIAL:
            continue
        cs, ds = sorted(c for _, c in h), sorted(d for d, _ in h)
        cut = lambda xs: (xs[int(len(xs) * 0.05)], xs[min(len(xs) - 1, int(len(xs) * 0.95))])  # noqa: E731
        (lo, hi), (dlo, dhi) = cut(cs), cut(ds)
        qids = [q["id"] for q in questions_of(vid) if min(q["end"], dhi) > max(q["start"], dlo)]
        out.append({"of": vid, "n": len(h), "from": lo, "to": hi, "questions": qids})
    return sorted(out, key=lambda p: p["from"])


def map_questions(m: dict) -> list[dict]:
    out = []
    for q in questions_of(m["of"]):
        overlap = min(q["end"], m["to"]) - max(q["start"], m["from"])
        if overlap > 0 and overlap >= 0.5 * min(q["end"] - q["start"], m["to"] - m["from"] or 1):
            at = round(q["start"] + m["offset"])
            # Interpolated word times are a few seconds off; a clip usually starts at its question.
            out.append({"id": q["id"], "clipStart": at if at >= 30 else 0})
    return out


def mmss(s: float) -> str:
    s = int(s)
    return f"{s // 60}:{s % 60:02d}"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("ids", nargs="*")
    ap.add_argument("--audit", action="store_true")
    args = ap.parse_args()

    vids = {v["id"]: v for v in videos()}
    dups = duplicates()
    have = lambda i: (TRANSCRIPTS / f"{i}.json").exists()  # noqa: E731
    done = [i for i in vids if stage(i, dups) == "done" and have(i)]

    if args.audit:
        cands = done
    elif args.ids:
        cands = [i for i in args.ids if have(i)]
    else:
        qa = qa_ids(list(vids.values()))
        cands = [i for i in vids if i in qa and stage(i, dups) in ("transcribed", "prepared")]
    if not cands:
        print("nothing to check")
        return 0

    index = build_index(done)
    cand_sh = {c: shingles(c) for c in cands}
    found = 0
    for c in cands:
        m = match(cand_sh[c], index, exclude=c)
        title = vids[c]["title"][:70]
        if not args.audit and qa_section(c) is not None:
            for p in partials(cand_sh[c], index, exclude=c):
                print(f"{c}  PARTIAL {p['n']:>4} shingles at {mmss(p['from'])}–{mmss(p['to'])} ~ {p['of']} "
                      f"{' '.join(p['questions']) or '(no question)'}")
        if not m or m["score"] < REVIEW:
            if not args.audit:
                print(f"{c}  unique  {m['score'] if m else 0:.2f}  | {title}")
            continue
        qs = map_questions(m)
        where = f"{m['of']} {mmss(m['from'])}–{mmss(m['to'])}"
        qlist = ", ".join(f"{q['id']}@{q['clipStart']}s" for q in qs) or "no question"
        verdict = "DUP" if m["score"] >= DUP and qs else "REVIEW"
        print(f"{c}  {verdict:<6}  {m['score']:.2f}  {where} -> {qlist}  | {title}")
        if verdict == "DUP" and not args.audit:
            dups[c] = {k: m[k] for k in ("of", "from", "to", "score")} | {"questions": qs}
            found += 1

    # The same clip can sit in two playlists: flag candidate pairs so only one is edited.
    if not args.audit:
        seen: dict[tuple, str] = {}
        pairs: set[tuple[str, str]] = set()
        for c in cands:
            if c in dups:
                continue
            for k in cand_sh[c]:
                if k in seen and seen[k] != c:
                    pairs.add(tuple(sorted((seen[k], c))))
                seen.setdefault(k, c)
        for a, b in sorted(pairs):
            shared = len(cand_sh[a].keys() & cand_sh[b].keys())
            ratio = shared / max(1, min(len(cand_sh[a]), len(cand_sh[b])))
            if ratio >= REVIEW:
                print(f"{a} ~ {b}  REVIEW  {ratio:.2f}  candidates overlap each other")

    if found:
        write_json(DUPLICATES, dict(sorted(dups.items())))
        print(f"wrote {found} duplicate(s) to {DUPLICATES.name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
