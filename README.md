# Anime Edits addon

A Stremio and AIOStreams addon for anime without filler: fan edits, and guides that put them in
order with the films, specials and original series.

```
https://one-pace-guide.nos4a2.workers.dev/edits/manifest.json
```

| Anime | Watch guide | Edits |
| --- | :---: | --- |
| [Naruto](shows/naruto) | ✅ | Naruto Resealed, NaruCannon Recut, BoruCut |
| [Bleach](shows/bleach) | ✅ | Concentrated Bleach, Hollowed Bleach |
| [Dragon Ball](shows/dragon-ball) | ✅ | Dragon Ball Recut, Dragon Ball Z Recut, Dragon Ball Kai Z-Cut |
| [Black Clover](shows/black-clover) | | Black Clover Pace |
| [Berserk](shows/berserk) | ✅ | Berserk Kai |
| [Yu Yu Hakusho](shows/recuts) | | Yu Yu Hakusho Pace |
| [Undead Unluck](shows/recuts) | | Unpad Undead Unluck |
| [Fist of the North Star](shows/recuts) | | Fist of the North Star Recut |

They are all in one Discover row, Anime Edits, with each anime in its dropdown, and can be searched.
The row also lists One Piece's edits, whose pages and streams come from their own addons: the
[One Pace Viewing Guide](https://github.com/ang3lo-azevedo/one-pace-viewing-guide),
[Fun Pace](https://github.com/ang3lo-azevedo/fun-pace-addon) and the One Pace ones.

It is unofficial and hosts no videos. Most episodes play from the projects' own Google Drive and
Pixeldrain files, so no debrid service is needed; both limit how much can be played for free. Some
are only torrents, and episodes of the original series need your other addons.

## Torrents through a debrid service

Add this link to [StremThru Wrap](https://github.com/MunifTanjim/stremthru) with your service. It has
only the torrents. AIOStreams' own Service Wrap does not work here: it plays the biggest file of the
torrent for every episode.

```
https://ang3lo-azevedo.github.io/anime-edits-addon/torrents/manifest.json
```

## How it works

Each folder in `shows/` reads its projects' folders and sheets, and `build.py` puts them together as
plain files, with the row in `row.py`. GitHub Actions publishes them every day, so new episodes and
versions need nothing. A show that cannot be read keeps its last good version and doesn't hold back
the others.

Plain files can't answer searches, so the link above goes through a
[Cloudflare worker](https://github.com/ang3lo-azevedo/one-pace-viewing-guide/blob/main/worker/edits.ts),
which adds the search and passes on the rest. The same addon without search is at
`https://ang3lo-azevedo.github.io/anime-edits-addon/manifest.json`.

```bash
python3 -I build.py   # writes dist/
```
