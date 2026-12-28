"""Remove Whisper's repetition loops from a transcript. Used by export.py.

  loops.py ID [ID..]   # print what is cut from these videos

Over Arabic recitation, prayer, music or silence Whisper often writes one word or phrase dozens
of times ("I I I I…", "I can't really get the way to this." x 19). Nobody said those words, so
they are cut. Real repetition stays: a run is cut only when its timing is impossible (a sentence
in 0.02 s), when it fills a whole 30 s window, or when it repeats more than people do. Runs that
may be real ("Ameen") shrink to three and "…" from six repeats on.
"""
import re
import statistics
import sys

WINDOW = 29               # Whisper works in 30 s windows: a run that is one line this long is a loop
MAX_UNIT = 30             # longest phrase looked for, in words
VARIED = 40, 7, 12        # a loop that varies a little: 40 words made of 7 different ones, or 12 at impossible speed
SCRAPS = 3                # words between two loops that are cut with them ("omba of")
# Said over and over in prayer: never cut for their number alone, only shortened.
DEVOTIONAL = re.compile(
    r"\b(all?ah\w*|a+m[ei]+n|alhamd\w*|elhamd\w*|subhan\w*|astag\w*|akbar|takbir|ilaha|illa|rabb?\w*|"
    r"assalam\w*|salam|alaykum|bismillah|o lord|inshaa?\w*|mashaa?\w*)\b|[\u0600-\u06ff]")
# Called out in a crowd: need more repeats before they count as a loop.
CALLS = {"yes", "yeah", "no", "okay", "ok", "all right", "lets move", "lets go", "go ahead", "come on", "one more"}
LETTERS = re.compile(r"[^\W_]+")
GLUED = re.compile(r"(?=\S*[^\W_])(\S{1,14}?)\1{5,}")   # inside one long "word": D'I'I'I'I'I…, hul'a-hul'a-…


def plain(word: str) -> str:
    """Letters only, lower case; every number is "#", so "9. What? 10. What?" is one phrase."""
    w = "".join(LETTERS.findall(word.lower()))
    return "#" if w.isdigit() else w


def length(s: dict) -> float:
    return s["end"] - s["start"]


def span(segs: list[dict]) -> float:
    return max(0.05, segs[-1]["end"] - segs[0]["start"])


def spoken(s: dict) -> bool:
    """A line at the speed of speech."""
    return length(s) >= 0.5 and 0.5 <= len(s["text"].split()) / length(s) <= 5


def runs(ws: list[str]):
    """(start, end, words in the phrase) of every phrase said several times in a row."""
    i, n = 0, len(ws)
    while i < n:
        best = None
        for u in range(1, MAX_UNIT + 1):
            if i + 2 * u > n:
                break
            if ws[i] != ws[i + u]:
                continue
            j = i + u
            while j < n and ws[j] == ws[j - u]:
                j += 1
            if (j - i) / u >= (5 if u <= 2 else 4 if u <= 5 else 3) and (best is None or j - i > best[1] - i):
                best = (i, j, u)
        if best:
            yield best
            i = best[1]
        else:
            i += 1


def is_loop(phrase: str, words: int, reps: float, segs: list[dict]) -> bool:
    if len(segs) >= 4 and sum(length(s) < 0.2 for s in segs) >= max(2, 0.15 * len(segs)):
        return True                                    # phrases squeezed into no time at all
    if reps * words / span(segs) > 7:
        return True                                    # faster than anyone speaks
    if len(segs) == 1 and length(segs[0]) >= WINDOW:
        return True
    if phrase in ("thank you", "you thank", "thank") and statistics.median(map(length, segs)) >= 5:
        return True                                    # "Thank you." once per silent window
    if set(phrase) <= {"#", " "}:
        return len(segs) >= max(8, 0.8 * reps)         # a line per number; people count in one breath
    if "#" in phrase and len(segs) >= 5:
        return reps >= 5
    if DEVOTIONAL.search(phrase):
        return False
    if words == 1 and len(segs) < 5:
        return reps >= 15                              # "no, no, no, no" in one breath
    if segs[0]["start"] == 0 and len(segs) == 1:
        return True                                    # over the intro
    return reps >= (8 if len(segs) < 5 or phrase in CALLS else 5)


