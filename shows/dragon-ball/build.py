#!/usr/bin/env python3
"""Dragon Ball fan edits as an addon for Stremio and AIOStreams, as plain files in dist/.

Dragon Ball Recut, Dragon Ball Z Recut and Dragon Ball Kai Z-Cut are a series each, with a season per
arc. A fourth one, the watch guide, goes through the whole story in the order of GUIDE below. Runs
daily (.github/workflows/publish.yml) and takes each project's newest version by its own uploader.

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
GUIDE = "https://docs.google.com/presentation/d/1MA7D7__nBUQACGhTJuYrzKK4b6B_Y_R07n2BeoGVy7U"
# Uploader on Nyaa, title: the newest upload counts
RECUT = ("WhereIsTheMilkman", r"Dragon Ball Recut \(Complete\) WITH BROADCAST AUDIO")
Z_RECUT = ("Team-Mirolo", r"\[Team Kienzan\] Dragon Ball Z Recut \[480p-Lite\]")
RECUT_ARCHIVE, KAI_ARCHIVE = "dragon-ball-recut", "dragon-ball-kai-z-cut_ATOMIC_Kai"
Z_LINKS = "https://linktr.ee/dbzrecut"
RECUT_SHEET, Z_SHEET = "1zgU-8g85YH4Ml4YQNESm0D_oZzbMbgn5SiEDRC5_YDw", "1YLHNitsS3GD5rJ2L8ZF-EAm-wZBFApwO6Nr_NMTyWCM"
# The Z sheet's tabs without spoilers in the titles
Z_TABS = {"Saiyan": 2090960865, "Freeza": 940956118, "Cell": 608862923, "Buu": 907625669}
DB, DBZ, KAI, SUPER, DAIMA = "tt0088509", "tt0214341", "tt1409055", "tt4644488", "tt29485149"
# Kai Z-Cut's arcs: name, last episode
KAI_ARCS = [("Saiyan", 17), ("Freeza", 54), ("Cell", 98), ("Buu", 167)]
# TV specials: id, title, IMDb id, a word in the file's name, the Z Recut episode before it
SPECIALS_PAGE = 2072484
SPECIALS = [("bardock", "Bardock, The Father of Goku", "tt0142245", "Bardock.The.Father", "041"), ("trunks", "The History of Trunks", "tt0142247", "The.History.of.Trunks", "059")]
FILMS = [("battle_of_gods", "tt2263944", 1008852), ("resurrection_f", "tt3819668", 1008854), ("broly", "tt7961060", 1150993), ("super_hero", "tt14614892", 1646389)]
ART = "https://images.metahub.space"
POSTERS = "https://raw.githubusercontent.com/ang3lo-azevedo/AIOStreams-config/main/anime-edits/posters"
# The arcs with their own poster (AIOStreams-config/scripts/edit_posters.py)
ARC_POSTERS = {
    "dragonballrecut": ["Son Goku Saga", "Red Ribbon Saga", "Piccolo Saga"],
    "dragonballzrecut": ["Saiyan Saga", "Freeza Saga", "Cell Saga", "Buu Saga"],
    "dragonballkaizcut": ["Saiyan Saga", "Freeza Saga", "Cell Saga", "Buu Saga"],
}
TVMAZE = {DBZ: 2103, SUPER: 2368, DAIMA: 75093}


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


def numbers(text):
    return [n for a, b in re.findall(r"(\d+)(?:\s*-\s*(\d+))?", text) for n in range(int(a), int(b or a) + 1)]


def write(path, content):
    file = os.path.join(OUT, path)
    os.makedirs(os.path.dirname(file), exist_ok=True)
    with open(file, "wb") as f:
        f.write(content if isinstance(content, bytes) else json.dumps(content, ensure_ascii=False, separators=(",", ":")).encode())


def write_torrents(manifest):
    """Only the torrents, for addons that send them through a debrid service (StremThru Wrap). Without
    Dragon Ball Z Recut's: it has so many files that TorBox keeps it as one ZIP, which cannot play."""
    write("torrents/manifest.json", manifest)
    folder = os.path.join(OUT, "stream/series")
    for file in os.listdir(folder):
        if file.startswith("db_z_"):
            continue
        with open(os.path.join(folder, file), "rb") as f:
            found = [s for s in json.load(f)["streams"] if "infoHash" in s]
        if found:
            write(f"torrents/stream/series/{file}", {"streams": found})


