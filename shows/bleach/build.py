#!/usr/bin/env python3
"""Concentrated Bleach and Hollowed Bleach as an addon for Stremio and AIOStreams, as plain files in dist/.

Each project is a series with a season per arc, and a third one, the watch guide, has both in the
order of the Bleach Watch Guide (GUIDE below). Episodes come from the projects' own Google Drive and
Pixeldrain folders and sheets. Runs daily (.github/workflows/publish.yml), so new episodes and
versions show up on their own: the guide moves from Hollowed to Concentrated Bleach by manga chapter.

When anything it needs cannot be read it fails, and the site keeps what was last published.

Usage:  python3 -I build.py
"""
import csv
import datetime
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
GUIDE = "https://docs.google.com/presentation/d/1Tkt-5lpdhNevAMtIy-S4uQ9NsskNZLzZ483JInqMTr8"
DRIVE = {"cb": "1VupbYqbi6Emf0kSBgnQ6Knvs6yOFf6Cr", "hb": "10-67kPdJpWFUJZudAOTsTmcF1gTv5HKh"}
PIXELDRAIN = [("cb", "Sub", "rwPVCu7Z"), ("cb", "Dub", "goCGsiJG"), ("hb", "Sub", "9spuTVX2"), ("hb", "Dub", "y1AECf9N")]
SHEETS = {"cb": "1bz-Ye4yAXmX31K_abAV7kNUq3lwOBg6aiOxAHaFDRl8", "hb": "1-ipC6DpZw4GlmMnUw4fOsIWXCbK0s0St2vbsMPr6WfI", "v3": "1E8h5WKvbYc_15ImxzFqU5P2VBqZ9fyWizOEVpV95Uu0"}
NAMES = {"cb": "Concentrated Bleach", "hb": "Hollowed Bleach"}
BLEACH, TYBW, MEMORIES = "tt0434665", "tt14986406", "tt1105263"
ART = "https://images.metahub.space"
POSTERS = "https://raw.githubusercontent.com/ang3lo-azevedo/AIOStreams-config/main/anime-edits/posters"
ARC_POSTERS = {"substitute_soul_reaper", "soul_society", "arrancar", "the_lost_agent"}
TVMAZE = {BLEACH: 1905, TYBW: 80375}
# Arc, its last manga chapter
ARCS = [("Substitute Soul Reaper", 50), ("Soul Society", 182), ("Arrancar", 423), ("The Lost Agent", 479)]
# Where the guide puts Hollowed Bleach's specials: after this Concentrated Bleach episode
SPECIALS = {"45": "SP01", "50": "SP02"}
# What Hollowed Bleach's EX episodes change, from the notes linked in its sheet
EX = {
    "1": "Alternate version: the start is changed to follow the filler Bount arc.",
    "27": "Alternate version: episodes 27, 28 and 29 as one movie, with no added scenes. Go on with 29.5.",
    "50": "Alternate version: the ending is changed to lead into the filler Gotei 13 Invading Army arc.",
    "62": "Alternate version: keeps the anime's original ending sequence.",
}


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


def pixeldrain(path):
    """[(path, name, bytes)] of the videos in the folder and the ones inside it"""
    out = []
    for c in json.loads(get(f"https://pixeldrain.net/api/filesystem{urllib.parse.quote(path)}?stat"))["children"]:
        if c["type"] == "dir":
            out += pixeldrain(c["path"])
        elif c["name"].endswith((".mkv", ".mp4")):
            out.append((c["path"], c["name"], c["file_size"]))
    return out


def sheet(key):
    return list(csv.reader(io.StringIO(get(f"https://docs.google.com/spreadsheets/d/{SHEETS[key]}/export?format=csv&gid=0").decode())))


def show(imdb):
    videos = json.loads(get(f"https://v3-cinemeta.strem.io/meta/series/{imdb}.json"))["meta"]["videos"]
    return with_stills(sorted((v for v in videos if v["season"] > 0), key=lambda v: (v["season"], v["episode"])), TVMAZE[imdb])


