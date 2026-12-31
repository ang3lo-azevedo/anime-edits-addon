#!/usr/bin/env python3
"""NaruCannon Recut, Naruto Resealed and BoruCut as an addon for Stremio and AIOStreams, as plain files in dist/.

Each project is a catalog with one series. NaruCannon Recut publishes its episodes on Google Drive
and Pixeldrain, one folder per arc, and gets a season per arc; Naruto Resealed is a torrent, and BoruCut has
its files on Pixeldrain. Another series, the watch guide, has the episodes of all in the order of
https://pastebin.com/Aki5DF13. Runs daily (.github/workflows/publish.yml), so new
episodes and versions show up on their own.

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
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor

ROOT = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(ROOT, "dist")
SITE = "https://ang3lo-azevedo.github.io/anime-edits-addon"
DRIVE = "1hA0D0ujihks_XaWCysJnWC41JdgFC_4s"
PIXELDRAIN = {"Sub": "CEG3sGRE", "Dub": "qqyKh8x5"}
SHEET = "1_oOiH5PpxXkjzI5hr3Y1me1jP8tzgiuenajIH6cjs_E"
ARCS_TAB, EPISODES_TAB = "747545697", "443060305"
# Naruto Resealed's first arc, which the Naruto watch guide prefers to the Recut's.
RESEALED = 1744027
# The Last: Naruto the Movie: the guide's release, then one with more seeders.
THE_LAST, THE_LAST_ID = [1466017, 742643], "tt3717532"
# Compared with Drive on December 30, 2026, for days when Google does not tell the sizes
RECUT_TORRENTS = {"Sub": 2201740, "Dub": 2201741}
META, META_RESEALED, META_GUIDE, META_BORUCUT = "narutorecut", "narutoresealed", "narutoguide", "borucut"
BORUCUT = "https://sites.google.com/view/borucut/borucut"
# Its arcs: first and last episode, manga chapters, and the Boruto episodes they come from, as its sheet says
BORUCUT_ARCS = [
    ("Versus Momoshiki", 1, 5, "1-10", "51-66"),
    ("Mujina Bandits", 6, 7, "11-15", "141-151"),
    ("Ao", 8, 9, "16-23", "178-187"),
    ("Kawaki", 10, 17, "24-55", "188-220"),
    ("Code Assault", 18, 22, "56-67", "287-293"),
]
POSTERS = "https://raw.githubusercontent.com/ang3lo-azevedo/AIOStreams-config/main/anime-edits/posters"
# The covers in the Recut's sheet for its arcs (AIOStreams-config/scripts/edit_posters.py)
ARC_POSTERS = {
    "land_of_waves", "chunin_exams", "search_for_tsunade", "sasuke_retrieval_mission", "kakashi_chronicles", "kazekage_rescue_mission", "tenchi_bridge_mission",
    "akatsuki_suppression_mission", "itachi_pursuit_mission", "pains_assault", "five_kage_summit", "fourth_great_ninja_war", "sarada_uchiha",
}
TVMAZE = {"naruto": 495, "shippuden": 488, "boruto": 23796}
SHOWS = {"naruto": "tt0409591", "shippuden": "tt0988824", "boruto": "tt6342474"}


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


def drive(folder):
    """[(id, name, is a folder)]"""
    page = get(f"https://drive.google.com/embeddedfolderview?id={folder}#list").decode()
    rows = re.findall(r'id="entry-([^"]+)".*?<a href="([^"]+)".*?flip-entry-title">([^<]+)', page, re.S)
    if not rows:
        raise ValueError(f"Drive folder {folder} is empty or cannot be read")
    return [(i, html.unescape(name).strip(), "/folders/" in link) for i, link, name in rows]


def pixeldrain(path):
    return json.loads(get(f"https://pixeldrain.net/api/filesystem{urllib.parse.quote(path)}?stat"))["children"]


def sheet(tab):
    return list(csv.reader(io.StringIO(get(f"https://docs.google.com/spreadsheets/d/{SHEET}/export?format=csv&gid={tab}").decode())))


def download_url(file, name=""):
    """Google ignores the name; it is there for players that only see the address."""
    return f"https://drive.usercontent.google.com/download?id={file}&export=download&confirm=t" + (f"&name={urllib.parse.quote(name)}" if name else "")


def size_of(file):
    """Bytes; None when it cannot be told now (Google limits busy files for a while); 0 when its owner does not allow downloads."""
    try:
        req = urllib.request.Request(download_url(file), headers={"User-Agent": "Mozilla/5.0", "Range": "bytes=0-0"})
        with urllib.request.urlopen(req, timeout=20) as r:
            found = re.search(r"/(\d+)$", r.headers.get("Content-Range") or "")
            return int(found[1]) if found else 0 if b"given you permission" in r.read(200000) else None
    except OSError:
        return None


def known_sizes():
    """{Drive file: bytes} from the last build, as asking for hundreds of files every day can count towards Google's limit"""
    try:
        return json.loads(get(f"{SITE}/drive.json"))
    except urllib.error.HTTPError as e:
        if e.code != 404:
            raise
        return {}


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


