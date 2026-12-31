# Yu Yu Hakusho, Undead Unluck and Fist of the North Star

Fan edits of three anime, with a catalog each:

- [Yu Yu Hakusho Pace](https://docs.google.com/spreadsheets/d/11m6y0ykpXkUkm4uqsGKKsxlafZnB1fcOfascTybTH7w):
  the whole series without filler and padding, closer to the manga, in 57 episodes and the three
  OVAs. English dub only. Extended versions are listed on the same episode.
- [Unpad Undead Unluck](https://docs.google.com/spreadsheets/d/1NvgtkGzIkz4qdAvWDgk8V8yZYGs4savoX2RFn9HrUk4):
  the whole first season in 24 episodes, subbed or dubbed.
- [Fist of the North Star Recut](https://nyaa.si/view/1594484): the first series, 109 episodes, in 76,
  in Japanese with English subtitles.

It is unofficial and hosts no videos. The first two play from the projects' own Google Drive and
Pixeldrain files, so no debrid service is needed; both limit how much can be played for free. Fist of
the North Star Recut is only a torrent.

To play the torrents through a debrid service, see the [main page](../../README.md).

## How it works

`build.py` lists the folders, reads the projects' sheets and writes the addon as plain files, which
GitHub Actions publishes every day. New versions need nothing. If something cannot be read, the last
good version stays.

```bash
python3 -I build.py   # writes dist/
```
