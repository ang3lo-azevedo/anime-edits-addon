#!/usr/bin/env python3
"""Put the shows in shows/ together as one addon, in dist/.

Each show is built by its own shows/<show>/build.py, into its own dist/. When one could not be
built, the version of it that is online now is used, so it does not hold back the others.

    python3 -I build.py          build every show and put them together
    python3 -I build.py --merge  only put together what is already built (GitHub Actions builds them apart)
"""

import json
import shutil
import subprocess
import sys
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import row  # noqa: E402

OUT = ROOT / "dist"
SITE = "https://ang3lo-azevedo.github.io/anime-edits-addon"
SHOWS = ("naruto", "bleach", "dragon-ball", "black-clover", "berserk", "recuts")
MANIFEST = {
    "id": "io.github.ang3lo-azevedo.anime-edits",
    "version": "2.0.0",
    "name": "Anime Edits",
    "description": "Fan edits of anime without filler, and watch guides: Naruto, Bleach, Dragon Ball, Black Clover, Berserk, "
    "Yu Yu Hakusho, Undead Unluck and Fist of the North Star. Lists One Piece's too, which need their own addons. Unofficial.",
    "logo": "https://images.metahub.space/logo/medium/tt0409591/img",
}


def online(path):
    with urllib.request.urlopen(f"{SITE}/{path}", timeout=60) as r:
        return json.load(r)


def built(show):
    """{path: content} of what the show's build wrote; None when it failed"""
    folder = ROOT / "shows" / show / "dist"
    if not (folder / "manifest.json").exists():
        return None
    return {str(f.relative_to(folder)): json.loads(f.read_text("utf-8")) for f in sorted(folder.rglob("*.json"))}


def files_of(show):
    files = built(show)
    if files is None:
        print(f"::warning::{show} was not built, so what is online now stays")
        files = online(f"shows/{show}.json")
    return files


def write(path, content):
    file = OUT / path
    if file.exists():
        raise ValueError(f"two shows have {path}")
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(json.dumps(content, ensure_ascii=False, separators=(",", ":")), "utf-8")


def prefixes(manifest, resource):
    return [p for r in manifest["resources"] if isinstance(r, dict) and r["name"] == resource for p in r["idPrefixes"]]


def row_catalogs():
    try:
        return row.catalogs()
    except OSError as e:
        print(f"::warning::the films could not be read ({e}), so the row online now stays")
        return {tuple(key.split("/")): rows for key, rows in online("row.json").items()}


def merge():
    shutil.rmtree(OUT, ignore_errors=True)
    manifests, torrents = [], []
    for show in SHOWS:
        files = files_of(show)
        write(f"shows/{show}.json", files)
        for path, content in files.items():
            if path == "manifest.json":
                manifests.append(content)
            elif path == "torrents/manifest.json":
                torrents.append(content)
            elif path == "media.json":
                write(f"media/{show}.json", content)
            elif not path.startswith("catalog/"):  # the row lists them all
                write(path, content)

    rows = row_catalogs()
    write("row.json", {"/".join(key): value for key, value in rows.items()})
    for (kind, key), entries in rows.items():
        write(f"catalog/{kind}/{key}.json", {"metas": next(iter(entries.values()))})
        for name, metas in entries.items():
            write(f"catalog/{kind}/{key}/genre={name}.json", {"metas": metas})

    metas = [p for m in manifests for p in prefixes(m, "meta")]
    streams = [p for m in manifests for p in prefixes(m, "stream")]
    listed = {meta["id"] for meta in rows["anime", "anime_edits"]["All"]}
    for meta in metas:
        if not (OUT / f"meta/series/{meta}.json").exists() or meta not in listed:
            raise ValueError(f"{meta} has no page or is not in the row")
    write("manifest.json", {
        **MANIFEST,
        "types": ["anime", "series", "movie"],
        "resources": [
            "catalog",
            {"name": "meta", "types": ["series"], "idPrefixes": metas},
            {"name": "stream", "types": ["series"], "idPrefixes": streams},
        ],
        "idPrefixes": metas + streams,
        "catalogs": [
            {"type": kind, "id": key, "name": "Anime Edits", "extra": [{"name": "genre", "options": [*entries], "isRequired": True}]}
            for (kind, key), entries in rows.items()
        ],
    })  # fmt: skip
    wrapped = [p for m in torrents for p in prefixes(m, "stream")]
    write("torrents/manifest.json", {
        **MANIFEST,
        "id": MANIFEST["id"] + ".torrents",
        "name": "Anime Edits torrents",
        "description": "Only the torrents of the Anime Edits addon, to play them through a debrid service.",
        "types": ["series"],
        "resources": [{"name": "stream", "types": ["series"], "idPrefixes": wrapped}],
        "idPrefixes": wrapped,
        "catalogs": [],
    })  # fmt: skip
    shutil.copy(ROOT / "index.html", OUT / "index.html")
    print(f"{len(metas)} edits and guides, {len(list(OUT.glob('stream/series/*')))} episodes with streams, {len(list(OUT.glob('torrents/stream/series/*')))} with torrents")


def build(show):
    shutil.rmtree(ROOT / "shows" / show / "dist", ignore_errors=True)
    done = subprocess.run([sys.executable, "-I", ROOT / "shows" / show / "build.py"], capture_output=True, text=True)
    print(f"== {show}\n{done.stdout}{done.stderr if done.returncode else ''}", flush=True)
    return done.returncode


def main():
    failed = 0
    if "--merge" not in sys.argv:
        with ThreadPoolExecutor(len(SHOWS)) as pool:
            failed = any(list(pool.map(build, SHOWS)))
    merge()
    if failed:
        sys.exit("a show could not be built")


if __name__ == "__main__":
    main()
