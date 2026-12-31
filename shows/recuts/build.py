#!/usr/bin/env python3
"""Fan edits of anime as an addon for Stremio and AIOStreams, as plain files in dist/.

Yu Yu Hakusho Pace, Unpad Undead Unluck and Fist of the North Star Recut are a series each. The first two
are the projects' own files on Google Drive and Pixeldrain, with the titles and chapters of their
sheets; the third is a torrent. Runs daily (.github/workflows/publish.yml), so replaced files show up
on their own.

When anything it needs cannot be read it fails, and the site keeps what was last published.

Usage:  python3 -I build.py
"""
import csv
import datetime
import hashlib
import html
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor

ROOT = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(ROOT, "dist")
SITE = "https://ang3lo-azevedo.github.io/anime-edits-addon"
ART = "https://images.metahub.space"
POSTERS = "https://raw.githubusercontent.com/ang3lo-azevedo/AIOStreams-config/main/anime-edits/posters"

YUYU, YUYU_ID = "yuyuhakushopace", "tt0185133"
YUYU_SHEET, YUYU_DRIVE, YUYU_LIST = "11m6y0ykpXkUkm4uqsGKKsxlafZnB1fcOfascTybTH7w", "1nRh0A5bNjicSUS7PDKbKwnR7E8axFdpX", "Ldcn42AG"
# Arc, its tab in the sheet
YUYU_ARCS = [("Spirit Detective", "1951259184"), ("Dark Tournament", "1549279597"), ("Chapter Black", "398535422"), ("Three Kings", "1886435435")]
# Its OVAs, with the sheet's advice on when to watch them, and the anime episode to take the picture from
YUYU_OVAS = [
    ("Two Shots", "1297568782", "Watch it during Dark Tournament 05: pause at 23:35, watch this, then go on.", 38),
    ("The Gang at Peace", "452059703", "Watch it after Three Kings 09.", 110),
    ("All or Nothing", "1707264921", "Watch it after Three Kings 09. Optional, as the edit follows the manga here.", 112),
]

UNLUCK, UNLUCK_ID = "unpadunluck", "tt21927720"
UNLUCK_SHEET, UNLUCK_DRIVE = "1NvgtkGzIkz4qdAvWDgk8V8yZYGs4savoX2RFn9HrUk4", "1HzciQdU4Ng_t92LEdf_j-09Hd5xCewn-"
UNLUCK_PIXELDRAIN = {"Sub": "TAJ13dR4", "Dub": "Sn19KkeP"}

FIST, FIST_ID, FIST_TORRENT = "fistrecut", "tt0091211", 1594484
# The anime's parts: the first episode of each
FIST_PARTS = [1, 23, 58, 83]


def get(url):
    for attempt in range(3):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=30) as r:
                return r.read()
        except OSError:
            if attempt == 2:
                raise
            time.sleep(2 * (attempt + 1))


def drive(folder, pool):
    """[(id, name)] of the videos in the folder and the ones inside it"""
    page = get(f"https://drive.google.com/embeddedfolderview?id={folder}#list").decode()
    rows = [(i, html.unescape(name).strip(), "/folders/" in link) for i, link, name in re.findall(r'id="entry-([^"]+)".*?<a href="([^"]+)".*?flip-entry-title">([^<]+)', page, re.S)]
    inside = pool.map(lambda r: drive(r[0], pool), [r for r in rows if r[2] and "Comparison" not in r[1]])
    return [(i, n) for i, n, is_dir in rows if not is_dir and n.endswith((".mkv", ".mp4"))] + [f for files in list(inside) for f in files]


def drive_url(file, name=""):
    """Google ignores the name; it is there for players that only see the address."""
    return f"https://drive.usercontent.google.com/download?id={file}&export=download&confirm=t" + (f"&name={urllib.parse.quote(name)}" if name else "")


