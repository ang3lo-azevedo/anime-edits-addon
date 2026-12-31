#!/usr/bin/env python3
"""Berserk Kai as an addon for Stremio and AIOStreams, as plain files in dist/, with a watch guide.

Berserk Kai is a series with a season per part. The videos are the project's own files on Google Drive; the
chapters and descriptions are the ones of its episode guide. Runs daily
(.github/workflows/publish.yml), so replaced files show up on their own.

The watch guide is the 1997 series, whose streams come from other addons, and ARCHE's The Dark Age.

When anything it needs cannot be read it fails, and the site keeps what was last published.

Usage:  python3 -I build.py
"""
import datetime
import html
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
META, META_GUIDE = "berserkkai", "berserkguide"
DRIVE = "1HbTCGQhknpL1bBi0kPe1tu8wr4KBxmts"
BERSERK = "tt0318871"
ART = "https://images.metahub.space"
POSTERS = "https://raw.githubusercontent.com/ang3lo-azevedo/AIOStreams-config/main/anime-edits/posters"
ARC_POSTERS = {"the_golden_age_saga", "hundred_year_war_saga", "the_eclipse_saga"}
# ARCHE's fan-animated continuation of the 1997 series: YouTube id, title, date, minutes, description.
# YouTube only shows the second to adults who are signed in, so it opens in the browser.
CHANNEL = "https://www.youtube.com/@MonoChompU"
DARK_AGE = [
    ("mkTZrt7xgrU", "Pilot", "2024-04-20", 25, "After the Eclipse, the Black Swordsman travels alone. A priest and a girl offer him a place in their wagon for the night, but his brand draws the dead. With Puck, who is missing from the 1997 series."),
    ("8HaR-P_rbzU", "The Snake Baron", "2026-04-26", 28, "Guts comes to a town ruled by the Snake Baron, an Apostle: the manga's first chapter, told again closer to it than in the 1997 series.\nIt opens in your browser, as YouTube asks for an account to confirm your age."),
]
# Name, its first episode
PARTS = [("The Golden Age Saga", 1), ("Hundred Year War Saga", 10), ("The Eclipse Saga", 19)]
# Title, manga chapters, the 1997 episode to take the picture from, description
EPISODES = [
    ("The Black Swordsman", "0A", 1, "A lone warrior known as Guts hunts demons in a cruel world, marked by a mysterious brand that attracts evil. His brutal path reveals a man driven by vengeance and haunted by a dark past. In a world ruled by monsters, Guts shows he may be the most dangerous of them all."),
    ("The Brand", "0B", 4, "Guts' cursed mark draws powerful Apostles to him. As he fights through the night, hints of a deeper tragedy and a fallen comrade begin to surface. The darkness surrounding him is not just fate — it is something he carries within."),
    ("The Golden Age: Part 1 - Guts", "0I-0K", 3, "The story shifts to Guts' childhood — a life born from death, raised on the battlefield, and shaped by constant struggle. From mercenary camps to brutal training, we see how pain forged the warrior he would become."),
    ("The Golden Age: Part 2 - The Band of the Hawk", "0L-0N", 2, "Guts encounters Griffith and the Band of the Hawk. After a fierce duel, he is forced to join the mercenary group that will change his destiny. A new path opens, filled with glory, camaraderie, and unseen consequences."),
    ("The Golden Age: Part 3 - Griffith", "0N-0P", 5, "Griffith's ambition and charisma lead the Hawks to victory after victory, while his growing bond with Guts begins to reshape both their paths. Behind the charm lies a dream powerful enough to move kingdoms."),
    ("Nosferatu Zodd", "1-3", 6, "During a battlefield raid, Guts faces the immortal warrior Zodd and learns a terrifying prophecy about Griffith's future. For the first time, Guts glimpses a fate far beyond war and politics."),
    ("Sword Master", "4-7", 7, "After surviving Zodd, Guts and Griffith share a quiet but revealing conversation about dreams, purpose, and what it means to stand as equals. Their bond deepens, but so does the distance between their ambitions."),
    ("Assassin", "8-10", 9, "As the Hawks rise in status, Guts is sent on a secret assassination mission, revealing the darker side of Griffith's climb to power. Loyalty and morality begin to blur in the pursuit of a dream."),
    ("Precious Thing", "10-12", 10, "Guts overhears Griffith describe his idea of a \"true friend,\" a moment that deeply shakes him and plants the seed for a life-changing decision. For the first time, Guts begins to question the path he walks — and who he walks it for."),
    ("Departure to the Front", "13-15", 11, "The Band of the Hawk joins Midland's army in a decisive campaign to end the Hundred Years' War against Tudor. As they march toward the battlefield, Griffith's dream edges closer to reality, and the Hawks prepare for their greatest test yet."),
    ("Casca", "16-18", 12, "After Casca is wounded in battle, Guts rescues her and takes shelter in a cave. As she recovers, Casca reveals her past, her devotion to Griffith, and the struggles she faced as a woman in war. Their bond deepens in a moment of quiet vulnerability."),
    ("Ready to Die", "19-21", 13, "Stranded in enemy territory, Guts and Casca must survive an attack by Adon and his forces. Fighting side by side, they push beyond their limits. Trust grows between them as they escape certain death together."),
    ("Bonfire of Dreams", "21-23", 14, "Back at camp, the Hawks rest before their next battle. Around a quiet bonfire, Guts and Casca discuss dreams and purpose. Guts begins to question his path and what it truly means to follow Griffith."),
    ("Battle to Capture Doldrey", "23-26", 15, "Griffith leads the Band of the Hawk in a daring assault on the impenetrable fortress of Doldrey. Guts faces General Boscogn in a brutal clash as the fate of the war hangs in the balance."),
    ("Moments of Glory", "26-29", 17, "Victory at Doldrey brings the Hawks fame and recognition. Griffith rises in status, while Guts starts to feel the distance growing between them. Triumph masks the first cracks in their shared destiny."),
    ("Tombstone of Flames", "30-32", 18, "After the celebrations, Griffith quietly removes a political obstacle standing in his way. With Guts' help, he takes a step further into the dangerous game of ambition, where victory demands sacrifice."),
    ("Snowy Evening", "33-34", 19, "In the cold aftermath of victory, Guts reflects on Griffith's dream and his own place beside him. A quiet winter night becomes the turning point that pushes Guts toward a life-changing decision."),
    ("Morning of Departure", "34-39", None, "At dawn, Guts chooses to leave the Band of the Hawk to find his own path. His departure shakes Griffith deeply, setting in motion events that will change all of their fates forever."),
    ("Fighter", "37, 40-41, 48", None, "Guts spent a year away from the Band of the Hawk. Wandering alone, he challenges powerful warriors, searching for purpose and strength beyond Griffith's shadow. His journey shows the harsh path he chose to walk on his own."),
    ("Comrades in Arms", "42-45", 20, "Guts finally returns to the Band of the Hawk, only to find them struggling to survive. He joins the fight against overwhelming enemies and learns what has happened during his absence, setting the stage for an emotional reunion."),
    ("Wounds", "45-47", 21, "In the stillness of night, emotional and physical scars surface. Guts and Casca confront their past pain and unspoken feelings, finding comfort in one another as the weight of their struggles finally breaks through."),
    ("Infiltration of Wyndham", "49-55", 22, "With Princess Charlotte's help, Guts and the Band of the Hawk launch a desperate mission to rescue Griffith from the Tower of Rebirth. The reunion they find is far from what they hoped."),
    ("Requiem of the Wind", "70-72", 23, "Griffith is freed, but he is no longer the man he once was—broken in body and spirit. As hope fades, the wind carries the ashes of dreams that once burned brightly."),
    ("Eclipse", "72-79", 24, "Fate turns merciless as the Behelit activates. The Band of the Hawk is drawn into a nightmare beyond comprehension, where sacrifice and destiny collide."),
    ("Storm of Death", "79-88", 25, "Chaos and horror unfold as the Eclipse consumes everything. Bonds are shattered, and survival becomes nearly impossible in a world ruled by demons."),
    ("Vow of Retaliation", "89-95 (loosely)", None, "From the ashes of tragedy, Guts rises with only rage and vengeance to guide him. His journey as the Black Swordsman truly begins, forged by loss and unending struggle."),
]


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
        with urllib.request.urlopen(f"{SITE}/media/berserk.json", timeout=30) as r:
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