def varied(segs: list[dict], ws: list[str], line: list[int]):
    """(start, end) of stretches made of very few different words; line[k] is the segment of word k."""
    n, few, few_fast = VARIED
    for a in range(len(ws) - n + 1):
        win = ws[a:a + n]
        kinds = len(set(win))
        if kinds > few_fast or win.count("#") >= n // 2 or DEVOTIONAL.search(" ".join(win)):
            continue
        here = segs[line[a]:line[a + n - 1] + 1]
        fast = (sum(length(s) < 0.2 for s in here) >= 3
                or sum(len(s["text"].split()) for s in here) / span(here) > 7)
        if kinds > few and not fast:
            continue
        # Real words at the edges stay: spoken lines with other words in them, then single words.
        rare = {w for w in set(win) if win.count(w) < 3}
        real = {i for i in set(line[a:a + n]) if spoken(segs[i])
                and any(w in rare or w not in win for w in map(plain, segs[i]["text"].split()) if w)}
        keep = [w in rare or line[a + j] in real for j, w in enumerate(win)]
        x, y = 0, n
        while x < y and any(keep[x:x + 4]):
            x += 1
        while x < y and any(keep[max(x, y - 4):y]):
            y -= 1
        if y - x >= n // 4:
            yield a + x, a + y


def find(segs: list[dict]) -> tuple[list[list[int]], dict[int, int]]:
    """Over all words of the transcript: the ranges to cut, and {first: last + 1} of runs to shorten."""
    words = [w for s in segs for w in s["text"].split()]
    line = [i for i, s in enumerate(segs) for _ in s["text"].split()]
    idx = [k for k, w in enumerate(words) if plain(w)]
    ws = [plain(words[k]) for k in idx]
    cuts = [(k, k + 1) for k, w in enumerate(words) if len(w) >= 16 and GLUED.search(w)]
    short = {}
    for a, b, u in runs(ws):
        end = idx[b] if b < len(idx) else len(words)
        if is_loop(" ".join(ws[a:a + u]), u, (b - a) / u, segs[line[idx[a]]:line[idx[b - 1]] + 1]):
            cuts.append((idx[a], end))
        elif (b - a) / u >= 6:
            short[idx[a + 3 * u]] = end
    cuts += [(idx[a], idx[b - 1] + 1) for a, b in varied(segs, ws, [line[k] for k in idx])]

    near = lambda a, b: segs[line[b]]["start"] - segs[line[a]]["end"] <= 40  # noqa: E731
    merged: list[list[int]] = []

    def add(a: int, b: int, gap: int) -> None:
        if merged and (a <= merged[-1][1] or a - merged[-1][1] <= gap and near(merged[-1][1] - 1, a)):
            merged[-1][1] = max(b, merged[-1][1])
        else:
            merged.append([a, b])

    for a, b in sorted(cuts):
        add(a, b, SCRAPS)
    # Lines of a single word right next to a loop are scraps too ("p.k.a.", "b.h.a.").
    size = [len(s["text"].split()) for s in segs]

    def scrap(k: int) -> bool:
        return (0 <= k < len(words) and size[line[k]] == 1 and plain(words[k]) not in CALLS
                and not DEVOTIONAL.search(plain(words[k])))

    first, merged = merged, []
    for a, b in first:
        for _ in range(5):
            if scrap(a - 1) and near(a - 1, a):
                a -= 1
            if scrap(b) and near(b - 1, b):
                b += 1
        add(a, b, 0)
    if merged and merged[0][0] <= SCRAPS and segs[line[merged[0][0]]]["start"] < 35:
        merged[0][0] = 0
    return merged, short


def clean(segs: list[dict]) -> list[dict]:
    """The transcript without its loops, and without lines that hold no word at all ("...")."""
    cuts, short = find(segs)
    drop = {k for a, b in cuts for k in range(a, b)} | {k for a, b in short.items() for k in range(a, b)}
    out, k = [], 0
    for s in segs:
        words, changed = [], False
        for w in s["text"].split():
            if k in drop:
                changed = True
            elif k + 1 in short:
                words.append(w.rstrip(".,…") + "…")
                changed = True
            else:
                words.append(w)
            k += 1
        if any(map(plain, words)):
            out.append({**s, "text": " ".join(words)} if changed else s)
    return clean(out) if cuts else out      # a cut can bring two halves of a loop together


def main() -> int:
    from common import TRANSCRIPTS, mmss, read_json
    for vid in sys.argv[1:]:
        segs = read_json(TRANSCRIPTS / f"{vid}.json")["segments"]
        words = [(w, s["start"]) for s in segs for w in s["text"].split()]
        cuts, short = find(segs)
        for a, b in cuts:
            print(f"{vid} {mmss(words[a][1])} cut {b - a} words: {' '.join(w for w, _ in words[a:b])[:160]}")
        for a, b in short.items():
            print(f"{vid} {mmss(words[a][1])} shortened by {b - a} words")
    return 0


if __name__ == "__main__":
    sys.exit(main())