def size_of(file):
    """Bytes; None when it cannot be told now (Google limits busy files for a while); 0 when its owner does not allow downloads."""
    try:
        req = urllib.request.Request(drive_url(file), headers={"User-Agent": "Mozilla/5.0", "Range": "bytes=0-0"})
        with urllib.request.urlopen(req, timeout=20) as r:
            found = re.search(r"/(\d+)$", r.headers.get("Content-Range") or "")
            return int(found[1]) if found else 0 if b"given you permission" in r.read(200000) else None
    except OSError:
        return None


def write(path, content):
    file = os.path.join(OUT, path)
    os.makedirs(os.path.dirname(file), exist_ok=True)
    with open(file, "wb") as f:
        f.write(content if isinstance(content, bytes) else json.dumps(content, ensure_ascii=False, separators=(",", ":")).encode())


def published(meta):
    """How many episodes the site has now."""
    try:
        with urllib.request.urlopen(f"{SITE}/meta/series/{meta}.json", timeout=30) as r:
            return len(json.loads(r.read())["meta"]["videos"])
    except urllib.error.HTTPError as e:
        if e.code != 404:
            raise
        return 0


def piece(url, start, length):
    """Some bytes of a file, and its whole size. Google gives small pieces of busy files too."""
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0", "Range": f"bytes={start}-{start + length - 1}"})
    with urllib.request.urlopen(req, timeout=20) as r:
        if r.status != 206:
            raise OSError("no partial content")
        return r.read(length), int(r.headers["Content-Range"].rsplit("/", 1)[1])


def measure(url, again=True):
    """[seconds, width, height, video codec, bits, audio codec, channels], from the file's header only"""
    try:
        # The second time with more, as fonts can come before what is needed
        head, size = piece(url, 0, 1 << (20 if again else 23))
        parts = [(0, head)]
        if head[4:8] == b"ftyp":
            at = 0
            while at < size:
                box = head[at:at + 16] if at + 16 <= len(head) else piece(url, at, 16)[0]
                length = int.from_bytes(box[:4]) if box[:4] != b"\0\0\0\1" else int.from_bytes(box[8:16])
                if box[4:8] == b"moov":
                    if at + length > len(head):
                        parts.append((at, piece(url, at, length)[0]))
                    break
                at += length or size
        elif not again:
            # Some files have a part of the header at their end
            end = max(size - (4 << 20), len(head))
            parts.append((end, piece(url, end, 4 << 20)[0]))
        with tempfile.NamedTemporaryFile() as f:
            for at, data in parts:
                f.seek(at)
                f.write(data)
            f.truncate(size)
            f.flush()
            out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration:stream=codec_type,codec_name,width,height,pix_fmt,channels", "-of", "json", f.name], capture_output=True, stdin=subprocess.DEVNULL, timeout=30).stdout
        found = json.loads(out)
        video = next(s for s in found["streams"] if s.get("codec_type") == "video")
        audio = [s for s in found["streams"] if s.get("codec_type") == "audio"]
        best = max(audio, key=lambda s: s.get("channels", 0))
        return [round(float(found["format"]["duration"])), video["width"], video["height"], video["codec_name"], 10 if "10" in video.get("pix_fmt", "") else 8, best["codec_name"], best["channels"]]
    except (OSError, ValueError, KeyError, StopIteration, subprocess.SubprocessError):
        if again:
            time.sleep(3)
            return measure(url, False)
        return None


