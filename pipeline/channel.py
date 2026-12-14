"""Mirror the channel's playlists into data/channel.json and stub data/videos files.

  channel.py            # refresh from YouTube (flat listings: ~55 requests)

The site shows the channel's playlists in the channel's own order. Playlists that
match `exclude_playlists` in sources.yaml (translations, recitations, #Shorts) and
every Short are left out. Uploads in no playlist go under "other". Extra Q&A
playlists from other channels (sources.yaml `playlists`, ingested by ingest.py)
are listed under "extra", and so are the `feeds`: his talks on other channels
(EPIC Masjid, Lighthouse DFW) uploaded since the feed's `since` date.

A new video gets a stub with what the listing gives (title, duration, channel).
run.py fills in the upload date and chapters when it downloads the audio. Until then,
and for videos it can't download (age-restricted), the date comes from the public
watch page (fill_dates).
"""
import datetime
import re
import sys
import urllib.request

import yt_dlp

from common import CHANNEL, ROOT, VIDEOS, load_yaml, read_json, videos, write_json

FLAT = {"quiet": True, "no_warnings": True, "skip_download": True,
        "extract_flat": "in_playlist", "ignoreerrors": True,
        # "3 years ago" -> an approximate timestamp on channel-tab entries (sorting only).
        "extractor_args": {"youtubetab": {"approximate_date": [""]}}}


def flat(url: str) -> list[dict]:
    with yt_dlp.YoutubeDL(FLAT) as ydl:
        info = ydl.extract_info(url, download=False) or {}
    # Private and deleted entries come back without a duration.
    return [e for e in info.get("entries") or [] if e and e.get("id") and e.get("duration")]


def feeds(src: dict, names: dict) -> int:
    """Stub new uploads naming him on other channels (sources.yaml `feeds`).

    A feed takes uploads from its channel's tabs dated on or after `since` (YouTube's
    approximate "2 days ago" dates). `match: title` keeps titles matching `speaker_match`;
    `match: description` also reads the description of the others (one request each;
    rejected ids are cached in work/feed_rejected.json)."""
    speaker = re.compile(src["speaker_match"])
    cache = ROOT / "work" / "feed_rejected.json"
    rejected = set(read_json(cache)) if cache.exists() else set()
    added = 0
    for f in src.get("feeds") or []:
        since = datetime.date.fromisoformat(str(f["since"]))
        es = []
        for tab in f.get("tabs") or ["videos"]:
            es += flat(f"https://www.youtube.com/@{f['channel']}/{tab}")
        n = 0
        for e in es:
            vid = e["id"]
            ts = e.get("timestamp")
            if (VIDEOS / f"{vid}.json").exists() or vid in rejected:
                continue
            if ts and datetime.date.fromtimestamp(ts) < since - datetime.timedelta(days=1):
                continue
            title = (e.get("title") or "").strip()
            ok = bool(speaker.search(title))
            if not ok and f.get("match") == "description":
                with yt_dlp.YoutubeDL({"quiet": True, "no_warnings": True, "skip_download": True}) as ydl:
                    try:
                        info = ydl.extract_info(f"https://www.youtube.com/watch?v={vid}", download=False) or {}
                    except yt_dlp.utils.DownloadError:
                        continue  # not out yet (premiere) or gone: try again tomorrow
                ok = bool(speaker.search(info.get("description") or ""))
            if not ok:
                rejected.add(vid)
                continue
            write_json(VIDEOS / f"{vid}.json", {
                "id": vid, "title": title, "channel": names.get(f["channel"], f["channel"]),
                "channelHandle": f["channel"], "playlists": [f["id"]], "uploadDate": None,
                "duration": e.get("duration"), "chapters": []})
            n += 1
        print(f"  feed {f['title']}: {len(es)} listed, {n} new", file=sys.stderr)
        added += n
    cache.parent.mkdir(exist_ok=True)
    write_json(cache, sorted(rejected))
    return added


def fill_dates(limit: int = 100) -> int:
    """Give undated videos the publish date from their public watch page (no sign-in).
    A page without one (bot check, removed video) is skipped until the next run."""
    n = 0
    for v in [v for v in videos() if not v.get("uploadDate")][:limit]:
        req = urllib.request.Request(f"https://www.youtube.com/watch?v={v['id']}",
                                     headers={"User-Agent": "Mozilla/5.0", "Accept-Language": "en"})
        try:
            html = urllib.request.urlopen(req, timeout=20).read().decode("utf-8", "replace")
        except OSError:
            continue
        m = re.search(r'"publishDate":"(\d{4}-\d{2}-\d{2})', html)
        if m:
            v["uploadDate"] = m.group(1)
            write_json(VIDEOS / f"{v['id']}.json", v)
            n += 1
    return n