def torrent(page):
    """(info hash, trackers, [(name, bytes)])"""
    t = bdecode(get(f"https://nyaa.si/download/{page}.torrent"))[0]
    trackers = [u.decode() for tier in t.get(b"announce-list", [[t[b"announce"]]]) for u in tier]
    return hashlib.sha1(t["raw"]).hexdigest(), trackers, [(f[b"path"][-1].decode(), f[b"length"]) for f in t[b"info"].get(b"files", [{b"path": [t[b"info"][b"name"]], b"length": t[b"info"].get(b"length")}])]


def recut_torrent(language, sizes):
    """The newest torrent of NaruCannon Recut's AV1 files, and [(index in it, name)]. Its uploads are
    anonymous, so they have to match the names and sizes of the project's own files on Drive."""
    page = get("https://nyaa.si/?f=0&c=0_0&q=narucannon+recut").decode()
    found = {int(i) for i, title in re.findall(r'href="/view/(\d+)" title="([^"]+)"', page) if f"AV1, {language}bed" in title}
    for i in sorted(found | {RECUT_TORRENTS[language]}, reverse=True):
        source = torrent(i)
        known = [sizes[name] == size for name, size in source[2] if sizes.get(name)]
        if i == RECUT_TORRENTS[language] or len(known) >= 20 and sum(known) >= 0.9 * len(known):
            return source, [(n, name) for n, (name, size) in enumerate(source[2]) if name in sizes and sizes[name] in (None, size)]


def torrent_stream(found, index, name, speech):
    digest, trackers, parts = found
    file, size = parts[index]
    return {
        "name": name,
        "description": f"{file}\n{speech}\n{size / 1e6:.0f} MB • Torrent",
        "infoHash": digest,
        "fileIdx": index,
        "sources": [f"tracker:{t}" for t in trackers] + [f"dht:{digest}"],
        "behaviorHints": {"bingeGroup": key(name), "filename": file, "videoSize": size},
    }


def numbers(text):
    return [n for a, b in re.findall(r"(\d+)(?:\s*-\s*(\d+))?", text) for n in range(int(a), int(b or a) + 1)]


