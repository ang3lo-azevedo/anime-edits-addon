# Black Clover

[Black Clover Pace](https://docs.google.com/spreadsheets/d/1e7wgCg3vmj5NYSpe0zU7IINaTPAw898aahlGJAmCI28),
a fan edit of Black Clover without filler and padding, still being made.

It is unofficial and hosts no videos. Episodes play from the project's own Pixeldrain files, so no
debrid service is needed; Pixeldrain limits how much can be played for free.

- Every episode is there subbed (in the picture) and dubbed. The two filler ones are marked optional.
- After the edit's last episode, the original series goes on without the filler, following the
  episodes the project plans to use. Streams for those come from your other addons.

## How it works

`build.py` reads the project's sheet and the Pixeldrain lists it links to, and writes its part of the addon as
plain files, which GitHub Actions publishes every day. New episodes take the originals' place on
their own. If something cannot be read, the last good version stays.

```bash
python3 -I build.py   # writes dist/
```
