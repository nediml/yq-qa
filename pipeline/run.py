"""Transcribe the whole channel index, resumably, and publish as it goes.

  caffeinate -is python -u run.py          # run in a Terminal tab; Ctrl-C to stop
  python run.py --status                    # progress so far

Works through data/channel.json in the channel's order (then "other uploads",
then extra playlists), skipping anything already transcribed. While one video is
being transcribed the next one downloads. After each video: metadata from the
download, compact transcript in data/transcripts, audio deleted.

Every BATCH videos: dedupe new Q&A-playlist videos, validate, commit data/ and
push, so the site fills in as the run goes. Restart any time; it resumes.

YouTube's bot check ("Sign in to confirm you're not a bot") is waited out with
growing pauses. It is never bypassed (no cookies).
"""
import argparse
import json
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime

import yt_dlp

from common import AUDIO, CHANNEL, ROOT, TRANSCRIPTS, WORK, read_json, write_json
from export import export, glossary
from transcribe import audio_files, download, update_meta, whisper

BATCH = 25
LOG = WORK / "run.log"
STATUS = WORK / "run-status.json"
UNAVAILABLE = WORK / "unavailable.json"   # private / removed: skipped from then on
BOT_WAITS = [30 * 60, 60 * 60, 2 * 3600, 4 * 3600]
DATA_PATHS = ["data/transcripts", "data/videos", "data/duplicates.json"]

GONE = ("confirm your age", "private video", "video unavailable", "has been removed", "members-only", "join this channel",
        "account associated with this video has been terminated", "this live event", "premieres in")
NETWORK = ("failed to resolve", "timed out", "connection reset", "temporary failure", "network is unreachable",
           "unable to download api page", "http error 5", "remote end closed", "http error 403")


def log(msg: str) -> None:
    line = f"{datetime.now():%Y-%m-%d %H:%M:%S}  {msg}"
    print(line, flush=True)
    with LOG.open("a") as f:
        f.write(line + "\n")


def queue() -> tuple[list[str], dict[str, str]]:
    """Video ids in channel order, and the playlist title each was queued under."""
    ch = read_json(CHANNEL)
    order: dict[str, str] = {}
    for p in ch["playlists"]:
        for v in p["videos"]:
            order.setdefault(v, p["title"])
    for v in ch["other"]:
        order.setdefault(v, "Other uploads")
    for p in ch["extra"]:
        for v in p["videos"]:
            order.setdefault(v, p["title"])
    return list(order), order


def git(*args: str, check: bool = True) -> subprocess.CompletedProcess:
    for attempt in range(5):  # another git process (me, by hand) may hold index.lock
        r = subprocess.run(["git", "-C", str(ROOT), *args], capture_output=True, text=True)
        if r.returncode == 0 or "index.lock" not in r.stderr:
            break
        time.sleep(3)
    if check and r.returncode:
        raise RuntimeError(f"git {' '.join(args)}: {r.stderr.strip()}")
    return r


def publish(done: list[str], where: dict[str, str]) -> None:
    """Dedupe, validate, commit data/ and push."""
    if not done:
        return
    py = sys.executable
    d = subprocess.run([py, "dedupe.py"], cwd=ROOT / "pipeline", capture_output=True, text=True)
    for line in d.stdout.splitlines():
        if "REVIEW" in line or "DUP" in line or "wrote" in line:
            log(f"dedupe: {line}")
    v = subprocess.run([py, "validate.py"], cwd=ROOT / "pipeline", capture_output=True, text=True)
    if v.returncode:
        errs = [l for l in v.stdout.splitlines() if l.startswith("ERROR")]
        log(f"validate FAILED, not committing: {errs[:5]}")
        return
    git("add", "--", *DATA_PATHS)
    if not git("diff", "--cached", "--quiet", "--", *DATA_PATHS, check=False).returncode:
        return
    lists = list(dict.fromkeys(where[i] for i in done))
    msg = (f"Transcribe {len(done)} video{'s' * (len(done) != 1)}: {', '.join(lists[:3])}"
           f"{' and more' if len(lists) > 3 else ''}\n\nCo-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>")
    # `--` with paths commits only data/, whatever else is staged by hand.
    git("commit", "-q", "-m", msg, "--", *DATA_PATHS)
    r = git("push", "-q", check=False)
    if r.returncode:
        log(f"push failed ({r.stderr.strip()[:200]}); will retry with the next batch")
    else:
        log(f"published {len(done)}: {', '.join(lists)}")