def arc_poster(arc, other):
    """The arc's own poster (AIOStreams-config/scripts/edit_posters.py), or else another"""
    name = re.sub(r"[^a-z0-9]+", "_", re.sub("['’]", "", arc.lower())).strip("_")
    return f"{POSTERS}/seasons/berserkkai/{name}.jpg?v=2" if name in ARC_POSTERS else other


def guide():
    """The 1997 series, with its own ids so that other addons have streams for it, then The Dark Age"""
    anime = json.loads(get(f"https://v3-cinemeta.strem.io/meta/series/{BERSERK}.json"))["meta"]["videos"]
    anime = sorted((v for v in anime if v["season"] == 1), key=lambda v: v["episode"])
    if len(anime) != 25:
        raise ValueError(f"the 1997 series has {len(anime)} episodes")
    videos = [{
        "id": v["id"],
        "title": v["name"],
        "season": 1,
        "episode": n,
        "released": v["released"],
        "overview": v.get("overview") or "",
        "thumbnail": v.get("thumbnail") or f"{ART}/background/medium/{BERSERK}/img",
    } for n, v in enumerate(anime, 1)]
    for n, (video, title, date, minutes, text) in enumerate(DARK_AGE, 1):
        about = f"Berserk - The Dark Age | Episode {n} - {title}\n🇬🇧 English"
        note = "asks you to sign in to confirm your age" if n == 2 else "if it does not play here"
        streams = [{"name": "The Dark Age\nOpen in browser", "description": f"{about}\n{minutes} min • Opens on YouTube, {'which ' if n == 2 else ''}{note}", "externalUrl": f"https://www.youtube.com/watch?v={video}"}]
        if n == 1:
            streams.insert(0, {"name": "The Dark Age\n720p", "description": f"{about}\n{minutes} min • YouTube", "ytId": video, "behaviorHints": {"bingeGroup": "berserk-dark-age", "filename": "Berserk The Dark Age - 01 - Pilot [720p].mp4"}})
        write(f"stream/series/bk_dark_age_{n}.json", {"streams": streams})
        videos.append({
            "id": f"bk_dark_age_{n}",
            "title": f"{n} - {title}",
            "season": 2,
            "episode": n,
            "released": f"{date}T00:00:00.000Z",
            "overview": f"Berserk: The Dark Age, by ARCHE\n{text}",
            "thumbnail": f"https://i.ytimg.com/vi/{video}/hqdefault.jpg",
            "runtime": f"{minutes} min",
        })
    return {
        "id": META_GUIDE,
        "type": "series",
        "name": "Berserk Watch Guide",
        "genres": ["Animation", "Action", "Fantasy", "Horror"],
        "poster": f"{POSTERS}/{META_GUIDE}.jpg?v=2",
        "background": f"{ART}/background/medium/{BERSERK}/img",
        "logo": f"{ART}/logo/medium/{BERSERK}/img",
        "description": "The 1997 series, with streams from your other addons, then The Dark Age, ARCHE's fan-animated continuation of it, with two episodes so far. For one edit closer to the manga instead, in English, see Berserk Kai.",
        "releaseInfo": "1997-",
        "links": [{"name": "ARCHE on YouTube", "category": "Links", "url": CHANNEL}],
        "seasons": [
            {"season": 1, "name": "Berserk (1997)", "overview": "The Black Swordsman, then the Golden Age up to the Eclipse. With streams from your other addons.", "poster": f"{ART}/poster/medium/{BERSERK}/img"},
            {"season": 2, "name": "The Dark Age", "overview": "A fan animation by ARCHE, in the style of the 1997 series. Not finished.", "poster": f"{POSTERS}/seasons/berserkguide/the_dark_age.jpg?v=2"},
        ],
        "videos": videos,
    }


