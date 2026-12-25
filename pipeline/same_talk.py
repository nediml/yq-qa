"""Find talks that are on the site twice: data/same_talk.json.

  same_talk.py         # compare all transcripts (a few seconds) and write the file
  same_talk.py -v      # also print every pair with its scores

Most of EPIC Masjid's khutbahs are on his own channel too, often under another title, and
some talks were uploaded twice. A theme page lists each talk once, so this maps every copy
to the video that stands for the talk: {copy: main}. His own channel's upload is the main
one. Every video keeps its own page.

Same method as dedupe.py (6-word shingles), but both ways: a clip cut from a longer talk is
not a copy. Only shingles that start with a sampled word are kept, which is plenty for whole
talks. Pairs between REVIEW and SAME are printed for a human, who settles them in
themes.yaml (`same`, `different`). Taraweeh nights share the recitation and are left out.
"""
import re
import sys
import zlib
from collections import Counter, defaultdict

from common import DATA, SITE_TRANSCRIPTS, load_yaml, qa_ids, read_json, videos, write_json
from dedupe import COMMON, N, WORD

SAME_TALK = DATA / "same_talk.json"
SAME = 0.5       # share of the longer video's own words found in the other => the same talk
SAME_QA = 0.7    # Q&A sessions often answer two questions, and each half is also a clip
REVIEW = 0.25    # between REVIEW and SAME => a human decides,
CUT = 0.8        # unless nearly all of one is in the other: then it is a clip cut from it
SAMPLE = 6       # keep shingles whose first word hashes to 0 mod SAMPLE
MIN_SHINGLES = 15


def sampled(video_id: str, keep: dict[str, bool]) -> set[int]:
    text = " ".join(s[2] for s in read_json(SITE_TRANSCRIPTS / f"{video_id}.json")["segments"])
    ws = WORD.findall(text.lower().replace("’", "'"))
    out = set()
    for i in range(len(ws) - N + 1):
        w = ws[i]
        k = keep.get(w)
        if k is None:
            k = keep[w] = zlib.crc32(w.encode()) % SAMPLE == 0
        if k:
            out.add(hash(tuple(ws[i:i + N])))
    return out


def pairs(sh: dict[str, set[int]]) -> list[tuple[float, float, str, str]]:
    """(share of the longer, share of the shorter, id, id) for every pair worth a look."""
    index = defaultdict(list)
    for vid, s in sh.items():
        for k in s:
            index[k].append(vid)
    # A phrase in many videos is a formula (openings, du'as); a talk's own words are in few.
    rare = Counter()
    shared: Counter = Counter()
    for vids in index.values():
        if len(vids) <= COMMON + 1:
            rare.update(vids)
            for i, a in enumerate(vids):
                for b in vids[i + 1:]:
                    shared[(a, b) if a < b else (b, a)] += 1
    out = []
    for (a, b), n in shared.items():
        lo, hi = sorted((n / max(rare[a], 1), n / max(rare[b], 1)))
        if lo >= REVIEW:
            out.append((round(lo, 2), round(hi, 2), a, b))
    return sorted(out, reverse=True)


def main() -> int:
    conf = load_yaml("themes.yaml")
    vids = {v["id"]: v for v in videos()}
    skip = re.compile(conf["titles"]["taraweeh"])
    keep: dict[str, bool] = {}
    sh = {}
    for i, v in vids.items():
        if (SITE_TRANSCRIPTS / f"{i}.json").exists() and not skip.search(v["title"]):
            s = sampled(i, keep)
            if len(s) >= MIN_SHINGLES:
                sh[i] = s
    settled = {frozenset(p): True for p in conf.get("same") or []}
    settled |= {frozenset(p): False for p in conf.get("different") or []}

    parent = {i: i for i in vids}

    def root(i: str) -> str:
        while parent[i] != i:
            i = parent[i]
        return i

    qa = qa_ids(list(vids.values()))
    review = 0
    for lo, hi, a, b in pairs(sh):
        same = settled.get(frozenset((a, b)))
        need = SAME_QA if a in qa or b in qa else SAME
        if same is None and lo < need and hi < CUT:
            review += 1
            print(f"REVIEW {lo:.2f} {hi:.2f}  {a} {vids[a]['duration']}s {vids[a]['title'][:60]!r}\n"
                  f"                  {b} {vids[b]['duration']}s {vids[b]['title'][:60]!r}")
        if "-v" in sys.argv:
            print(f"{lo:.2f} {hi:.2f} {a} {b} {vids[a]['title'][:60]!r} / {vids[b]['title'][:60]!r}")
        if same or (same is None and lo >= need):
            parent[root(a)] = root(b)
    for p, same in settled.items():
        a, b = p
        if same and a in vids and b in vids:
            parent[root(a)] = root(b)

    groups = defaultdict(list)
    for i in vids:
        groups[root(i)].append(i)
    series = set(conf["series"])

    def rank(i: str):
        v = vids[i]
        return (not series & set(v.get("playlists") or []), v["channel"] != "Yasir Qadhi",
                v.get("uploadDate") or "9999", -(v["duration"] or 0), i)

    out = {}
    for g in groups.values():
        if len(g) > 1:
            main_id, *copies = sorted(g, key=rank)
            out |= {c: main_id for c in copies}
    write_json(SAME_TALK, dict(sorted(out.items())))
    print(f"{len(sh)} transcripts compared: {len(out)} copies of {len(set(out.values()))} talks, "
          f"{review} pairs to review -> {SAME_TALK}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