def with_stills(videos, found):
    """The episodes with TVmaze's pictures, as Cinemeta's are often gone"""
    stills = [(e["image"] or {}).get("original") for e in json.loads(get(f"https://api.tvmaze.com/shows/{found}/episodes"))]
    if len(stills) != len(videos):
        print(f"::warning::TVmaze has {len(stills)} episodes of {found}, not {len(videos)}: no pictures from there")
        return videos
    return [{**v, "thumbnail": still or f"{ART}/background/medium/{v['id'].split(':')[0]}/img"} for v, still in zip(videos, stills)]


def arc_poster(arc, other):
    """The arc's own poster (AIOStreams-config/scripts/edit_posters.py), or else another"""
    name = re.sub(r"[^a-z0-9]+", "_", re.sub("['’]", "", arc.lower())).strip("_")
    return f"{POSTERS}/seasons/bleach/{name}.jpg?v=3" if name in ARC_POSTERS else f"{POSTERS}/hollowedbleach.jpg?v=3" if arc in ("Specials", "Alternate versions (EX)") else other


def summaries(imdb):
    """What TVmaze says of each episode, in order."""
    found = json.loads(get(f"https://api.tvmaze.com/lookup/shows?imdb={imdb}"))["id"]
    return [html.unescape(re.sub(r"<[^>]+>", "", e["summary"] or "")).strip() for e in json.loads(get(f"https://api.tvmaze.com/shows/{found}/episodes"))]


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


def understand(project, name):
    """"Hollowed Bleach v3 21 - THE BAD JOKE (Sub).mp4" -> ("v3", "21", "THE BAD JOKE")"""
    m = re.match(r"(?:Hollowed Bleach )?(v3 )?(SP\d+|\d+(?:\.5)?)( EX)?(?: \(0(?:\.8)?\))? - (.+?)(?: \((?:sub|dub)\))?\.(?:mkv|mp4)$", name, re.I)
    return ("ex" if m[3] else "v3" if m[1] or m[2].startswith("SP") and project == "hb" else project, m[2], re.sub(r"\s+", " ", m[4])) if m else None


def position(chapters):
    """Where in the manga an episode ends. Chapters -108 to -97, and 0.8, come after 315; the other ones below 1 are flashbacks."""
    found = [float(n) for n in re.findall(r"-?\d+(?:\.\d+)?", re.sub(r"(?<=\d)\s*-\s*(?=\d)", " to ", chapters))]
    places = [n if n >= 1 else 315 + (n + 109) / 100 if n <= -97 else 315.5 for n in found if n >= 1 or n <= -97 or n == 0.8]
    return max(places, default=None)


def numbers(text):
    return [n for a, b in re.findall(r"(\d+)(?:\s*-\s*(\d+))?", text) for n in range(int(a), int(b or a) + 1)]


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