def measure_all(files):
    """{"where/name": [bytes, *measure()]} for [(where, name, bytes, url)]; only new or changed files are read."""
    with open(os.path.join(ROOT, "media.json"), "rb") as f:
        media = json.load(f)
    try:
        with urllib.request.urlopen(f"{SITE}/media/recuts.json", timeout=30) as r:
            media.update(json.loads(r.read()))
    except urllib.error.HTTPError as e:
        if e.code != 404:
            raise
    new = [f for f in files if (old := media.get(f"{f[0]}/{f[1]}")) is None or f[2] and old[0] and f[2] != old[0]]
    if new and not shutil.which("ffprobe"):
        print("::warning::ffprobe is not installed, so new files get no details")
        new = []
    with ThreadPoolExecutor(4) as pool:
        for (where, name, size, _), found in zip(new, pool.map(lambda f: measure(f[3]), new)):
            if found:
                media[f"{where}/{name}"] = [size, *found]
            else:
                media.pop(f"{where}/{name}", None)
                print(f"::warning::Could not measure {where}/{name}")
    print(f"{len(new)} new files measured")
    write("media.json", ("{\n" + ",\n".join(f"{json.dumps(k, ensure_ascii=False)}: {json.dumps(v)}" for k, v in sorted(media.items())) + "\n}\n").encode())
    return media


def detailed(stream, found, only_length=False):
    """The stream with its length, resolution and codecs, where AIOStreams looks for them"""
    if not found:
        return stream
    _, seconds, width, height, video, bits, audio, channels = found
    minutes = seconds // 60
    facts = [f"{minutes // 60}h{minutes % 60:02}m{seconds % 60:02}s" if minutes >= 60 else f"{minutes}m{seconds % 60:02}s"]
    hints = {**stream["behaviorHints"], "duration": seconds}
    if not only_length:
        lines = max(height, width * 9 / 16) * 1.03
        codecs = {"h264": "H264", "hevc": "HEVC", "av1": "AV1", "aac": "AAC", "flac": "FLAC", "ac3": "DD", "eac3": "DD+", "opus": "OPUS", "dts": "DTS", "truehd": "TrueHD"}
        hints["folderName"] = " ".join(filter(None, [
            next((f"{p}p" for p in (2160, 1440, 1080, 720, 576, 480, 360) if lines >= p), ""),
            codecs.get(video, ""), "10bit" if bits == 10 else "", codecs.get(audio, ""),
            {2: "2.0", 6: "5.1", 8: "7.1"}.get(channels, ""),
        ]))
        facts.append(hints["folderName"])
    return {**stream, "description": f"{stream['description']}\n{' • '.join(facts)}", "behaviorHints": hints}


def publish(every, prefix, manifest):
    """The catalogs, the pages with their episodes, and the manifest"""
    for series in every:
        meta, videos = series["id"], series["videos"]
        if len({v["id"] for v in videos}) != len(videos):
            raise ValueError(f"two episodes of {series['name']} have the same id")
        before = published(meta)
        if not videos or len(videos) < before - 3:
            raise ValueError(f"only {len(videos)} episodes of {series['name']}, {before} before")
        write(f"catalog/series/{meta}.json", {"metas": [{k: v for k, v in series.items() if k not in ("links", "seasons", "videos")}]})
        write(f"meta/series/{meta}.json", {"meta": series})
    metas = [series["id"] for series in every]
    write("manifest.json", {
        **manifest,
        "logo": every[0]["logo"],
        "types": ["series"],
        "resources": ["catalog", {"name": "meta", "types": ["series"], "idPrefixes": metas}, {"name": "stream", "types": ["series"], "idPrefixes": [prefix]}],
        "idPrefixes": [*metas, prefix],
        "catalogs": [{"type": "series", "id": series["id"], "name": series["name"]} for series in every],
    })


def bdecode(data, i=0):
    """(value, end); dictionaries keep the bytes of their "info" for the hash."""
    c = data[i:i + 1]
    if c == b"i":
        end = data.index(b"e", i)
        return int(data[i + 1:end]), end + 1
    if c in b"ld":
        out, i = [], i + 1
        while data[i:i + 1] != b"e":
            start = i
            value, i = bdecode(data, i)
            out.append((value, data[start:i]))
        if c == b"l":
            return [v for v, _ in out], i + 1
        both = {out[k][0]: out[k + 1] for k in range(0, len(out), 2)}
        return {**{k: v for k, (v, _) in both.items()}, **({"raw": both[b"info"][1]} if b"info" in both else {})}, i + 1
    colon = data.index(b":", i)
    end = colon + 1 + int(data[i:colon])
    return data[colon + 1:end], end