def spread(episodes, cuts):
    """The arc's anime episodes over its cuts, in order and as evenly as they go."""
    return [episodes[i * len(episodes) // cuts:max((i + 1) * len(episodes) // cuts, i * len(episodes) // cuts + 1)] for i in range(cuts)]


def key(text):
    """"Chūnin Exams" and "Chunin Exams" are the same arc."""
    plain = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().replace("'", "").lower()
    return re.sub(r"[^a-z0-9]+", "_", plain).strip("_")


def details(media, quality, name):
    """What is known of a file. Google often refuses this project's files, so the originals are never
    read: they are the same edit as the smaller copies, with the same length and resolution."""
    copies = [f"Google Drive/{name[:-4]}.mkv", f"Pixeldrain/{name[:-4]}.mp4"]
    if quality == "Pixeldrain":
        return media.get(f"Pixeldrain/{name}")
    found = next((media[c] for c in copies if c in media), None)
    return found and [None, *found[1:4], *(("av1", 10) if quality == "AV1" else ("h264", 8)), *found[6:]]


def understand(name):
    """"[NaruCannon Recut] Land of Waves 01 Extended (Sub).mkv" -> ("land_of_waves", 1, True)"""
    m = re.match(r"\[NaruCannon Recut\] (.+?) (\d+)( Extended)?\b.*\.(?:mkv|mp4)$", name)
    return (key(m[1]), int(m[2]), bool(m[3])) if m else None


def borucut():
    """{episode: (id, title, file name, bytes)}, from the Pixeldrain lists its site links to"""
    lists = dict.fromkeys(re.findall(r"pixeldrain\.com/l/(\w{8})", urllib.parse.unquote(get(BORUCUT).decode())))
    out = {}
    for f in (f for i in lists for f in json.loads(get(f"https://pixeldrain.com/api/list/{i}"))["files"]):
        m = re.match(r"Episode (\d+) - (.+)", f["name"])
        if m:
            kind = {"video/quicktime": "mov", "video/x-m4v": "m4v"}.get(f["mime_type"], "mp4")
            title = re.sub(r"\bMomoshikis\b", "Momoshiki's", m[2]).strip()
            out[int(m[1])] = (f["id"], title, f"[BoruCut] {int(m[1]):02} - {title}.{kind}", f["size"])
    if not out:
        raise ValueError("no BoruCut files")
    return out


def drive_files(pool):
    """[(quality, language, file id, name)]"""
    out, top = [], drive(DRIVE)
    for quality, folder in [("Original", "Original Quality"), ("AV1", "AV1 Encode")]:
        root = next(i for i, name, _ in top if name.startswith(folder))
        for i, name, _ in drive(root):
            language = "Dub" if "Dub" in name else "Sub"
            arcs = [a for a in drive(i) if a[2]]
            for files in pool.map(lambda a: drive(a[0]), arcs):
                out += [(quality, language, f, n) for f, n, is_dir in files if not is_dir]
    return out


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
        head, size = piece(url, 0, 1 << 20)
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


def write_media(media):
    write("media.json", ("{\n" + ",\n".join(f"{json.dumps(k, ensure_ascii=False)}: {json.dumps(v)}" for k, v in sorted(media.items())) + "\n}\n").encode())


def measure_all(files):
    """{"where/name": [bytes, *measure()]} for [(where, name, bytes, url)]; only new or changed files are read."""
    with open(os.path.join(ROOT, "media.json"), "rb") as f:
        media = json.load(f)
    try:
        with urllib.request.urlopen(f"{SITE}/media/naruto.json", timeout=30) as r:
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
    write_media(media)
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


def with_stills(videos, found):
    """The episodes with TVmaze's pictures, as Cinemeta's are often gone"""
    stills = [(e["image"] or {}).get("original") for e in json.loads(get(f"https://api.tvmaze.com/shows/{found}/episodes"))]
    if len(stills) != len(videos):
        print(f"::warning::TVmaze has {len(stills)} episodes of {found}, not {len(videos)}: no pictures from there")
        return videos
    return [{**v, "thumbnail": still or v.get("thumbnail")} for v, still in zip(videos, stills)]


def main():
    with ThreadPoolExecutor(8) as pool:
        arcs, titles = pool.submit(sheet, ARCS_TAB), pool.submit(sheet, EPISODES_TAB)
        shows = {k: pool.submit(lambda i: json.loads(get(f"https://v3-cinemeta.strem.io/meta/series/{i}.json"))["meta"]["videos"], i) for k, i in SHOWS.items()}
        cut = pool.submit(borucut)
        resealed, films = pool.submit(torrent, RESEALED), pool.map(torrent, THE_LAST)
        film = pool.submit(lambda: json.loads(get(f"https://v3-cinemeta.strem.io/meta/movie/{THE_LAST_ID}.json"))["meta"])
        found = []
        for language, root in PIXELDRAIN.items():
            folders = [c["path"] for c in pixeldrain(f"/{root}") if c["type"] == "dir"]
            for files in pool.map(pixeldrain, folders):
                found += [("Pixeldrain", language, "https://pixeldrain.net/api/filesystem" + urllib.parse.quote(c["path"]), c["name"], c["file_size"]) for c in files if c["type"] == "file"]
        on_drive, known = drive_files(pool), known_sizes()
        with ThreadPoolExecutor(24) as many:
            sizes = list(many.map(lambda f: known.get(f[2]) or size_of(f[2]), on_drive))
        found += [(q, lang, download_url(f, n), n, size) for (q, lang, f, n), size in zip(on_drive, sizes) if size != 0]
        blocked = sorted({n for (_, _, _, n), size in zip(on_drive, sizes) if size == 0})
        exact = {n: size for (q, _, _, n), size in zip(on_drive, sizes) if q == "AV1"}
        recut = {language: pool.submit(recut_torrent, language, exact) for language in ("Sub", "Dub")}
        recut = {language: f.result() for language, f in recut.items()}
        arcs, titles, resealed, films, film = arcs.result(), titles.result(), resealed.result(), list(films), film.result()
        anime = {k: sorted((v for v in f.result() if v["season"] > 0), key=lambda v: (v["season"], v["episode"])) for k, f in shows.items()}
        anime = {k: with_stills(v, TVMAZE[k]) for k, v in anime.items()}

    cut = cut.result()
    media = measure_all([("Pixeldrain", name, size, f"https://pixeldrain.com/api/file/{i}") for i, _, name, size in cut.values()] + [("Pixeldrain" if quality == "Pixeldrain" else "Google Drive", name, size, url) for quality, _, url, name, size in found if quality != "Original"])
    # Google does not always tell the sizes: remember them
    for i, (quality, language, url, name, size) in enumerate(found):
        if quality != "Pixeldrain":
            place, facts = f"Google Drive/{name}", details(media, quality, name)
            if size and facts:
                media[place] = [size, *facts[1:]]
            elif not size and place in media:
                found[i] = (quality, language, url, name, media[place][0])
    write_media(media)
    ids = {re.search(r"[?&]id=([^&]+)", url)[1]: size for quality, _, url, _, size in found if quality != "Pixeldrain" and size}
    write("drive.json", json.dumps(ids).encode())

    files = {}
    for quality, language, url, name, size in found:
        what = understand(name)
        # A dual audio file is the same one in the Sub and Dub folders, and in both qualities.
        if what and "(Dual Audio)" in name:
            if any(f[6] == name for f in files.get(what[:2], [])):
                continue
            language = "Dual audio"
        if what:
            files.setdefault(what[:2], []).append((what[2], language == "Dub", ["Original", "AV1", "Pixeldrain"].index(quality), quality, language, url, name, size))
        else:
            print(f"::warning::Not understood: {name}")

    torrents = {}
    for language, (source, same) in recut.items():
        for index, name in same:
            what = understand(name)
            if what:
                torrents.setdefault(what[:2], []).append((what[2], language, source, index))

    # The sheet's own title, episodes and length, where filled in ("TBA" otherwise).
    known, arc = {}, None
    for row in titles:
        if row[0].strip():
            arc = key(row[0])
        if arc and len(row) > 7 and row[1].strip().isdigit():
            known[arc, int(row[1])] = row

    seasons, videos, part = [], [], "naruto"
    for row in arcs:
        if not re.fullmatch(r"\d+(\.5)?", row[0]):
            continue
        name, arc = row[1].strip(), key(row[1])
        part = "boruto" if arc == "sarada_uchiha" else "shippuden" if part == "shippuden" or arc == "kakashi_chronicles" else "naruto"
        cuts = sorted(n for a, n in files if a == arc)
        if not cuts:
            raise ValueError(f"no files for {name}")
        season = len(seasons) + 1
        label = {"naruto": "Naruto", "shippuden": "Naruto Shippuden", "boruto": "Boruto"}[part]
        poster = f"{POSTERS}/seasons/{META}/{arc}.jpg?v=2" if arc in ARC_POSTERS else f"https://images.metahub.space/poster/medium/{SHOWS[part]}/img"
        seasons.append({"season": season, "name": name, "overview": f"{row[2]} • {label} {row[4].replace('Ep. ', '')}", "poster": poster})
        for n, episodes in zip(cuts, spread(numbers(row[4]), len(cuts))):
            info = known.get((arc, n), [""] * 11)
            exact = numbers(info[4]) if "TBA" not in info[4] else []
            title = info[2].strip()
            near = [anime[part][e - 1] for e in exact or episodes if e <= len(anime[part])]
            vid = f"nr_{arc}_{n:02}"
            facts = ([info[3]] if exact and "TBA" not in info[3] else []) + ([f"{label} {info[4].replace('Ep. ', '')}"] if exact else [])
            video = {
                "id": vid,
                "title": f"{name} {n:02}" + (f" - {title}" if title and title != "TBA" else ""),
                "season": season,
                "episode": n,
                "released": near[-1]["released"] if near else "2002-10-03T00:00:00.000Z",
                "overview": " • ".join(facts) or f"{name}, part {n} of {len(cuts)}",
            }
            if near and near[0].get("thumbnail"):
                video["thumbnail"] = near[0]["thumbnail"]
            videos.append(video)
            streams = []
            for extended, _, _, quality, language, url, file, size in sorted(files[arc, n], key=lambda x: x[:3]):
                where = "Pixeldrain" if quality == "Pixeldrain" else "Google Drive"
                kind = {"Original": "Original quality", "AV1": "AV1, smaller", "Pixeldrain": "Smaller"}[quality]
                speech = {"Sub": "🇯🇵 Japanese, English subtitles in the picture", "Dub": "🇬🇧 English dub", "Dual audio": "🇯🇵 Japanese + 🇬🇧 English"}[language]
                streams.append(detailed({
                    "name": f"NaruCannon Recut\n{'Extended ' if extended else ''}{language}",
                    "description": f"{file}\n{speech}\n{kind}" + (f" • {size / 1e6:.0f} MB" if size else "") + f" • {where}",
                    "url": url,
                    "behaviorHints": {"notWebReady": True, "bingeGroup": f"naruto-recut-{quality}-{language}", "filename": file, **({"videoSize": size} if size else {})},
                }, details(media, quality, file)))
            for extended, language, source, index in sorted(torrents.get((arc, n), []), key=lambda t: (t[0], t[1] == "Dub")):
                speech = "🇯🇵 Japanese, English subtitles in the picture" if language == "Sub" else "🇬🇧 English dub"
                # The same files as the AV1 ones on Drive
                streams.append(detailed(torrent_stream(source, index, f"NaruCannon Recut\n{'Extended ' if extended else ''}{language}", speech), details(media, "AV1", source[2][index][0])))
            write(f"stream/series/{vid}.json", {"streams": streams})

    seasons[0]["overview"] += " • The Naruto watch guide prefers Naruto Resealed for this arc."
    resealed_videos = []
    episodes = sorted((int(m[1]), m[2], i, n, size) for i, (n, size) in enumerate(resealed[2]) if (m := re.match(r"\[Naruto Resealed\] (\d+) (.+?) \[", n)))
    for (n, name, i, file, size), eps in zip(episodes, spread(list(range(1, 20)), len(episodes))):
        vid = f"nr_resealed_{n:02}"
        resealed_videos.append({"id": vid, "title": f"{name} {n:02}", "season": 1, "episode": n, "released": anime["naruto"][eps[-1] - 1]["released"], "thumbnail": anime["naruto"][eps[0] - 1].get("thumbnail"), "overview": f"Naruto Resealed, part {n} of {len(episodes)}"})
        write(f"stream/series/{vid}.json", {"streams": [detailed(torrent_stream(resealed, i, "Naruto Resealed\nDual audio", "🇯🇵 Japanese + 🇬🇧 English, English subtitles"), media.get(f"Torrent/{file}"))]})

    cut_seasons, cut_videos = [], []
    for name, first, last, chapters, episodes in BORUCUT_ARCS:
        there = [n for n in range(first, last + 1) if n in cut]
        gone = [str(n) for n in range(first, last + 1) if n not in cut]
        if not there:
            continue
        note = f" • Missing in its links: {', '.join(gone)}" if gone else ""
        cut_seasons.append({"season": len(cut_seasons) + 1, "name": name, "overview": f"Ch. {chapters} • Boruto {episodes}{note}", "poster": f"{POSTERS}/seasons/{META_BORUCUT}/{key(name)}.jpg?v=2"})
        for n, eps in zip(range(first, last + 1), spread(numbers(episodes), last - first + 1)):
            if n not in cut:
                continue
            i, title, file, size = cut[n]
            near, facts = anime["boruto"][eps[0] - 1], media.get(f"Pixeldrain/{file}")
            cut_videos.append({
                "id": f"nr_borucut_{n:02}",
                "title": f"{n:02} - {title}",
                "season": len(cut_seasons),
                "episode": n - first + 1,
                "released": anime["boruto"][eps[-1] - 1]["released"],
                "overview": f"BoruCut, {name} {n - first + 1} of {last - first + 1}{note}",
                "thumbnail": near.get("thumbnail"),
                **({"runtime": f"{facts[1] // 60} min"} if facts else {}),
            })
            write(f"stream/series/nr_borucut_{n:02}.json", {"streams": [detailed({
                "name": "BoruCut\nSub",
                "description": f"{file}\n🇯🇵 Japanese, English subtitles in the picture\n{size / 1e6:.0f} MB • Pixeldrain",
                "url": f"https://pixeldrain.com/api/file/{i}?name={urllib.parse.quote(file)}",
                "behaviorHints": {"notWebReady": True, "bingeGroup": "borucut", "filename": file, "videoSize": size},
            }, facts)]})

    art = "https://images.metahub.space"
    write("stream/series/nr_the_last.json", {"streams": [
        detailed(torrent_stream(f, i, "The Last\nDual audio", "🇯🇵 Japanese + 🇬🇧 English"), media.get(f"Torrent/{f[2][i][0]}"))
        for f in films for i in [max((i for i, (n, _) in enumerate(f[2]) if n.endswith(".mkv")), key=lambda i: f[2][i][1])]
    ]})
    guide_seasons, guide_videos = [], []

    def add(season, episodes):
        guide_seasons.append({**season, "season": len(guide_seasons) + 1})
        guide_videos.extend({**v, "season": len(guide_seasons), "episode": n} for n, v in enumerate(episodes, 1))

    poster = lambda show: f"{art}/poster/medium/{show}/img"
    waves = {"season": 1, "name": "Land of Waves", "overview": "Ch. 1-33 • Naruto 1-19", "poster": f"{POSTERS}/{META_RESEALED}.jpg?v=2"}
    last = {"id": "nr_the_last", "title": film["name"], "released": film["released"], "overview": film.get("description", ""), "thumbnail": f"{art}/background/medium/{THE_LAST_ID}/img"}
    # Boruto's own episode, so that other addons have streams for it.
    boruto = anime["boruto"][38]
    after = {"id": boruto["id"], "title": boruto["name"], "released": boruto["released"], "overview": boruto.get("overview", ""), "thumbnail": boruto.get("thumbnail")}
    add({**waves, "name": "Land of Waves (Naruto Resealed)"}, resealed_videos)
    for season in seasons[1:]:
        if season["name"] == "Sarada Uchiha":
            add({"name": "The Last: Naruto the Movie", "overview": "After the war, before Sarada Uchiha.", "poster": poster(THE_LAST_ID)}, [last])
        add(season, [v for v in videos if v["season"] == season["season"]])
    add({"name": "Boruto", "overview": "Episode 39 of Boruto, before BoruCut.", "poster": poster(SHOWS["boruto"])}, [after])
    for season in cut_seasons:
        add({**season, "name": f"{season['name']} (BoruCut)"}, [v for v in cut_videos if v["season"] == season["season"]])

    base = {"type": "series", "genres": ["Animation", "Action", "Adventure"]}
    link = lambda name, url: [{"name": name, "category": "Links", "url": url}]
    series = [
        {
            **base,
            "id": META_GUIDE,
            "name": "Naruto Watch Guide",
            "poster": f"{POSTERS}/{META_GUIDE}.jpg?v=2",
            "background": f"{art}/background/medium/{SHOWS['shippuden']}/img",
            "description": "Naruto without filler from start to finish, in the order of the Naruto watch guide: Naruto Resealed, NaruCannon Recut, The Last, Sarada Uchiha and BoruCut, which is only subbed.",
            "releaseInfo": "2002-2023",
            "links": link("The watch guide", "https://pastebin.com/Aki5DF13"),
            "seasons": guide_seasons,
            "videos": guide_videos,
        },
        {
            **base,
            "id": META,
            "name": "Naruto (NaruCannon Recut)",
            "poster": f"{POSTERS}/{META}.jpg?v=2",
            "background": f"{art}/background/medium/{SHOWS['shippuden']}/img",
            "description": "All of Naruto and Shippuden without filler, recaps or long flashbacks, in regular-length episodes: 55 hours shorter. Subbed or dubbed. A fan edit.",
            "releaseInfo": "2002-2017",
            "links": link("NaruCannon Recut's sheet", f"https://docs.google.com/spreadsheets/d/{SHEET}"),
            "seasons": seasons,
            "videos": videos,
        },
        {
            **base,
            "id": META_RESEALED,
            "name": "Naruto Resealed",
            "poster": f"{POSTERS}/{META_RESEALED}.jpg?v=2",
            "background": f"{art}/background/medium/{SHOWS['naruto']}/img",
            "description": "Naruto's first arc, Land of Waves, without filler and padding and with both audio tracks, by a sister project of One Pace. The Naruto watch guide starts here and goes on with NaruCannon Recut from Chūnin Exams. A fan edit, as a torrent.",
            "releaseInfo": "2002",
            "links": link("Naruto Resealed on Nyaa", f"https://nyaa.si/view/{RESEALED}"),
            "seasons": [waves],
            "videos": resealed_videos,
        },
        {
            **base,
            "id": META_BORUCUT,
            "name": "BoruCut",
            "poster": f"{POSTERS}/{META_BORUCUT}.jpg?v=2",
            "background": f"{art}/background/medium/{SHOWS['boruto']}/img",
            "description": "Boruto with only what is in the manga, about 15 hours instead of 112. In Japanese, with English subtitles in the picture. Some episodes of the last arc are missing in its links. A fan edit.",
            "releaseInfo": "2017-2023",
            "links": link("BoruCut's site", BORUCUT),
            "seasons": cut_seasons,
            "videos": cut_videos,
        },
    ]

    for s in series:
        if len({v["id"] for v in s["videos"]}) != len(s["videos"]):
            raise ValueError(f"two episodes of {s['name']} have the same id")
        before = published(s["id"])
        if len(s["videos"]) < before - 3:
            raise ValueError(f"only {len(s['videos'])} episodes of {s['name']}, {before} before")

    # Only the torrents, for addons that send them through a debrid service (StremThru Wrap).
    write("torrents/manifest.json", {
        "id": "io.github.ang3lo-azevedo.naruto-recut.torrents",
        "version": "1.1.0",
        "name": "Naruto Recut torrents",
        "description": "Only the torrents of the Naruto Recut addon.",
        "types": ["series"],
        "resources": [{"name": "stream", "types": ["series"], "idPrefixes": ["nr_"]}],
        "idPrefixes": ["nr_"],
        "catalogs": [],
    })
    folder = os.path.join(OUT, "stream/series")
    for file in os.listdir(folder):
        with open(os.path.join(folder, file), "rb") as f:
            only = [s for s in json.load(f)["streams"] if "infoHash" in s]
        if only:
            write(f"torrents/stream/series/{file}", {"streams": only})
    write("manifest.json", {
        "id": "io.github.ang3lo-azevedo.naruto-recut",
        "version": "1.5.0",
        "name": "Naruto Recut",
        "description": "Naruto and Shippuden without filler: NaruCannon Recut, from the project's own Google Drive and Pixeldrain files, Naruto Resealed, and BoruCut. Unofficial.",
        "logo": f"https://images.metahub.space/logo/medium/{SHOWS['naruto']}/img",
        "types": ["series"],
        "resources": ["catalog", {"name": "meta", "types": ["series"], "idPrefixes": [META_GUIDE, META, META_RESEALED, META_BORUCUT]}, {"name": "stream", "types": ["series"], "idPrefixes": ["nr_"]}],
        "idPrefixes": [META_GUIDE, META, META_RESEALED, META_BORUCUT, "nr_"],
        "catalogs": [{"type": "series", "id": META_GUIDE, "name": "Naruto Watch Guide"}, {"type": "series", "id": META, "name": "NaruCannon Recut"}, {"type": "series", "id": META_RESEALED, "name": "Naruto Resealed"}, {"type": "series", "id": META_BORUCUT, "name": "BoruCut"}],
    })
    for s in series:
        preview = {k: v for k, v in s.items() if k not in ("links", "seasons", "videos")}
        write(f"catalog/series/{s['id']}.json", {"metas": [preview]})
        write(f"meta/series/{s['id']}.json", {"meta": s})
    print(f"{len(videos)} + {len(resealed_videos)} + {len(cut_videos)} episodes in {len(seasons)} arcs, {len(found)} files, {sum(1 for f in found if not f[4])} limited by Google now, not downloadable: {', '.join(blocked) or 'none'}, {sum(len(t) for t in torrents.values())} in torrents ({datetime.date.today()})")


if __name__ == "__main__":
    try:
        shutil.rmtree(OUT, ignore_errors=True)
        main()
    except (OSError, ValueError, KeyError, StopIteration) as exc:
        sys.exit(f"::error::Naruto Recut addon: {type(exc).__name__}: {exc}")
