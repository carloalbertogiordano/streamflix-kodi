# To do

What is planned, in order. Move finished features to the list in the [README](README.md) and delete them here.

## Ready, to be tried in Kodi and released

- [ ] **Skip intro** (0.5.0): the button, the "always" setting and the jump, during a real episode.
- [ ] **Videos that break off** (0.5.0): missing pieces are asked for again, and a stream that ends too early is resumed from the
  same position. Seen once with a real episode, cause unknown.

## Features

- [ ] **Global search**: search all the providers of the current provider's language at once, like StreamFlix does.
  One row per provider, shown as soon as it answers; those with results come first, those that fail do not stop the others.
  Live TV providers are searched only from another live TV provider. Opening a result must use the provider it came from,
  also for favorites and history. Watch the memory with many providers at once on a 2 GB device.
- [ ] **Choose the video server** by hand, for when the automatic one works badly.
- [ ] **Browse by genre.** The backend already supports it.
- [ ] **More than the first page** of search results and filmographies.

## Maybe later

- [ ] Subtitles from SubDL, with a personal key.
- [ ] Parental control with a PIN.
- [ ] Backup and restore from the add-on. Today it is a folder to copy by hand.
- [ ] Color themes.

## To check

- [ ] Automatic next episode with a real series.
- [ ] Audio language and subtitles kept in the next episode.
- [ ] Providers in other languages, up to playback.
- [ ] Installing from scratch by following the README.
- [ ] The automatic update when StreamFlix Desktop has a new release.

## Known limits

- Video servers that need a browser are left out: a browser does not fit in 2 GB of memory.
- Linux x86-64 only.
- Intro times are reported by volunteers: few Italian series, and they can be wrong for a different cut of the episode.
