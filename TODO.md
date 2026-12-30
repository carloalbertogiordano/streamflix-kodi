# To do

What is planned, in order. Move finished features to the list in the [README](README.md) and delete them here.

## Features

- [ ] Search page with results that appear while typing, and the latest searches to pick again.
- [ ] Typing from the phone, voice included: Kore already opens its own text box when Kodi asks for text. Check it with the search,
  explain it in the README, and keep it reachable from the new search page.

## To check

- [ ] Playback in the providers that only have recent titles. The film ones with a public-domain title play it: AnyMovie, SFlix,
  StreamingCommunity (IT, EN), TMDB (IT, EN, DE), FrenchStream, Kinoking.

## Known limits

- Video servers that need a browser are left out: a browser does not fit in 2 GB of memory.
- Linux x86-64 only.
- Kodi 20's player can die while it opens a video, without a word in the log (seen once, between two episodes, while loading subtitles).
  The cause is not known; the add-on notices after 40 seconds, restarts Kodi and plays the video again.
- GitHub turns off the daily check for new StreamFlix Desktop releases after 60 days without a commit here. It has to be turned on
  again from the Actions tab.
- Most providers have one video server only, so there is no choice of server: another provider is the alternative.
- Intro times are reported by volunteers: few Italian series, and they can be wrong for a different cut of the episode.
