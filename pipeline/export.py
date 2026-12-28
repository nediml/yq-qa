"""Export Whisper transcripts to the compact form the site renders.

  export.py            # every transcript in work/transcripts with a data/videos file
  export.py ID [ID..]  # only these

work/transcripts/<id>.json (full Whisper output) -> data/transcripts/<id>.json:
{"segments": [[start, end, text], ...]}, times in seconds to 0.1 s, without the
words Whisper repeated over recitation or silence (loops.py), and with the spelling
variants in glossary.yaml rewritten to one form so search finds them.
Videos in data/unreadable.json get no transcript: Whisper made nonsense of all of it.
"""
import functools
import json
import re
import sys
from concurrent.futures import ProcessPoolExecutor

import loops
from common import ROOT, SITE_TRANSCRIPTS, TRANSCRIPTS, UNREADABLE, VIDEOS, load_yaml, read_json


@functools.cache
def glossary() -> list[tuple[re.Pattern, str]]:
    rules = []
    for canon, variants in (load_yaml("glossary.yaml") or {}).items():
        for v in sorted(variants, key=len, reverse=True):
            rules.append((re.compile(rf"\b{re.escape(v)}\b", re.IGNORECASE), canon))
    return rules


def normalise(text: str, rules) -> str:
    for pat, canon in rules:
        # Keep the first letter's case: "Madhab" -> "Madhhab", "madhab" -> "madhhab".
        text = pat.sub(lambda m: (canon[0].upper() if m.group(0)[0].isupper() else canon[0].lower()) + canon[1:], text)
    return text


PROMPTS = " ".join([
    # Whisper prompts used by transcribe.py over time; a silent intro can echo them.
    "Shaykh Yasir Qadhi answers questions about Islam: the Qur'an, hadith, the Sunnah, fiqh, aqeedah, "
    "salah, wudu, ghusl, Ramadan, zakat, Hajj, the Hanafi, Maliki, Shafi'i and Hanbali madhhabs, "
    "halal and haram, Sahih al-Bukhari, Ibn Taymiyyah, the Prophet ﷺ, sallallahu alayhi wa sallam.",
    "Shaykh Yasir Qadhi teaches about Islam: the Qur'an, tafsir, hadith, the Sunnah, the seerah of the "
    "Prophet ﷺ, the Sahabah, fiqh, aqeedah, salah, Ramadan, zakat, Hajj, the Hanafi, Maliki, Shafi'i and "
    "Hanbali madhhabs, Sahih al-Bukhari, Ibn Taymiyyah, sallallahu alayhi wa sallam.",
]).lower()


def leaked(seg: dict) -> bool:
    """A segment in the first seconds that only repeats words of the Whisper prompt."""
    t = re.sub(r"[^a-z' ]", "", seg["text"].lower()).strip()
    return seg["start"] < 5 and len(t) > 3 and t.rstrip("h") in re.sub(r"[^a-z' ]", "", PROMPTS)


def export(video_id: str, rules=None) -> bool:
    src = TRANSCRIPTS / f"{video_id}.json"
    if video_id in read_json(UNREADABLE):
        (SITE_TRANSCRIPTS / f"{video_id}.json").unlink(missing_ok=True)
        return False
    if not src.exists():
        return False
    rules = glossary() if rules is None else rules
    said = [{**s, "text": normalise(s["text"], rules)} for s in read_json(src)["segments"] if not leaked(s)]
    segs = [[round(s["start"], 1), round(s["end"], 1), s["text"]] for s in loops.clean(said)]
    SITE_TRANSCRIPTS.mkdir(parents=True, exist_ok=True)
    # One segment per line: readable diffs, and much smaller than indent=2.
    body = ",\n".join(f"  {json.dumps(s, ensure_ascii=False)}" for s in segs)
    (SITE_TRANSCRIPTS / f"{video_id}.json").write_text('{"segments": [\n' + body + "\n]}\n")
    return True


def main() -> int:
    ids = sys.argv[1:] or [p.stem for p in sorted(TRANSCRIPTS.glob("*.json"))]
    with ProcessPoolExecutor() as ex:
        n = sum(ex.map(export, [i for i in ids if (VIDEOS / f"{i}.json").exists()], chunksize=16))
    print(f"exported {n} transcript(s) to {SITE_TRANSCRIPTS.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