def measure_all(files):
    """{"where/name": [bytes, *measure()]} for [(where, name, bytes, url)]; only new or changed files are read."""
    with open(os.path.join(ROOT, "media.json"), "rb") as f:
        media = json.load(f)
    try:
        with urllib.request.urlopen(f"{SITE}/media/bleach.json", timeout=30) as r:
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
    with ThreadPoolExecutor(8) as pool, ThreadPoolExecutor(24) as many:
        sheets = {k: pool.submit(sheet, k) for k in SHEETS}
        anime, tybw, tybw_text = pool.submit(show, BLEACH), pool.submit(show, TYBW), pool.submit(summaries, TYBW)
        light = [(project, language, pool.submit(pixeldrain, f"/{root}")) for project, language, root in PIXELDRAIN]
        on_drive = [(project, *f) for project, root in DRIVE.items() for f in drive(root, many)]
        sizes = list(many.map(lambda f: size_of(f[1]), on_drive))
        sheets, anime, tybw, tybw_text = {k: f.result() for k, f in sheets.items()}, anime.result(), tybw.result(), tybw_text.result()
        found = [(p, "Google Drive", drive_url(i, f"[{NAMES[p]}] {n}"), n, size, re.search(r"\((sub|dub)\)", n, re.I)) for (p, i, n), size in zip(on_drive, sizes) if size != 0]
        found = [(p, where, url, n, size, m[1].title() if m else "Dual audio") for p, where, url, n, size, m in found]
        for project, language, files in light:
            for path, name, size in files.result():
                found.append((project, "Pixeldrain", f"https://pixeldrain.net/api/filesystem{urllib.parse.quote(path)}?name={urllib.parse.quote(f'[{NAMES[project]}] {name}')}", name, size, language))
    blocked = sorted(n for (_, _, n), size in zip(on_drive, sizes) if size == 0)

    media = measure_all([(where, name, size, url) for _, where, url, name, size, _ in found])

    # (which numbering, number) -> its row in the sheets
    known = {("cb", r[0].strip()): r for r in sheets["cb"][1:]}
    known.update({("hb", r[0].strip()): r for r in sheets["hb"][1:]})
    v3 = False
    for row in sheets["v3"]:
        v3 = v3 or "V3 EPISODES" in row[1]
        if v3:
            known["v3", row[0].strip()] = row

    files, names = {}, {}
    for project, where, url, name, size, language in found:
        what = understand(project, name)
        if not what:
            print(f"::warning::Not understood: {name}")
            continue
        which, number, title = what
        # Old Pixeldrain copies from before the third version changed the numbers
        if which == "hb" and where == "Pixeldrain" and 20 <= float(number) <= 26:
            continue
        files.setdefault((project, which, number), []).append((["Dual audio", "Sub", "Dub"].index(language), where == "Pixeldrain", language, where, url, name, size))
        names.setdefault((project, which, number), title)

    episodes = {"cb": [], "hb": [], "v3": [], "ex": []}
    for (project, which, number), streams in files.items():
        row = known.get(("hb" if which == "ex" else which, number.lstrip("0") if number not in ("0",) else number)) or known.get(("hb" if which == "ex" else which, number)) or []
        row = row + [""] * 13
        # The sheet's 29.5 is numbered by its chapter
        if which == "hb" and number == "29.5":
            row = known.get(("hb", "0.8"), row) + [""] * 13
        title = row[1].strip() or names[project, which, number]
        originals = [] if "Movie" in row[3] else [anime[n - 1] for n in numbers(row[3]) if n <= len(anime)]
        label = {"cb": "CB", "hb": "HB", "v3": "HB" if number.startswith("SP") else "HB v3", "ex": "HB EX"}[which]
        vid = f"bl_{project}_" + (f"{which}_" if which in ("v3", "ex") else "") + number.lower().replace(".", "_")
        facts = [f"Ch. {row[2]}" if re.search(r"\d", row[2]) else "", f"Bleach {row[3]}" if re.search(r"\d", row[3]) else "", NAMES[project]]
        text = "\n".join(dict.fromkeys(e["overview"].strip() for e in originals if e.get("overview")))
        note = EX.get(number.lstrip("0"), "") if which == "ex" else row[8].strip() if which == "hb" else ""
        video = {
            "id": vid,
            "title": f"{label} {number} - {title}",
            "released": max((e["released"] for e in originals), default="2006-12-16T00:00:00.000Z"),
            "overview": " • ".join(filter(None, facts)) + "".join(f"\n{t}" for t in (note, text) if t),
        }
        picture = next((e["thumbnail"] for e in originals if e.get("thumbnail")), f"{ART}/background/medium/{MEMORIES if number == 'SP01' else BLEACH}/img")
        video["thumbnail"] = picture
        length = [int(n) for n in row[5 if which == "ex" and row[5] else 4].split(":") if n.isdigit()]
        if len(length) in (2, 3):
            video["runtime"] = f"{length[0] * 60 + length[1] if len(length) == 3 else length[0]} min"
        episodes[which].append({"video": video, "number": number, "at": position(row[2])})
        out = []
        for _, _, language, where, url, name, size in sorted(streams, key=lambda s: s[:2] + (-(s[6] or 0),)):
            speech = {"Sub": "🇯🇵 Japanese, English subtitles in the picture", "Dub": "🇬🇧 English dub", "Dual audio": "🇯🇵 Japanese + 🇬🇧 English, English subtitles"}[language]
            shown = f"[{NAMES[project]}] {name}"
            out.append(detailed({
                "name": f"{NAMES[project]}\n{language}",
                "description": f"{shown}\n{speech}\n" + (f"{size / 1e6:.0f} MB • " if size else "") + where,
                "url": url,
                "behaviorHints": {"notWebReady": True, "bingeGroup": f"{project}-{language}-{where}".lower().replace(" ", "-"), "filename": shown, **({"videoSize": size} if size else {})},
            }, media.get(f"{where}/{name}")))
        write(f"stream/series/{vid}.json", {"streams": out})

    for which in episodes:
        episodes[which].sort(key=lambda e: (e["number"].startswith("SP"), float(e["number"].lstrip("SP"))))
    special = {e["number"]: e for e in episodes["v3"] if e["number"].startswith("SP")}
    third = [e for e in episodes["v3"] if not e["number"].startswith("SP")]
    if not third or len(episodes["cb"]) < 50 or len(special) != 2 or any(e["at"] is None for e in third + episodes["hb"] if e["number"] != "11.5"):
        raise ValueError("episodes or chapters are missing")

    def arc(e, before):
        return next((i for i, (_, last) in enumerate(ARCS) if e["at"] is not None and e["at"] < last + 1), before)

    def series(entries):
        """Seasons and videos, a season per arc, from [(arc, video)]"""
        seasons, videos = [], []
        for i, video in entries:
            name, poster, text = (*i, "")[:3] if isinstance(i, tuple) else (ARCS[i][0], BLEACH, f"Ch. {ARCS[i - 1][1] + 1 if i else 1}-{ARCS[i][1]}")
            if not seasons or seasons[-1]["name"] != name:
                seasons.append({"season": len(seasons) + 1, "name": name, "overview": text, "poster": arc_poster(name, f"{ART}/poster/medium/{poster}/img")})
            videos.append({**video, "season": len(seasons), "episode": sum(v["season"] == len(seasons) for v in videos) + 1})
        return seasons, videos

    concentrated, at = [], 0
    for e in episodes["cb"]:
        at = max(at, arc(e, at))
        concentrated.append((at, e["video"], e))
    # The third version replaces the second where it exists
    first, last = min(e["at"] for e in third), max(e["at"] for e in third)
    hollowed = [e for e in episodes["hb"] if e["at"] and e["at"] < first] + third + [e for e in episodes["hb"] if e["at"] and e["at"] > last]
    done = max(e["at"] or 0 for e in episodes["cb"])
    guide = []
    for at, video, e in concentrated:
        guide.append((at, video))
        if e["number"] in SPECIALS:
            extra = special[SPECIALS[e["number"]]]["video"]
            if e["number"] == "50":
                extra = {**extra, "overview": "The guide's way: pause CB 50 at 16:15, watch this, then go on with CB 50.\n" + extra["overview"]}
            guide.append((at, extra))
    guide += [(arc(e, 2), e["video"]) for e in hollowed if e["at"] > done]
    if len(tybw_text) != len(tybw):
        tybw_text = [""] * len(tybw)
    # Thousand-Year Blood War needs no cuts: its own episodes, for which other addons have streams
    war = ("Thousand-Year Blood War", TYBW, "Ch. 480-686 • The series itself, with streams from your other addons")
    guide += [(war, {"id": v["id"], "title": v["name"], "released": v["released"], "overview": v.get("overview") or text, **({"thumbnail": v["thumbnail"]} if v.get("thumbnail") else {})}) for v, text in zip(tybw, tybw_text)]

    base = {"type": "series", "genres": ["Animation", "Action", "Adventure"], "background": f"{ART}/background/medium/{BLEACH}/img", "logo": f"{ART}/logo/medium/{BLEACH}/img"}
    link = lambda name, url: [{"name": name, "category": "Links", "url": url}]
    sheet_link = lambda k: link(f"{NAMES[k]}'s sheet", f"https://docs.google.com/spreadsheets/d/{SHEETS[k]}")
    extras = [(("Specials", BLEACH), e["video"]) for e in special.values()] + [(("Alternate versions (EX)", BLEACH, "Other versions of episodes 1, 27, 50 and 62. The watch guide uses the normal ones."), e["video"]) for e in episodes["ex"]]
    out = []
    for meta, name, years, text, links, entries in [
        ("bleachguide", "Bleach Watch Guide", "2004-", "Bleach without filler from start to finish, in the order of the Bleach Watch Guide: Concentrated Bleach, Hollowed Bleach with its two specials, and Thousand-Year Blood War.", link("The watch guide", GUIDE), guide),
        ("concentratedbleach", "Concentrated Bleach", "2004-2012", "Bleach without filler and padding, closer to the manga, by Gabby. Still being made: it is now in the Arrancar arc. A fan edit.", sheet_link("cb"), [(a, v) for a, v, _ in concentrated]),
        ("hollowedbleach", "Hollowed Bleach", "2004-2012", "Bleach's Arrancar and Lost Agent arcs without filler and padding, by Knight, with two specials. A fan edit.", sheet_link("hb"), [(arc(e, 2), e["video"]) for e in hollowed] + extras),
    ]:
        seasons, videos = series(entries)
        if len({v["id"] for v in videos}) != len(videos):
            raise ValueError(f"two episodes of {name} have the same id")
        # The guide gets shorter when one Concentrated Bleach episode replaces two of Hollowed's
        if len(videos) < published(meta) - 5:
            raise ValueError(f"only {len(videos)} episodes of {name}, {published(meta)} before")
        preview = {**base, "id": meta, "name": name, "poster": f"{POSTERS}/{meta}.jpg?v=3", "description": text, "releaseInfo": years}
        write(f"catalog/series/{meta}.json", {"metas": [preview]})
        write(f"meta/series/{meta}.json", {"meta": {**preview, "links": links, "seasons": seasons, "videos": videos}})
        out.append((meta, name))
        print(f"{name}: {len(videos)} episodes, " + ", ".join(f"{s['name']} {sum(v['season'] == s['season'] for v in videos)}" for s in seasons))
    metas = [m for m, _ in out]
    write("manifest.json", {
        "id": "io.github.ang3lo-azevedo.bleach-recut",
        "version": "1.1.0",
        "name": "Bleach Recut",
        "description": "Bleach without filler: Concentrated Bleach and Hollowed Bleach, from the projects' own Google Drive and Pixeldrain files, in the order of the Bleach Watch Guide. Unofficial.",
        "logo": f"{ART}/logo/medium/{BLEACH}/img",
        "types": ["series"],
        "resources": ["catalog", {"name": "meta", "types": ["series"], "idPrefixes": metas}, {"name": "stream", "types": ["series"], "idPrefixes": ["bl_"]}],
        "idPrefixes": [*metas, "bl_"],
        "catalogs": [{"type": "series", "id": m, "name": n} for m, n in out],
    })
    print(f"{len(found)} files, {sum(1 for s in sizes if s is None)} limited by Google now, not downloadable: {', '.join(blocked) or 'none'} ({datetime.date.today()})")


if __name__ == "__main__":
    try:
        shutil.rmtree(OUT, ignore_errors=True)
        main()
    except (OSError, ValueError, KeyError, StopIteration) as exc:
        sys.exit(f"::error::Bleach Recut addon: {type(exc).__name__}: {exc}")