def torrent(data):
    """(info hash, trackers, [(name, bytes)])"""
    t = bdecode(data)[0]
    trackers = [u.decode() for tier in t.get(b"announce-list", [[t[b"announce"]]]) for u in tier]
    return hashlib.sha1(t["raw"]).hexdigest(), trackers, [(f[b"path"][-1].decode(), f[b"length"]) for f in t[b"info"].get(b"files", [{b"path": [t[b"info"][b"name"]], b"length": t[b"info"].get(b"length")}])]


def torrent_stream(found, index, name, speech):
    digest, trackers, parts = found
    file, size = parts[index]
    return {
        "name": name,
        "description": f"{file}\n{speech}\n{size / 1e6:.0f} MB • Torrent",
        "infoHash": digest,
        "fileIdx": index,
        "sources": [f"tracker:{t}" for t in trackers] + [f"dht:{digest}"],
        "behaviorHints": {"bingeGroup": re.sub(r"[^a-z0-9]+", "-", name.lower()), "filename": file, "videoSize": size},
    }


def sheet(key, tab):
    return list(csv.reader(io.StringIO(get(f"https://docs.google.com/spreadsheets/d/{key}/export?format=csv&gid={tab}").decode())))


def show(imdb):
    """{episode, counted from the first season on: its page in Cinemeta}"""
    found = json.loads(get(f"https://v3-cinemeta.strem.io/meta/series/{imdb}.json"))["meta"]["videos"]
    return dict(enumerate(sorted((v for v in found if v["season"] > 0 and v["episode"] > 0), key=lambda v: (v["season"], v["episode"])), 1))


def numbers(text):
    return [n for a, b in re.findall(r"(\d+)(?:\s*-\s*(\d+))?", text) for n in range(int(a), int(b or a) + 1)]


def art(imdb):
    return {"background": f"{ART}/background/medium/{imdb}/img", "logo": f"{ART}/logo/medium/{imdb}/img"}


def picture(anime, n, imdb):
    return (anime.get(n) or {}).get("thumbnail") or f"{ART}/background/medium/{imdb}/img"


def named(file):
    """Unpad Undead Unluck's files do not have its name, which players need to know what they are."""
    return f"[Unpad Undead Unluck] {file}" if file.startswith("S01E") else file


def link_stream(name, group, file, size, facts, where, url):
    return {
        "name": name,
        "description": f"{file}\n{facts}\n" + (f"{size / 1e6:.0f} MB • " if size else "") + where,
        "url": url,
        "behaviorHints": {"notWebReady": True, "bingeGroup": group, "filename": file, **({"videoSize": size} if size else {})},
    }


