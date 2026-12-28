"""Shared paths and helpers for the pipeline scripts."""
import functools
import json
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
VIDEOS = DATA / "videos"
QUESTIONS = DATA / "questions"
DUPLICATES = DATA / "duplicates.json"  # clip id -> the session it repeats (see dedupe.py)
CHANNEL = DATA / "channel.json"        # the channel's playlists in its order (see channel.py)
UNREADABLE = DATA / "unreadable.json"  # video id -> why its transcript is not shown (see export.py)
SITE_TRANSCRIPTS = DATA / "transcripts"  # compact transcripts the site renders (see export.py)
WORK = ROOT / "work"
AUDIO = WORK / "audio"
TRANSCRIPTS = WORK / "transcripts"
JOBS = WORK / "jobs"


def load_yaml(name: str):
    return yaml.safe_load((ROOT / name).read_text())


def read_json(path: Path):
    return json.loads(path.read_text())


def write_json(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n")


def videos() -> list[dict]:
    return [read_json(p) for p in sorted(VIDEOS.glob("*.json"))]


def has_questions(video_id: str) -> bool:
    return any(QUESTIONS.glob(f"{video_id}-*.json"))


def questions_by_video() -> dict[str, list[dict]]:
    out: dict[str, list[dict]] = {}
    for p in sorted(QUESTIONS.glob("*.json")):
        q = read_json(p)
        out.setdefault(q["videoId"], []).append(q)
    return out


@functools.cache
def qa_sections() -> dict[str, float | None]:
    """qa_sections.yaml: lecture id -> second its closing Q&A starts, or None (screened, no Q&A)."""
    path = ROOT / "qa_sections.yaml"
    raw = (yaml.safe_load(path.read_text()) or {}) if path.exists() else {}
    return {str(k): (v if isinstance(v, (int, float)) and not isinstance(v, bool) else None)
            for k, v in raw.items()}


def qa_section(video_id: str) -> float | None:
    return qa_sections().get(video_id)


def qa_ids(vids: list[dict] | None = None) -> set[str]:
    """Videos that go through curated Q&A editing: in a qa_playlist or qa_videos, or a lecture
    with a Q&A section; never no_qa."""
    src = load_yaml("sources.yaml")
    qa, no = set(src.get("qa_playlists") or []), set(src.get("no_qa") or {})
    single = set(src.get("qa_videos") or {}) | {k for k, v in qa_sections().items() if v is not None}
    return {v["id"] for v in (vids if vids is not None else videos())
            if (qa & set(v.get("playlists") or []) or v["id"] in single) and v["id"] not in no}


def duplicates() -> dict:
    return read_json(DUPLICATES) if DUPLICATES.exists() else {}


def stage(video_id: str, dups: dict | None = None) -> str:
    """Pipeline stage derived from which files exist (no stored status)."""
    if has_questions(video_id):
        return "done"
    if video_id in (duplicates() if dups is None else dups):
        return "duplicate"
    if (JOBS / f"{video_id}.md").exists():
        return "prepared"
    if (TRANSCRIPTS / f"{video_id}.json").exists():
        return "transcribed"
    return "pending"


def mmss(seconds: float) -> str:
    s = int(seconds)
    h, rem = divmod(s, 3600)
    m, s = divmod(rem, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m:02d}:{s:02d}"
