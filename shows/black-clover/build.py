#!/usr/bin/env python3
"""Black Clover Pace as an addon for Stremio and AIOStreams, as plain files in dist/.

A series with a season per arc. Episodes come from the project's own Pixeldrain lists, linked in its
sheet. The arcs it has not reached yet have the original episodes it plans to use, so without the
filler; other addons have streams for those. Runs daily (.github/workflows/publish.yml), so new
episodes and versions take the originals' place on their own.

When anything it needs cannot be read it fails, and the site keeps what was last published.

Usage:  python3 -I build.py
"""
import csv
import datetime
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
import zipfile
from concurrent.futures import ThreadPoolExecutor

ROOT = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(ROOT, "dist")
SITE = "https://ang3lo-azevedo.github.io/anime-edits-addon"
META = "blackcloverpace"
SHEET = "https://docs.google.com/spreadsheets/d/1e7wgCg3vmj5NYSpe0zU7IINaTPAw898aahlGJAmCI28"
OVERVIEW = 1686978277
ARCS = [2126305487, 370365802, 1388684511, 1634687149, 1166442746, 1983729534, 783978409, 980522921, 1134472606, 2095504709]
CLOVER = "tt7441658"
ART = "https://images.metahub.space"
POSTERS = "https://raw.githubusercontent.com/ang3lo-azevedo/AIOStreams-config/main/anime-edits/posters"
# The project's own posters for its arcs, from its sheet (AIOStreams-config/scripts/edit_posters.py)
ARC_POSTERS = {
    "magic_knights_entrance", "dungeon_exploration", "royal_capital_assault", "eye_of_the_midnight_sun_encounter", "seabed_temple",
    "witches_forest", "royal_knights", "elf_reincarnation", "heart_kingdom_joint_struggle", "spade_kingdom_raid",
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


def sheet(tab):
    return list(csv.reader(io.StringIO(get(f"{SHEET}/export?format=csv&gid={tab}").decode())))


def lists():
    """[(Sub or Dub, id, name, bytes)] from the Pixeldrain lists that the sheet links to"""
    with zipfile.ZipFile(io.BytesIO(get(f"{SHEET}/export?format=xlsx"))) as z:
        links = "".join(z.read(n).decode() for n in z.namelist() if n.endswith(".rels"))
    out = []
    for key in sorted(set(re.findall(r"pixeldrain\.com/l/(\w+)", links))):
        found = json.loads(get(f"https://pixeldrain.com/api/list/{key}"))
        language = "Dub" if "[DUB]" in found["title"].upper() else "Sub"
        out += [(language, f["id"], f["name"], f["size"]) for f in found["files"]]
    return out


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
        with urllib.request.urlopen(f"{SITE}/media/black-clover.json", timeout=30) as r:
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


def publish(series, prefix, manifest):
    """The catalog, the page with its episodes, and the manifest"""
    videos = series["videos"]
    if len({v["id"] for v in videos}) != len(videos):
        raise ValueError("two episodes have the same id")
    before = published(META)
    if not videos or len(videos) < before - 3:
        raise ValueError(f"only {len(videos)} episodes, {before} before")
    write(f"catalog/series/{META}.json", {"metas": [{k: v for k, v in series.items() if k not in ("links", "seasons", "videos")}]})
    write(f"meta/series/{META}.json", {"meta": series})
    write("manifest.json", {
        **manifest,
        "logo": series["logo"],
        "types": ["series"],
        "resources": ["catalog", {"name": "meta", "types": ["series"], "idPrefixes": [META]}, {"name": "stream", "types": ["series"], "idPrefixes": [prefix]}],
        "idPrefixes": [META, prefix],
        "catalogs": [{"type": "series", "id": META, "name": series["name"]}],
    })


def main():
    with ThreadPoolExecutor(8) as pool:
        tabs, overview, found = pool.map(sheet, ARCS), pool.submit(sheet, OVERVIEW), pool.submit(lists)
        anime = json.loads(get(f"https://v3-cinemeta.strem.io/meta/series/{CLOVER}.json"))["meta"]["videos"]
        anime = sorted((v for v in anime if v["season"] > 0), key=lambda v: (v["season"], v["episode"]))
        tabs, overview, found = list(tabs), overview.result(), found.result()
    media = measure_all([("Pixeldrain", name, size, f"https://pixeldrain.com/api/file/{i}") for _, i, name, size in found])

    files = {}
    for language, i, name, size in found:
        m = re.search(r"Episode (\d+(?:\.5)?)( Extended)?\b", name)
        if m:
            files.setdefault(m[1], []).append((bool(m[2]), language == "Dub", language, i, name, size))
        else:
            print(f"::warning::Not understood: {name}")

    # "After Pace episode 26 continue from episode 51 @ 11:00 in the original anime"
    go_on = re.search(r"continue from episode (\d+) @ ([\d:]+)", " ".join(c for row in overview for c in row))
    seasons, videos, planned, last = [], [], set(), 0

    def add(name, about, entries, arc=""):
        if entries:
            arc = re.sub(r"[^a-z]+", "_", re.sub("['’]", "", arc.lower())).strip("_")
            poster = f"{POSTERS}/seasons/{META}/{arc}.jpg?v=3" if arc in ARC_POSTERS else f"{ART}/poster/medium/{CLOVER}/img"
            seasons.append({"season": len(seasons) + 1, "name": name, "overview": about, "poster": poster})
            videos.extend({**v, "season": len(seasons), "episode": n} for n, v in enumerate(entries, 1))

    def original(n):
        """An episode of the series itself, with its own id, so that other addons have streams for it"""
        e = anime[n - 1]
        start = f"Start at {go_on[2]}: Black Clover Pace has the part before.\n" if go_on and n == int(go_on[1]) else ""
        return {"id": e["id"], "title": f"{n} - {e['name']}", "released": e["released"], "overview": start + (e.get("overview") or ""), **({"thumbnail": e["thumbnail"]} if e.get("thumbnail") else {})}

    for tab in tabs:
        arc, paced, rest = tab[0][0].strip(), [], set()
        for row in tab[1:]:
            number, title, chapters, episodes = (row + [""] * 6)[1].strip(), row[3].strip(), row[4].strip(), numbers(row[5])
            if not re.fullmatch(r"\d+(\.5)?", number):
                continue
            last = max([last, *episodes])
            if number not in files:
                rest.update(episodes)
                continue
            near = [anime[n - 1] for n in episodes if n <= len(anime)]
            vid = f"bc_{number.replace('.', '_').zfill(2)}"
            filler = chapters.upper() == "FILLER"
            facts = ["Filler, optional" if filler else f"Ch. {chapters}", f"Black Clover {row[5].strip()}", "Black Clover Pace"]
            text = "\n".join(dict.fromkeys(e["overview"].strip() for e in near if e.get("overview")))
            streams = []
            for extended, _, language, i, name, size in sorted(files[number]):
                speech = "🇬🇧 English dub" if language == "Dub" else "🇯🇵 Japanese, English subtitles in the picture"
                streams.append(detailed({
                    "name": f"Black Clover Pace\n{'Extended ' if extended else ''}{language}",
                    "description": f"{name}\n{speech}\n{size / 1e6:.0f} MB • Pixeldrain",
                    "url": f"https://pixeldrain.com/api/file/{i}?name={urllib.parse.quote(name)}",
                    "behaviorHints": {"notWebReady": True, "bingeGroup": f"black-clover-pace-{language}".lower(), "filename": name, "videoSize": size},
                }, media.get(f"Pixeldrain/{name}")))
            write(f"stream/series/{vid}.json", {"streams": streams})
            length = streams[0]["behaviorHints"].get("duration")
            paced.append({
                "id": vid,
                "title": f"{number} - {title}",
                "released": max((e["released"] for e in near), default="2017-10-03T00:00:00.000Z"),
                "overview": " • ".join(facts) + (f"\n{text}" if text else ""),
                "thumbnail": next((e["thumbnail"] for e in near if e.get("thumbnail")), f"{ART}/background/medium/{CLOVER}/img"),
                **({"runtime": f"{length // 60} min"} if length else {}),
            })
        rest = sorted(n for n in rest - planned if n <= len(anime))
        planned.update(rest)
        add(arc, "Black Clover Pace", paced, arc)
        add(f"{arc} (the series itself)", "Not edited yet: the original episodes without the filler, with streams from your other addons", [original(n) for n in rest], arc)
    add("Newer episodes (the series itself)", "After the arcs in the project's sheet, with streams from your other addons", [original(n) for n in range(last + 1, len(anime) + 1)])
    done = {v["id"] for v in videos}
    if missing := [n for n in files if f"bc_{n.replace('.', '_').zfill(2)}" not in done]:
        print(f"::warning::Not in the sheet: {', '.join(missing)}")

    publish({
        "id": META,
        "type": "series",
        "name": "Black Clover Pace",
        "genres": ["Animation", "Action", "Fantasy"],
        "poster": f"{POSTERS}/{META}.jpg?v=3",
        "background": f"{ART}/background/medium/{CLOVER}/img",
        "logo": f"{ART}/logo/medium/{CLOVER}/img",
        "description": "Black Clover without filler and padding, closer to the manga. Subbed or dubbed. Still being made: after its last episode, the original series goes on here without the filler. A fan edit.",
        "releaseInfo": "2017-",
        "links": [{"name": "The project's sheet", "category": "Links", "url": SHEET}],
        "seasons": seasons,
        "videos": videos,
    }, "bc_", {
        "id": "io.github.ang3lo-azevedo.black-clover-pace",
        "version": "1.0.0",
        "name": "Black Clover Pace",
        "description": "Black Clover without filler and padding, from the project's own Pixeldrain files. Unofficial.",
    })
    print(", ".join(f"{s['name']} {sum(v['season'] == s['season'] for v in videos)}" for s in seasons))
    print(f"{len(found)} files ({datetime.date.today()})")


if __name__ == "__main__":
    try:
        shutil.rmtree(OUT, ignore_errors=True)
        main()
    except (OSError, ValueError, KeyError, IndexError, StopIteration) as exc:
        sys.exit(f"::error::Black Clover Pace addon: {type(exc).__name__}: {exc}")