def yuyu(files, media, anime, tabs):
    """files: [(where, name, bytes, url)]"""
    streams = {}
    for where, name, size, url in files:
        m = re.match(r"\[Yu Yu Hakusho Pace\]\[[^\]]+\] (.+?) V\d+\b(.*)\.mp4$", name)
        if not m:
            print(f"::warning::Not understood: {name}")
            continue
        extended, found = "[Extended]" in m[2], media.get(f"{where}/{name}")
        streams.setdefault(m[1], []).append((extended, where != "Google Drive", detailed(
            link_stream(f"Yu Yu Hakusho Pace\n{'Extended ' if extended else ''}Dub", f"yuyu-{where.split()[-1]}", name, size or found and found[0], "🇬🇧 English dub", where, url), found)))

    seasons, videos = [], []
    for season, (arc, tab) in enumerate(YUYU_ARCS + [("OVAs", None)], 1):
        seasons.append({"season": season, "name": arc, "poster": f"{POSTERS}/seasons/{YUYU}/{re.sub(' ', '_', arc.lower())}.jpg?v=2"})
        rows = [(row, "", 0) for row in tabs[tab]] if tab else [(row, text, near) for _, t, text, near in YUYU_OVAS for row in tabs[t]]
        for row, text, near in rows:
            # "Dark Tournament (V1) 05", "Three Kings 04 (V1) (Extended)"
            label = re.sub(r"\s+", " ", re.sub(r"\([^)]*\)", "", row[1])).strip()
            if len(row) < 9 or not re.fullmatch(r"\d{4}\.\d\d\.\d\d", row[5]) or "(Extended)" in row[1]:
                continue
            if label not in streams:
                raise ValueError(f"no file for {label}")
            vid = "ar_yyh_" + re.sub(r"[^a-z0-9]+", "_", label.lower())
            write(f"stream/series/{vid}.json", {"streams": [s for *_, s in sorted(streams.pop(label), key=lambda s: s[:2])]})
            first = near or numbers(row[4])[0]
            minutes = re.match(r"(\d+):", row[8])
            number = re.search(r"(\d+)$", label)
            filler = "Marked as filler by the project." if "Filler" in row[1] else ""
            videos.append({
                "id": vid,
                "title": f"{label} - {row[2].strip()}" if number else label,
                "season": season,
                "episode": int(number[1]) if number else 1 + sum(v["season"] == season for v in videos),
                "released": f"{row[5].replace('.', '-')}T00:00:00.000Z",
                "overview": "\n".join(filter(None, [f"{row[3]}" + ("" if near else f" • Yu Yu Hakusho {row[4].replace('Ep. ', '')}"), text, filler])),
                "thumbnail": picture(anime, first, YUYU_ID),
                **({"runtime": f"{minutes[1]} min"} if minutes else {}),
            })
    for label in streams:
        print(f"::warning::Not in the sheet: {label}")
    return {
        "id": YUYU,
        "type": "series",
        "name": "Yu Yu Hakusho Pace",
        "genres": ["Animation", "Action", "Fantasy"],
        "poster": f"{POSTERS}/{YUYU}.jpg?v=2",
        **art(YUYU_ID),
        "description": "All of Yu Yu Hakusho without filler and padding, closer to the manga, with the three OVAs. In English, by Hydrus. A fan edit.",
        "releaseInfo": "2024-2025",
        "links": [{"name": "Yu Yu Hakusho Pace's sheet", "category": "Links", "url": f"https://docs.google.com/spreadsheets/d/{YUYU_SHEET}"}],
        "seasons": seasons,
        "videos": videos,
    }


def unluck(files, media, anime, rows):
    streams = {}
    for where, name, size, url in files:
        m = re.match(r"S01E(\d+) - .*?(?:\((Sub|Dub)\))?(?: *\[[^\]]*\])*\.(?:mp4|mkv)$", name)
        if not m:
            print(f"::warning::Not understood: {name}")
            continue
        found = media.get(f"{where}/{name}")
        speech = {"Sub": "🇯🇵 Japanese, English subtitles in the picture", "Dub": "🇬🇧 English dub", None: "🇯🇵 Japanese + 🇬🇧 English, English subtitles"}[m[2]]
        shown = named(name)
        streams.setdefault(int(m[1]), []).append((["Sub", None, "Dub"].index(m[2]), detailed(
            link_stream(f"Unpad Undead Unluck\n{m[2] or 'Dual audio'}", f"unluck-{m[2] or 'Dual'}", shown, size or found and found[0], speech, where, url), found)))
    videos = []
    for row in rows:
        m = re.fullmatch(r"S01E(\d+)", row[0].strip()) if len(row) > 6 else None
        # The sheet also lists the episodes to come
        if not m or int(m[1]) not in streams:
            continue
        n = int(m[1])
        month, day, year = re.fullmatch(r"(\d\d)/(\d\d)/(\d\d)", row[6].strip()).groups()
        write(f"stream/series/ar_uu_{n:02}.json", {"streams": [s for _, s in sorted(streams.pop(n), key=lambda s: s[0])]})
        videos.append({
            "id": f"ar_uu_{n:02}",
            "title": f"{n:02} - {row[1].strip()}",
            "season": 1,
            "episode": n,
            "released": f"20{year}-{month}-{day}T00:00:00.000Z",
            "overview": f"Ch. {re.sub(r'\b0+', '', row[2]).strip()} • Undead Unluck {row[3].strip().replace('S01E', '')}",
            "thumbnail": picture(anime, n, UNLUCK_ID),
            "runtime": f"{int(row[4].split(':')[0])} min",
        })
    if streams:
        raise ValueError(f"not in Unpad Undead Unluck's sheet: {sorted(streams)}")
    return {
        "id": UNLUCK,
        "type": "series",
        "name": "Unpad Undead Unluck",
        "genres": ["Animation", "Action", "Comedy", "Fantasy"],
        "poster": f"{POSTERS}/{UNLUCK}.jpg?v=2",
        **art(UNLUCK_ID),
        "description": "Undead Unluck without the recaps, repeated scenes and padding, in 24 episodes. Subbed or dubbed, by gabby5202, who is now making a second version of it. A fan edit.",
        "releaseInfo": "2024-",
        "links": [{"name": "Unpad Undead Unluck's sheet", "category": "Links", "url": f"https://docs.google.com/spreadsheets/d/{UNLUCK_SHEET}"}],
        "videos": videos,
    }