def published(meta):
    """How many episodes the site has now."""
    try:
        with urllib.request.urlopen(f"{SITE}/meta/series/{meta}.json", timeout=30) as r:
            return len(json.loads(r.read())["meta"]["videos"])
    except urllib.error.HTTPError as e:
        if e.code != 404:
            raise
        return 0


def newest(uploader, title):
    """The page of the uploader's latest upload with this title."""
    page = get(f"https://nyaa.si/user/{uploader}?f=0&c=0_0&q={urllib.parse.quote('dragon ball')}").decode()
    found = [int(i) for i, name in re.findall(r'href="/view/(\d+)" title="([^"]+)"', page) if re.match(title, html.unescape(name))]
    if not found:
        raise ValueError(f"nothing by {uploader} called {title}")
    return max(found)


def archive(item):
    return json.loads(get(f"https://archive.org/metadata/{item}"))["files"]


def sheet(key, tab):
    return list(csv.reader(io.StringIO(get(f"https://docs.google.com/spreadsheets/d/{key}/export?format=csv&gid={tab}").decode())))


def cinemeta(kind, imdb):
    return json.loads(get(f"https://v3-cinemeta.strem.io/meta/{kind}/{imdb}.json"))["meta"]


def with_stills(videos, found):
    """The episodes with TVmaze's pictures, as Cinemeta's are often gone"""
    stills = [(e["image"] or {}).get("original") for e in json.loads(get(f"https://api.tvmaze.com/shows/{found}/episodes"))]
    if len(stills) != len(videos):
        print(f"::warning::TVmaze has {len(stills)} episodes of {found}, not {len(videos)}: no pictures from there")
        return videos
    return [{**v, "thumbnail": still or f"{ART}/background/medium/{v['id'].split(':')[0]}/img"} for v, still in zip(videos, stills)]


def arc_poster(edit, arc, other):
    # The watch guide's "Dragon Ball Z: Cell Saga"
    show, _, name = arc.rpartition(": ")
    edit = {"Dragon Ball": "dragonballrecut", "Dragon Ball Z": "dragonballzrecut"}.get(show, edit)
    return f"{POSTERS}/seasons/{edit}/{name.lower().replace(' ', '_')}.jpg?v=2" if name in ARC_POSTERS.get(edit, []) else other


def show(imdb):
    return with_stills(sorted((v for v in cinemeta("series", imdb)["videos"] if v["season"] > 0), key=lambda v: (v["season"], v["episode"])), TVMAZE[imdb])


def tvmaze(imdb):
    """The same as show(), from TVmaze"""
    found = json.loads(get(f"https://api.tvmaze.com/lookup/shows?imdb={imdb}"))["id"]
    return [{
        "season": e["season"],
        "name": e["name"],
        "released": f"{e['airdate'] or '1986-02-26'}T00:00:00.000Z",
        "thumbnail": (e["image"] or {}).get("original"),
        "overview": html.unescape(re.sub(r"<[^>]+>", "", e["summary"] or "")).strip(),
    } for e in json.loads(get(f"https://api.tvmaze.com/shows/{found}/episodes"))]


def pixeldrain_lists():
    """Dragon Ball Z Recut's own Pixeldrain links: {episode: (id, name, bytes)}"""
    page = re.search(r'id="__NEXT_DATA__"[^>]*>(.*?)</script>', get(Z_LINKS).decode(), re.S)
    lists = re.findall(r"https://pixeldrain\.com/l/(\w+)", page[1] if page else "")
    if not lists:
        raise ValueError(f"no Pixeldrain links on {Z_LINKS}")
    out = {}
    for key in dict.fromkeys(lists):
        for f in json.loads(get(f"https://pixeldrain.com/api/list/{key}"))["files"]:
            m = re.search(r"Dragon Ball Z Recut - (\d+(?:\.5)?) \[", f["name"])
            if m:
                out[m[1]] = (f["id"], f["name"], f["size"])
    return out


