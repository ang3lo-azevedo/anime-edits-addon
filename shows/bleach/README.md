# Bleach

Two Bleach fan edits without filler, with three catalogs:

- **Bleach Watch Guide**: both edits in the order of the
  [Bleach Watch Guide](https://docs.google.com/presentation/d/1Tkt-5lpdhNevAMtIy-S4uQ9NsskNZLzZ483JInqMTr8),
  with the two specials in their places and Thousand-Year Blood War at the end.
- [Concentrated Bleach](https://docs.google.com/spreadsheets/d/1bz-Ye4yAXmX31K_abAV7kNUq3lwOBg6aiOxAHaFDRl8)
  by Gabby: from the start to the Arrancar arc, still being made.
- [Hollowed Bleach](https://docs.google.com/spreadsheets/d/1-ipC6DpZw4GlmMnUw4fOsIWXCbK0s0St2vbsMPr6WfI)
  by Knight: the Arrancar and Lost Agent arcs, specials and alternate versions (EX).

It is unofficial and hosts no videos. Episodes play from the projects' own Google Drive and
Pixeldrain files, so no debrid service is needed; both limit how much can be played for free.
Streams for Thousand-Year Blood War come from your other addons.

- Dual audio versions, with subtitles that can be turned off, are on Google Drive. The Pixeldrain
  ones are either subbed (in the picture) or dubbed.
- Hollowed Bleach 1-19 and 27-50 have no dual audio version.

## How it works

`build.py` lists the Drive and Pixeldrain folders, reads the projects' sheets and writes its part of the addon as
plain files, which GitHub Actions publishes every day. New episodes and versions need nothing: the
guide takes Hollowed Bleach from the chapter where Concentrated Bleach stops. If something cannot be
read, the last good version stays.

```bash
python3 -I build.py   # writes dist/
```