def main() -> int:
    src = load_yaml("sources.yaml")
    handle = src["channel"]
    names = src["channels"]
    exclude = re.compile(src["exclude_playlists"])
    base = f"https://www.youtube.com/@{handle}"

    with yt_dlp.YoutubeDL(FLAT) as ydl:
        tab = ydl.extract_info(f"{base}/playlists", download=False)
    listed = tab["entries"]
    # The channel picture, shown on the home page (hotlinked; "=s160" sizes it).
    avatar = next((t["url"].split("=")[0] + "=s160" for t in tab.get("thumbnails") or []
                   if t.get("id") == "avatar_uncropped"), None)
    shorts = {e["id"] for e in flat(f"{base}/shorts")}
    uploads = flat(f"{base}/videos")
    print(f"{len(listed)} playlists, {len(uploads)} uploads, {len(shorts)} shorts", file=sys.stderr)

    entries: dict[str, dict] = {e["id"]: e for e in uploads}
    playlists, in_any = [], set()
    for p in listed:
        es = flat(f"https://www.youtube.com/playlist?list={p['id']}")
        in_any |= {e["id"] for e in es}
        if exclude.search(p["title"]):
            print(f"  excluded: {p['title']}", file=sys.stderr)
            continue
        ids = list(dict.fromkeys(e["id"] for e in es if e["id"] not in shorts))
        for e in es:
            entries.setdefault(e["id"], e)
        if ids:
            playlists.append({"id": p["id"], "title": p["title"].strip(), "videos": ids})
            print(f"  {len(ids):4d}  {p['title']}", file=sys.stderr)
    other = [e["id"] for e in uploads if e["id"] not in in_any and e["id"] not in shorts]

    # Video stubs: channel playlists replace what a video had from the channel,
    # extra (non-channel) playlist ids are kept.
    channel_ids = {p["id"] for p in playlists}
    member: dict[str, list[str]] = {}
    for p in playlists:
        for vid in p["videos"]:
            member.setdefault(vid, []).append(p["id"])
    added = 0
    for vid in list(member) + other:
        path = VIDEOS / f"{vid}.json"
        if path.exists():
            v = read_json(path)
            old = v.pop("playlist", None)  # pre-index files had a single playlist object
            kept = [x for x in (v.get("playlists") or ([old["id"]] if old else [])) if x not in channel_ids]
            v["playlists"] = member.get(vid, []) + kept
        else:
            e = entries[vid]
            h = (e.get("uploader_id") or "").lstrip("@") or handle
            v = {"id": vid, "title": (e.get("title") or "").strip(),
                 "channel": names.get(h, e.get("channel") or names[handle]), "channelHandle": h,
                 "playlists": member.get(vid, []), "uploadDate": None,
                 "duration": e.get("duration"), "chapters": []}
            added += 1
        write_json(path, v)

    added += feeds(src, names)
    print(f"  dated {fill_dates()} undated videos from their watch pages", file=sys.stderr)

    # Older files (EPIC Q&A Night etc.) move from `playlist` to `playlists` too.
    for v in videos():
        if "playlist" in v:
            old = v.pop("playlist")
            v["playlists"] = [old["id"]] if old else []
            write_json(VIDEOS / f"{v['id']}.json", v)

    extra = []
    for f in src.get("feeds") or []:
        vs = sorted((v for v in videos() if f["id"] in v.get("playlists", [])),
                    key=lambda v: v.get("uploadDate") or "", reverse=True)
        if vs:
            extra.append({"id": f["id"], "title": f["title"], "channel": names.get(f["channel"], f["channel"]),
                          "url": f"https://www.youtube.com/@{f['channel']}/videos", "videos": [v["id"] for v in vs]})
    for p in src.get("playlists") or []:
        if p["id"] in channel_ids:
            continue
        vs = sorted((v for v in videos() if p["id"] in v.get("playlists", [])),
                    key=lambda v: v.get("uploadDate") or "")
        if vs:
            extra.append({"id": p["id"], "title": p["title"], "channel": names.get(p["channel"], p["channel"]),
                          "videos": [v["id"] for v in vs]})

    write_json(CHANNEL, {
        "channel": handle,
        "avatar": avatar,
        "updated": datetime.date.today().isoformat(),
        "playlists": playlists,
        "other": other,
        "extra": extra,
        # Every upload, newest first, with its approximate date ("3 years ago" resolved).
        # Exact dates come with the download; this orders playlists by their newest video.
        "uploads": [[e["id"], datetime.date.fromtimestamp(e["timestamp"]).isoformat() if e.get("timestamp") else None]
                    for e in uploads if e["id"] not in shorts],
    })
    n = len(set(member) | set(other))
    print(f"wrote {CHANNEL.name}: {len(playlists)} playlists, {n} videos ({added} new stubs), "
          f"{len(other)} in no playlist, {len(extra)} extra playlists")
    return 0


if __name__ == "__main__":
    sys.exit(main())
