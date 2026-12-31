# Dragon Ball

Three Dragon Ball fan edits without filler, with four catalogs:

- **Dragon Ball Watch Guide**: the whole story in the order of the
  [Dragon Ball Watch Guide](https://docs.google.com/presentation/d/1MA7D7__nBUQACGhTJuYrzKK4b6B_Y_R07n2BeoGVy7U):
  Dragon Ball Recut, Dragon Ball Z Recut with the two TV specials, *Battle of Gods* and
  *Resurrection F*, Super from episode 28, Daima, *Broly* and *Super Hero*.
- [Dragon Ball Recut](https://nyaa.si/view/1259391) by WhereIsTheMilkman: the first series, in
  Japanese and English, 82 episodes.
- [Dragon Ball Z Recut](https://linktr.ee/dbzrecut) by Team Kienzan: 128 episodes and 5 optional
  ones with the best of the filler, in Japanese with English subtitles.
- [Dragon Ball Kai Z-Cut](https://archive.org/details/dragon-ball-kai-z-cut_ATOMIC_Kai) by
  ATOMIC_Kai: 167 episodes, for those who prefer the English dub.

It is unofficial and hosts no videos. Dragon Ball Recut also plays from the Internet Archive and
Dragon Ball Z Recut from Pixeldrain, without a debrid service. Kai Z-Cut, the specials and the films
are only torrents. Streams for Super and Daima come from your other addons.

To play the torrents through a debrid service, see the [main page](../../README.md).

## How it works

`build.py` finds the newest version of each project by its own uploader and writes its part of the addon as
plain files, which GitHub Actions publishes every day. New versions need nothing, except for the TV
specials and films, which are fixed releases. If something cannot be read, the last good version
stays. Alternative versions of episodes are left out.

```bash
python3 -I build.py   # writes dist/
```