def classify(err: Exception) -> str:
    m = str(err).lower()
    if any(g in m for g in GONE):  # first: "confirm your age" is not the bot check
        return "gone"
    if "not a bot" in m:
        return "bot"
    if any(n in m for n in NETWORK):
        return "network"
    return "other"


def status(todo: int, total: int, current: str = "", note: str = "") -> None:
    write_json(STATUS, {"at": datetime.now().isoformat(timespec="seconds"), "remaining": todo,
                        "total": total, "current": current, "note": note})


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--status", action="store_true")
    args = ap.parse_args()

    ids, where = queue()
    gone = set(read_json(UNAVAILABLE)) if UNAVAILABLE.exists() else set()
    todo = [i for i in ids if not (TRANSCRIPTS / f"{i}.json").exists() and i not in gone]
    if args.status:
        print(json.dumps(read_json(STATUS) if STATUS.exists() else {}, indent=2))
        print(f"{len(ids) - len(todo) - len(gone)}/{len(ids)} transcribed, {len(gone)} unavailable, {len(todo)} to go")
        return 0

    log(f"start: {len(todo)} of {len(ids)} videos to transcribe")
    rules = glossary()
    done: list[str] = []
    pool = ThreadPoolExecutor(max_workers=1)
    fails: dict[str, int] = {}
    bot_strikes = 0
    i = 0
    nxt = pool.submit(download, todo[0]) if todo else None
    try:
        while i < len(todo):
            vid = todo[i]
            status(len(todo) - i, len(ids), vid, where[vid])
            try:
                audio, info = nxt.result()
            except yt_dlp.utils.DownloadError as e:
                kind = classify(e)
                fails[vid] = fails.get(vid, 0) + 1
                if kind == "bot":
                    wait = BOT_WAITS[min(bot_strikes, len(BOT_WAITS) - 1)]
                    bot_strikes += 1
                    log(f"bot check on {vid}: publishing, then pausing {wait // 60} min")
                    publish(done, where)
                    done = []
                    status(len(todo) - i, len(ids), vid, f"bot check: paused until {datetime.fromtimestamp(time.time() + wait):%H:%M}")
                    time.sleep(wait)
                elif kind == "gone" or fails[vid] >= 4:
                    log(f"skip {vid} ({kind}): {str(e)[:160]}")
                    gone.add(vid)
                    write_json(UNAVAILABLE, sorted(gone))
                    i += 1
                else:
                    log(f"{kind} error on {vid} (try {fails[vid]}): {str(e)[:160]}; retrying in 60 s")
                    time.sleep(60)
                nxt = pool.submit(download, todo[i]) if i < len(todo) else None
                continue

            bot_strikes = 0
            i += 1
            nxt = pool.submit(download, todo[i]) if i < len(todo) else None  # prefetch while Whisper runs
            if (TRANSCRIPTS / f"{vid}.json").exists():  # transcribed meanwhile by transcribe.py
                for f in audio_files(vid):
                    f.unlink()
                continue
            if info:
                update_meta(vid, info)
            try:
                whisper(vid, audio)
            except Exception as e:  # a bad audio file: drop it, the next run downloads it again
                log(f"whisper failed on {vid}: {e!r}")
                for f in audio_files(vid):
                    f.unlink()
                continue
            export(vid, rules)
            for f in audio_files(vid):
                f.unlink()
            done.append(vid)
            log(f"done {vid} [{where[vid][:40]}] ({len(todo) - i} to go)")
            if len(done) >= BATCH:
                publish(done, where)
                done = []
    except KeyboardInterrupt:
        log("stopped (Ctrl-C)")
    finally:
        pool.shutdown(wait=False, cancel_futures=True)
        publish(done, where)
        status(len(todo) - i, len(ids), "", "stopped" if i < len(todo) else "finished")
        # A half-finished prefetch leaves .part files; download() ignores them next time.
        for p in AUDIO.glob("*.part"):
            p.unlink(missing_ok=True)
    log("finished" if i >= len(todo) else f"stopped with {len(todo) - i} to go")
    return 0


if __name__ == "__main__":
    sys.exit(main())