def main():
    with ThreadPoolExecutor(8) as pool:
        files = drive(DRIVE, pool)
        sizes = list(pool.map(lambda f: size_of(f[0]), files))
    media = measure_all([("Google Drive", name, size, drive_url(i)) for (i, name), size in zip(files, sizes) if size != 0])

    streams = {}
    for (i, name), size in zip(files, sizes):
        m = re.match(r"Episode (\d+)\b", name)
        if not m or not 1 <= int(m[1]) <= len(EPISODES):
            print(f"::warning::Not understood: {name}")
            continue
        found = media.get(f"Google Drive/{name}")
        # Google does not always tell the size
        size = size or found and found[0]
        shown = f"[Berserk Kai] {name}"
        streams.setdefault(int(m[1]), []).append(detailed({
            "name": "Berserk Kai\nDub",
            "description": f"{shown}\n🇬🇧 English dub, English subtitles in the picture\n" + (f"{size / 1e6:.0f} MB • " if size else "") + "Google Drive",
            "url": drive_url(i, shown),
            "behaviorHints": {"notWebReady": True, "bingeGroup": "berserk-kai", "filename": shown, **({"videoSize": size} if size else {})},
        }, found))

    videos, seasons = [], [{"season": s, "name": name, "poster": arc_poster(name, f"{ART}/poster/medium/{BERSERK}/img")} for s, (name, _) in enumerate(PARTS, 1)]
    for n, (title, chapters, picture, text) in enumerate(EPISODES, 1):
        if n not in streams:
            raise ValueError(f"no file for episode {n}")
        season = sum(n >= first for _, first in PARTS)
        length = streams[n][0]["behaviorHints"].get("duration")
        write(f"stream/series/bk_{n:02}.json", {"streams": streams[n]})
        videos.append({
            "id": f"bk_{n:02}",
            "title": f"{n:02} - {title}",
            "season": season,
            "episode": n - PARTS[season - 1][1] + 1,
            "released": "2025-07-15T00:00:00.000Z",
            "overview": f"Ch. {chapters} • Berserk Kai\n{text}",
            "thumbnail": f"https://episodes.metahub.space/{BERSERK}/1/{picture}/w780.jpg" if picture else f"{ART}/background/medium/{BERSERK}/img",
            **({"runtime": f"{length // 60} min"} if length else {}),
        })

    publish([guide(), {
        "id": META,
        "type": "series",
        "name": "Berserk Kai",
        "genres": ["Animation", "Action", "Fantasy", "Horror"],
        "poster": f"{POSTERS}/{META}.jpg?v=2",
        "background": f"{ART}/background/medium/{BERSERK}/img",
        "logo": f"{ART}/logo/medium/{BERSERK}/img",
        "description": "Berserk closer to the manga, in 26 episodes: the 1997 series, the Golden Age films, the 2016 series, the Memorial Edition and fan animations put together, from the Black Swordsman to the Eclipse. In English, with English subtitles in the picture. A fan edit.",
        "releaseInfo": "2025",
        "links": [{"name": "The project's folder", "category": "Links", "url": f"https://drive.google.com/drive/folders/{DRIVE}"}],
        "seasons": seasons,
        "videos": videos,
    }], "bk_", {
        "id": "io.github.ang3lo-azevedo.berserk-kai",
        "version": "1.1.0",
        "name": "Berserk Kai",
        "description": "Berserk closer to the manga, from the project's own Google Drive files, and a watch guide with the 1997 series and The Dark Age. Unofficial.",
    })
    print(f"{len(videos)} episodes, {len(files)} files, {sizes.count(None)} limited by Google now, {sizes.count(0)} not downloadable ({datetime.date.today()})")


if __name__ == "__main__":
    try:
        shutil.rmtree(OUT, ignore_errors=True)
        main()
    except (OSError, ValueError, KeyError, IndexError, StopIteration) as exc:
        sys.exit(f"::error::Berserk Kai addon: {type(exc).__name__}: {exc}")
