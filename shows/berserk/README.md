# Berserk

[Berserk Kai](https://drive.google.com/drive/folders/1HbTCGQhknpL1bBi0kPe1tu8wr4KBxmts), a fan edit
that puts the 1997 series, the Golden Age films, the 2016 series, the Memorial Edition and fan
animations together, closer to the manga. It is complete, with 26 episodes.

It is unofficial and hosts no videos. Episodes play from the project's own Google Drive files, so no
debrid service is needed; Google limits how much a file can be played in a day. They are in English,
with English subtitles in the picture.

It also has a **Berserk Watch Guide**: the 1997 series, with streams from your other addons, then
[The Dark Age](https://www.youtube.com/@MonoChompU), ARCHE's fan-animated continuation of it. Its
first episode plays from YouTube. The second opens in your browser, as
YouTube asks you to sign in to confirm your age.

## How it works

`build.py` lists the Drive folder and writes the addon as plain files, which GitHub Actions publishes
every day. The chapters and descriptions are the ones of the project's episode guide. If something
cannot be read, the last good version stays.

```bash
python3 -I build.py   # writes dist/
```