def fist(found, media, anime):
    videos = []
    for index, (file, _) in enumerate(found[2]):
        m = re.match(r"Fist of the North Star Recut (\d+)(?: END)? \([^)]*\) \[([\d,-]+)\]", file)
        if not m:
            continue
        n, original = int(m[1]), numbers(m[2])
        season = sum(original[0] >= first for first in FIST_PARTS)
        write(f"stream/series/ar_fist_{n:03}.json", {"streams": [detailed(torrent_stream(found, index, "Fist of the North Star Recut\nSub", "🇯🇵 Japanese, English subtitles"), media.get(f"Torrent/{file}"))]})
        videos.append({
            "id": f"ar_fist_{n:03}",
            "title": f"{n:02} - {anime[original[0]]['name']}",
            "season": season,
            "episode": n,
            "released": anime[original[0]]["released"],
            "overview": f"Fist of the North Star {m[2].replace(',', ', ')}\n{anime[original[0]].get('overview') or ''}".strip(),
            "thumbnail": picture(anime, original[0], FIST_ID),
        })
    videos.sort(key=lambda v: v["episode"])
    for season in range(1, len(FIST_PARTS) + 1):
        for n, video in enumerate([v for v in videos if v["season"] == season], 1):
            video["episode"] = n
    if len(videos) != 76:
        raise ValueError(f"{len(videos)} episodes of Fist of the North Star Recut in the torrent")
    return {
        "id": FIST,
        "type": "series",
        "name": "Fist of the North Star Recut",
        "genres": ["Animation", "Action", "Drama"],
        "poster": f"{POSTERS}/{FIST}.jpg?v=2",
        **art(FIST_ID),
        "description": "The first series, 109 episodes, in 76: without what was not in the manga. In Japanese, with English subtitles. A fan edit, as a torrent.",
        "releaseInfo": "1984-1987",
        "links": [{"name": "Fist of the North Star Recut on Nyaa", "category": "Links", "url": f"https://nyaa.si/view/{FIST_TORRENT}"}],
        "seasons": [{"season": n, "name": f"Part {n}", "poster": f"{POSTERS}/seasons/{FIST}/part_{n}.jpg?v=2"} for n in range(1, len(FIST_PARTS) + 1)],
        "videos": videos,
    }


