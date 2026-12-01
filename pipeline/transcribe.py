"""Download audio and transcribe with mlx-whisper.

  transcribe.py ID [ID..]  # these videos (run.py does the whole channel)

Writes work/transcripts/<id>.json: {"model", "segments": [{start, end, text}]},
and fills the video's upload date and chapters from the download.
"""
import sys
import time

import mlx.core as mx
import mlx_whisper
import yt_dlp

from common import AUDIO, TRANSCRIPTS, VIDEOS, read_json, write_json

MODEL = "mlx-community/whisper-large-v3-turbo"
# MLX keeps freed GPU buffers cached, by default up to most of the machine's RAM
# (~26 GB per process seen). Cap the cache and empty it after each video; the model
# itself needs only ~2–4 GB while transcribing.
mx.set_cache_limit(1 << 30)
# Biases spelling of recurring names and terms.
# (export.py drops segments that only echo a prompt; add a new prompt there too.)
PROMPT = (
    "Shaykh Yasir Qadhi teaches about Islam: the Qur'an, tafsir, hadith, the Sunnah, "
    "the seerah of the Prophet ﷺ, the Sahabah, fiqh, aqeedah, salah, Ramadan, zakat, Hajj, "
    "the Hanafi, Maliki, Shafi'i and Hanbali madhhabs, Sahih al-Bukhari, Ibn Taymiyyah, "
    "sallallahu alayhi wa sallam."
)


def audio_files(video_id: str):
    # Ignore yt-dlp's partial downloads (.part / .ytdl). They are not usable audio.
    return [p for p in AUDIO.glob(f"{video_id}.*") if p.suffix not in (".part", ".ytdl")]


def download(video_id: str):
    """-> (audio path, yt-dlp info or None if the audio was already there)."""
    AUDIO.mkdir(parents=True, exist_ok=True)
    if existing := audio_files(video_id):
        return existing[0], None
    opts = {
        "quiet": True,
        "no_warnings": True,
        "noprogress": True,
        # YouTube read timeouts happen. Retry and resume the .part file.
        "retries": 10,
        "fragment_retries": 10,
        "socket_timeout": 30,
        # Pace big batches politely. YouTube asked for a bot check after ~90 quick downloads.
        "sleep_interval": 3,
        "max_sleep_interval": 8,
        "format": "bestaudio[ext=m4a]/bestaudio",
        "outtmpl": str(AUDIO / "%(id)s.%(ext)s"),
    }
    with yt_dlp.YoutubeDL(opts) as ydl:
        info = ydl.extract_info(f"https://www.youtube.com/watch?v={video_id}", download=True)
    done = audio_files(video_id)
    if not done:
        raise yt_dlp.utils.DownloadError(f"{video_id}: no complete audio file after download")
    return done[0], info


def update_meta(video_id: str, info: dict) -> None:
    """Fill what the channel listing lacks (upload date, chapters) from the download's info."""
    path = VIDEOS / f"{video_id}.json"
    v = read_json(path) if path.exists() else {"id": video_id, "playlists": []}
    d = info.get("upload_date") or ""
    v["title"] = v.get("title") or (info.get("title") or "").strip()
    v["uploadDate"] = f"{d[:4]}-{d[4:6]}-{d[6:]}" if d else v.get("uploadDate")
    v["duration"] = info.get("duration") or v.get("duration")
    v["chapters"] = [{"start": c["start_time"], "end": c["end_time"], "title": c["title"].strip()}
                     for c in info.get("chapters") or []] or v.get("chapters") or []
    write_json(path, v)


def whisper(video_id: str, audio) -> int:
    """Transcribe an audio file to work/transcripts/<id>.json. -> number of segments."""
    t0 = time.time()
    result = mlx_whisper.transcribe(
        str(audio),
        path_or_hf_repo=MODEL,
        language="en",
        initial_prompt=PROMPT,
        condition_on_previous_text=False,  # avoids runaway repetition loops
    )
    segments = [
        {"start": round(s["start"], 2), "end": round(s["end"], 2), "text": s["text"].strip()}
        for s in result["segments"]
        if s["text"].strip()
    ]
    mx.clear_cache()
    write_json(TRANSCRIPTS / f"{video_id}.json", {"model": MODEL, "segments": segments})
    print(f"{video_id}: {len(segments)} segments in {time.time() - t0:.0f}s", flush=True)
    return len(segments)


def transcribe(video_id: str) -> None:
    if (TRANSCRIPTS / f"{video_id}.json").exists():
        return
    audio, info = download(video_id)
    if info:
        update_meta(video_id, info)
    whisper(video_id, audio)


def main() -> None:
    ids = sys.argv[1:]
    if not ids:
        sys.exit("usage: transcribe.py ID [ID..]   (run.py transcribes the whole channel)")
    failed = []
    for vid in ids:
        try:
            transcribe(vid)
        except yt_dlp.utils.DownloadError as e:
            print(f"{vid}: download failed ({e})", file=sys.stderr)
            failed.append(vid)
    if failed:
        print(f"FAILED: {' '.join(failed)}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
