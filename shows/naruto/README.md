# Naruto

Three Naruto fan edits, with four catalogs:

- **Naruto Watch Guide**: the edits in the order of the [watch guide](https://pastebin.com/Aki5DF13),
  with *The Last* and Boruto episode 39 in their places. Boruto Kai, the guide's dubbed choice for
  Boruto, is not included.
- [NaruCannon Recut](https://docs.google.com/spreadsheets/d/1_oOiH5PpxXkjzI5hr3Y1me1jP8tzgiuenajIH6cjs_E):
  all of Naruto and Shippuden without filler, recaps or long flashbacks, in 242 regular-length
  episodes, with a season per arc.
- [Naruto Resealed](https://nyaa.si/view/1744027): the first arc, Land of Waves, in 12 episodes.
- [BoruCut](https://sites.google.com/view/borucut/borucut): Boruto with only what is in the manga, in
  Japanese with English subtitles in the picture. Episodes 18, 19 and 21 of 22 are
  missing in its links.

It is unofficial and hosts no videos. NaruCannon Recut plays from the project's own Google Drive and
Pixeldrain files, so no debrid service is needed; both limit how much can be played for free.
Its AV1 encodes are also there as torrents. BoruCut plays from its own Pixeldrain files. Naruto Resealed and *The Last* are only
torrents. Streams for Boruto episode 39 come from your other addons.

- Each NaruCannon Recut episode has a subbed version (English subtitles in the picture) and an
  English dub, in original quality, a smaller AV1 encode and a smaller Pixeldrain copy. Extended
  versions are listed on the same episode.
- Naruto up to Sasuke Retrieval Mission, and Shippuden up to part of Pain's Assault, are 480p in the
  source.

To play the torrents through a debrid service, see the [main page](../../README.md).

## How it works

`build.py` lists the Drive and Pixeldrain folders, reads the project's sheet and writes its part of the addon
as plain files, which GitHub Actions publishes every day. New episodes and versions need nothing.
NaruCannon Recut's torrents are anonymous uploads, so only files with the same name and size as the
project's own on Drive are used.
If something cannot be read, the last good version stays. Files whose owner does not allow
downloads are left out.

Titles and exact episode numbers come from the sheet where it has them. Elsewhere the thumbnails
are only roughly those of the episode, spread over the arc.

```bash
python3 -I build.py   # writes dist/
```