def main():
    with ThreadPoolExecutor(8) as pool:
        tabs = {tab: pool.submit(sheet, YUYU_SHEET, tab) for tab in [t for _, t in YUYU_ARCS] + [o[1] for o in YUYU_OVAS]}
        rows = pool.submit(sheet, UNLUCK_SHEET, 0)
        shows = {i: pool.submit(show, i) for i in (YUYU_ID, UNLUCK_ID, FIST_ID)}
        fist_torrent = pool.submit(lambda: torrent(get(f"https://nyaa.si/download/{FIST_TORRENT}.torrent")))
        yuyu_list = pool.submit(lambda: json.loads(get(f"https://pixeldrain.com/api/list/{YUYU_LIST}"))["files"])
        unluck_lists = [pool.submit(lambda k: json.loads(get(f"https://pixeldrain.net/api/filesystem/{k}?stat"))["children"], k) for k in UNLUCK_PIXELDRAIN.values()]
        drives = [drive(folder, pool) for folder in (YUYU_DRIVE, UNLUCK_DRIVE)]
        # Without the first one's comparisons and extras
        drives = [[f for f in files if re.match(r"\[Yu Yu Hakusho Pace\]\[|S01E", f[1])] for files in drives]
        sizes = [list(pool.map(lambda f: size_of(f[0]), files)) for files in drives]
        yuyu_files, unluck_files = ([("Google Drive", name, size, drive_url(i, named(name))) for (i, name), size in zip(files, known) if size != 0] for files, known in zip(drives, sizes))
        yuyu_files += [("Pixeldrain", f["name"], f["size"], f"https://pixeldrain.com/api/file/{f['id']}?name={urllib.parse.quote(f['name'])}") for f in yuyu_list.result() if f["name"].endswith(".mp4")]
        unluck_files += [("Pixeldrain", c["name"], c["file_size"], "https://pixeldrain.net/api/filesystem" + urllib.parse.quote(c["path"]) + f"?name={urllib.parse.quote(named(c['name']))}") for found in unluck_lists for c in found.result() if c["name"].endswith(".mp4")]
        tabs = {tab: f.result() for tab, f in tabs.items()}
        shows = {i: f.result() for i, f in shows.items()}
        rows, fist_torrent = rows.result(), fist_torrent.result()

    media = measure_all(yuyu_files + unluck_files)
    every = [yuyu(yuyu_files, media, shows[YUYU_ID], tabs), unluck(unluck_files, media, shows[UNLUCK_ID], rows), fist(fist_torrent, media, shows[FIST_ID])]
    base = {"id": "io.github.ang3lo-azevedo.anime-recuts", "version": "1.0.0", "name": "Anime Recuts"}
    publish(every, "ar_", {**base, "description": "Yu Yu Hakusho Pace, Unpad Undead Unluck and Fist of the North Star Recut, from the projects' own files. Unofficial."})
    # Only the torrents, for addons that send them through a debrid service (StremThru Wrap)
    streams = {"name": "stream", "types": ["series"], "idPrefixes": ["ar_fist_"]}
    write("torrents/manifest.json", {**base, "id": f"{base['id']}.torrents", "name": "Anime Recuts torrents", "description": "Only the torrents of the Anime Recuts addon.", "types": ["series"], "resources": [streams], "idPrefixes": ["ar_fist_"], "catalogs": []})
    folder = os.path.join(OUT, "stream/series")
    for file in os.listdir(folder):
        if file.startswith("ar_fist_"):
            with open(os.path.join(folder, file), "rb") as f:
                write(f"torrents/stream/series/{file}", f.read())
    print(f"{', '.join(str(len(s['videos'])) for s in every)} episodes, {len(yuyu_files) + len(unluck_files)} files, {sum(k.count(None) for k in sizes)} limited by Google now, {sum(k.count(0) for k in sizes)} not downloadable ({datetime.date.today()})")


if __name__ == "__main__":
    try:
        shutil.rmtree(OUT, ignore_errors=True)
        main()
    except (OSError, ValueError, KeyError, IndexError, StopIteration, AttributeError) as exc:
        sys.exit(f"::error::Anime Recuts addon: {type(exc).__name__}: {exc}")