def link_stream(name, group, file, size, speech, where, url):
    return {
        "name": name,
        "description": f"{file}\n{speech}\n{size / 1e6:.0f} MB • {where}",
        "url": url,
        "behaviorHints": {"notWebReady": True, "bingeGroup": group, "filename": file, "videoSize": size},
    }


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


def measure_all(files):
    """{"where/name": [bytes, *measure()]} for [(where, name, bytes, url)]; only new or changed files are read."""
    with open(os.path.join(ROOT, "media.json"), "rb") as f:
        media = json.load(f)
    try:
        with urllib.request.urlopen(f"{SITE}/media/dragon-ball.json", timeout=30) as r:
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


def main():
    with ThreadPoolExecutor(12) as pool:
        pages = [pool.submit(lambda p: torrent(get(f"https://nyaa.si/download/{newest(*p)}.torrent")), p) for p in (RECUT, Z_RECUT)]
        numbered = [pool.submit(lambda i: torrent(get(f"https://nyaa.si/download/{i}.torrent")), i) for i in (SPECIALS_PAGE, *(f[2] for f in FILMS))]
        films = [pool.submit(cinemeta, "movie", i) for i in [s[2] for s in SPECIALS] + [f[1] for f in FILMS]]
        shows = {i: pool.submit(f, i) for i, f in ((DB, tvmaze), (DBZ, show), (KAI, tvmaze), (SUPER, show), (DAIMA, show))}
        recut_rows, z_rows = pool.submit(sheet, RECUT_SHEET, 0), {k: pool.submit(sheet, Z_SHEET, t) for k, t in Z_TABS.items()}
        direct, kai_files, light = pool.submit(archive, RECUT_ARCHIVE), pool.submit(archive, KAI_ARCHIVE), pool.submit(pixeldrain_lists)
        kai_name = sorted(f["name"] for f in kai_files.result() if f["name"].endswith(".torrent") and "/" not in f["name"] and "Dual-Audio" in f["name"])[-1]
        kai = torrent(get(f"https://archive.org/download/{KAI_ARCHIVE}/{urllib.parse.quote(kai_name)}"))
        recut, z = (p.result() for p in pages)
        specials, *film_torrents = (p.result() for p in numbered)
        films = [f.result() for f in films]
        shows = {i: f.result() for i, f in shows.items()}
        recut_rows, z_rows, light = recut_rows.result(), {k: f.result() for k, f in z_rows.items()}, light.result()
        direct = {f["name"]: int(f["size"]) for f in direct.result() if f["name"].endswith(".mkv")}

    media = measure_all([("Internet Archive", n, size, f"https://archive.org/download/{RECUT_ARCHIVE}/{urllib.parse.quote(n)}") for n, size in direct.items()]
                        + [("Pixeldrain", n, size, f"https://pixeldrain.com/api/file/{i}") for i, n, size in light.values()])

    both, subbed = "🇯🇵 Japanese + 🇬🇧 English, English subtitles", "🇯🇵 Japanese, English subtitles"

    def video(vid, title, originals, facts, minutes=None):
        text = "\n".join(dict.fromkeys(e["overview"].strip() for e in originals if e.get("overview")))
        picture = next((e["thumbnail"] for e in originals if e.get("thumbnail")), None)
        return {
            "id": vid,
            "title": title,
            "released": max((e["released"] for e in originals), default="1986-02-26T00:00:00.000Z"),
            "overview": "\n".join(filter(None, [" • ".join(filter(None, facts)), text])),
            **({"thumbnail": picture} if picture else {}),
            **({"runtime": f"{minutes} min"} if minutes else {}),
        }

    def pick(anime, text):
        return [anime[n - 1] for n in numbers(text) if n <= len(anime)]

    # Dragon Ball Recut: [(season name, poster, text, [video])]
    recut_files = {int(m[1]): i for i, (n, _) in enumerate(recut[2]) if (m := re.match(r"Dragon\.Ball\.Recut\.E(\d+)\.", n))}
    recut_seasons = []
    for row in recut_rows:
        m = re.match(r"Ep (\d+) - (.+)", row[1])
        if row[0].strip() and m:
            recut_seasons.append((re.sub(r"\s+", " ", row[0]).strip(), DB, "Dragon Ball Recut", []))
        if not m or int(m[1]) not in recut_files:
            continue
        n, index = int(m[1]), recut_files[int(m[1])]
        vid, (file, size) = f"db_recut_{n:02}", recut[2][index]
        length = re.match(r"(\d+)m", row[4])
        recut_seasons[-1][3].append(video(vid, f"{n:02} - {m[2].replace('—', ' - ')}", pick(shows[DB], row[3]), [f"Ch. {row[2]}", f"Dragon Ball {row[3]}", "Dragon Ball Recut"], length and int(length[1])))
        found = media.get(f"Internet Archive/{file}") if direct.get(file) == size else None
        streams = [detailed(torrent_stream(recut, index, "Dragon Ball Recut\nDual audio", both), found)]
        if direct.get(file) == size:
            streams.append(detailed(link_stream("Dragon Ball Recut\nDual audio", "dragon-ball-recut", file, size, both, "Internet Archive", f"https://archive.org/download/{RECUT_ARCHIVE}/{urllib.parse.quote(file)}"), found))
        write(f"stream/series/{vid}.json", {"streams": streams})

    z_files = {m[1]: i for i, (n, _) in enumerate(z[2]) if (m := re.match(r"Dragon Ball Z Recut - (\d+(?:\.5)?) \[.*\.mkv$", n))}
    z_seasons = []
    for arc, rows in z_rows.items():
        z_seasons.append((f"{arc} Saga", DBZ, "Dragon Ball Z Recut", []))
        for row in rows:
            n = row[1].strip()
            if not re.fullmatch(r"\d+(\.5)?", n) or n not in z_files and n not in light:
                continue
            vid, extra = f"db_z_{n.replace('.', '_')}", ".5" in n
            hours, minutes = (int(x) for x in row[8].split(":")[:2]) if row[8].count(":") == 2 else (0, 0)
            z_seasons[-1][3].append(video(vid, f"{n} - {row[2].strip()}", pick(shows[DBZ], row[4]), [row[3] if "Ch." in row[3] else "", row[4].replace("Ep.", "Dragon Ball Z"), "Dragon Ball Z Recut", "Best of the filler, optional" if extra else ""], hours * 60 + minutes))
            streams, found = [], media.get(f"Pixeldrain/{light[n][1]}") if n in light else None
            if n in z_files:
                # The same episode in another file, so only its length is known
                streams.append(detailed(torrent_stream(z, z_files[n], "Dragon Ball Z Recut\nSub", subbed), found, True))
            if n in light:
                file, name, size = light[n]
                streams.append(detailed(link_stream("Dragon Ball Z Recut\nSub", "dragon-ball-z-recut", name, size, subbed, "Pixeldrain", f"https://pixeldrain.com/api/file/{file}?name={urllib.parse.quote(name)}"), found))
            write(f"stream/series/{vid}.json", {"streams": streams})

    # TVmaze has the later episodes in another order, so those get no text and the series' picture
    first = [e for e in shows[KAI] if e["season"] == 1][:98]
    plain = {"released": "2014-04-06T00:00:00.000Z", "thumbnail": f"{ART}/background/medium/{KAI}/img"}
    kai_seasons, low = [], 1
    kai_files = {int(m[1]): (i, m[2]) for i, (n, _) in enumerate(kai[2]) if "(" not in n and (m := re.match(r"Dragon\.Ball\.Kai\.Z-Cut\.E(\d+)\.(.+)\.V[\d.]+\.480p", n))}
    for arc, high in KAI_ARCS:
        kai_seasons.append((f"{arc} Saga", KAI, "Dragon Ball Kai Z-Cut", []))
        for n in range(low, high + 1):
            if n not in kai_files:
                raise ValueError(f"Kai Z-Cut has no episode {n}")
            index, title = kai_files[n]
            near = first[n - 1:n] or [plain]
            vid = f"db_kai_{n:03}"
            title = re.sub(r"(?<=\w)\.(?=\w)|(?<=[!?,'])\.|(?<=\.\.\.)\.|(?<=vs\.)\.|\.(?=-)|(?<=-)\.", " ", title)
            kai_seasons[-1][3].append(video(vid, f"{n:03} - {title}", near, ["Dragon Ball Kai Z-Cut"]))
            write(f"stream/series/{vid}.json", {"streams": [detailed(torrent_stream(kai, index, "Dragon Ball Kai Z-Cut\nDual audio", both), media.get(f"Torrent/{kai[2][index][0]}"))]})
        low = high + 1

    def film(vid, meta, found, index):
        write(f"stream/series/{vid}.json", {"streams": [detailed(torrent_stream(found, index, f"{meta['name']}\nDual audio", both), media.get(f"Torrent/{found[2][index][0]}"))]})
        return {"id": vid, "title": meta["name"], "released": meta.get("released") or "1990-10-17T00:00:00.000Z", "overview": meta.get("description") or "", "thumbnail": f"{ART}/background/medium/{meta['id']}/img", **({"runtime": meta["runtime"]} if meta.get("runtime") else {})}

    after = {}
    for (key_, title, imdb, word, before), meta in zip(SPECIALS, films):
        index = next(i for i, (n, _) in enumerate(specials[2]) if word in n)
        after[f"db_z_{before}"] = film(f"db_special_{key_}", {**meta, "id": imdb, "name": f"TV special - {title}"}, specials, index)
    movies = [film(f"db_film_{k}", {**meta, "id": imdb}, t, max((i for i, (n, _) in enumerate(t[2]) if n.endswith(".mkv")), key=lambda i: t[2][i][1])) for (k, imdb, _), meta, t in zip(FILMS, films[len(SPECIALS):], film_torrents)]
    own = lambda videos: [{k: v[k] for k in ("id", "released", "overview", "thumbnail") if v.get(k)} | {"title": v["name"]} for v in videos]
    others = "streams from your other addons"
    guide = [(f"Dragon Ball: {name}", poster, text, videos) for name, poster, text, videos in recut_seasons]
    guide += [(f"Dragon Ball Z: {name}", poster, text, [x for v in videos for x in ([v, after[v["id"]]] if v["id"] in after else [v])]) for name, poster, text, videos in z_seasons]
    guide += [
        ("Battle of Gods and Resurrection F", FILMS[0][1], "The films, which replace episodes 1-27 of Dragon Ball Super", movies[:2]),
        ("Dragon Ball Super", SUPER, f"From episode 28, after the films • The series itself, with {others}", own(shows[SUPER][27:])),
        ("Dragon Ball Daima", DAIMA, f"Set before Super • The series itself, with {others}", own(shows[DAIMA])),
        ("Broly and Super Hero", FILMS[2][1], "The films after Dragon Ball Super", movies[2:]),
    ]

    link = lambda name, url: [{"name": name, "category": "Links", "url": url}]
    out = []
    for meta, name, imdb, years, text, links, parts in [
        ("dragonballguide", "Dragon Ball Watch Guide", DB, "1986-", "Dragon Ball without filler from start to finish, in the order of the Dragon Ball Watch Guide: Dragon Ball Recut, Dragon Ball Z Recut with the two TV specials, the films, Super and Daima.", link("The watch guide", GUIDE), guide),
        ("dragonballrecut", "Dragon Ball Recut", DB, "1986-1989", "The first series without filler, in Japanese and English, with the original broadcast audio, by WhereIsTheMilkman. A fan edit.", link("The episodes' sheet", f"https://docs.google.com/spreadsheets/d/{RECUT_SHEET}"), recut_seasons),
        ("dragonballzrecut", "Dragon Ball Z Recut", DBZ, "1989-1996", "Dragon Ball Z without filler and padding, in the manga's order, with the original music. Japanese with subtitles, by Team Kienzan. A fan edit.", link("The project's sheet", f"https://docs.google.com/spreadsheets/d/{Z_SHEET}"), z_seasons),
        ("dragonballkaizcut", "Dragon Ball Kai Z-Cut", KAI, "2009-2015", "Kai's dialogue and pace with the picture and sound of the original Dragon Ball Z, in English and Japanese: the watch guide's choice for the dub, by ATOMIC_Kai. A fan edit.", link("The project's page", f"https://archive.org/details/{KAI_ARCHIVE}"), kai_seasons),
    ]:
        seasons, videos = [], []
        for title, poster, about, entries in parts:
            seasons.append({"season": len(seasons) + 1, "name": title, "overview": about, "poster": arc_poster(meta, title, f"{ART}/poster/medium/{poster}/img")})
            videos += [{**v, "season": len(seasons), "episode": n} for n, v in enumerate(entries, 1)]
        if len({v["id"] for v in videos}) != len(videos):
            raise ValueError(f"two episodes of {name} have the same id")
        before = published(meta)
        if not videos or len(videos) < before - 3:
            raise ValueError(f"only {len(videos)} episodes of {name}, {before} before")
        preview = {"id": meta, "type": "series", "name": name, "genres": ["Animation", "Action", "Adventure"], "poster": f"{POSTERS}/{meta}.jpg?v=2", "background": f"{ART}/background/medium/{imdb}/img", "logo": f"{ART}/logo/medium/{imdb}/img", "description": text, "releaseInfo": years}
        write(f"catalog/series/{meta}.json", {"metas": [preview]})
        write(f"meta/series/{meta}.json", {"meta": {**preview, "links": links, "seasons": seasons, "videos": videos}})
        out.append((meta, name))
        print(f"{name}: {len(videos)} episodes, " + ", ".join(f"{s['name']} {len(p[3])}" for s, p in zip(seasons, parts)))

    metas = [m for m, _ in out]
    base = {"version": "1.1.0", "types": ["series"]}
    streams = {"name": "stream", "types": ["series"], "idPrefixes": ["db_"]}
    write("manifest.json", {
        **base,
        "id": "io.github.ang3lo-azevedo.dragon-ball-recut",
        "name": "Dragon Ball Recut",
        "description": "Dragon Ball without filler: Dragon Ball Recut, Dragon Ball Z Recut and Dragon Ball Kai Z-Cut, from the projects' own releases, and all of it in the order of the Dragon Ball Watch Guide. Unofficial.",
        "logo": f"{ART}/logo/medium/{DB}/img",
        "resources": ["catalog", {"name": "meta", "types": ["series"], "idPrefixes": metas}, streams],
        "idPrefixes": [*metas, "db_"],
        "catalogs": [{"type": "series", "id": m, "name": n} for m, n in out],
    })
    write_torrents({**base, "id": "io.github.ang3lo-azevedo.dragon-ball-recut.torrents", "name": "Dragon Ball Recut torrents", "description": "Only the torrents of the Dragon Ball Recut addon.", "resources": [streams], "idPrefixes": ["db_"], "catalogs": []})
    print(f"{len(light)} files on Pixeldrain, {len(direct)} on the Internet Archive ({datetime.date.today()})")


if __name__ == "__main__":
    try:
        shutil.rmtree(OUT, ignore_errors=True)
        main()
    except (OSError, ValueError, KeyError, IndexError, StopIteration) as exc:
        sys.exit(f"::error::Dragon Ball Recut addon: {type(exc).__name__}: {exc}")
