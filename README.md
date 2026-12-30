# StreamFlix for Kodi

[StreamFlix](https://git.gay/streamflix-reborn2/streamflix)'s TV interface and providers, inside Kodi.

It remembers your provider, what you were watching and your favorites, and it updates itself when a new
[StreamFlix Desktop](https://github.com/MyLuxy/streamflix-desktop) release comes out.

- [Features](#features)
- [Requirements](#requirements)
- [Install](#install)
- [How to use it](#how-to-use-it)
- [Settings](#settings)
- [Updates](#updates)
- [Troubleshooting](#troubleshooting)
- [Your data](#your-data)
- [Translations](#translations)
- [Development](#development)
- [License](#license)

This add-on hosts no videos. It shows what third-party sites offer: check that you are allowed to watch it where you live.

## Features

- Home page with featured titles, Continue watching, Recently watched and favorites
- Movies, TV series, genres, search, cast and filmographies, trailers
- Resume where you stopped, with progress bars and watched marks
- Mark a series as watched up to an episode, earlier seasons included
- Next episode played automatically, or whenever you want by pausing
- A minute of video kept ready. After an outage it goes on from the same point, in a lower quality if the connection is too slow
- Search in one provider, or in all those of the same language at once
- Intros of TV series skipped with a button or always, where [TheIntroDB](https://theintrodb.org) knows them
- Profiles, each with its own provider, history and favorites, and a PIN if you like
- Audio tracks and subtitles chosen from Kodi's normal player menus, and remembered for each show
- Three skins: Classic, Cinema with wide pictures, and Light for devices with little memory
- Color themes, also [your own](THEMES.md), and a backup of everything in one file
- DNS over HTTPS, and a way to change a provider's address when its site moves

The interface follows Kodi's language: Italian if Kodi is in Italian, English otherwise.
[Translations](#translations) are welcome.

## Requirements

| | |
|---|---|
| Kodi | 20 or later |
| System | 64-bit x86 Linux with `setpriv` (part of `util-linux`, present on common distributions) |
| Memory | 2 GB is enough: the bundled backend uses 150 to 250 MB |
| Trailers | the YouTube add-on, already set up |

Tested on Ubuntu 24.04 with Kodi 20.5, installed with `apt`, on a ZimaBoard with 2 GB of memory.
Kodi from Flatpak or Snap has not been tested. Windows, Android, ARM boards such as the Raspberry Pi, and LibreELEC
are not supported. Java is not needed.

## Install

Installing from the repository, rather than from the add-on's own zip, is what makes automatic updates work.

### 1. Allow unknown sources

Settings (gear icon) > **System** > **Add-ons**: turn on **Unknown sources** and confirm
the warning.

### 2. Add the download page to Kodi

1. Settings > **File manager** > **Add source**.
2. Select `<None>`, type this address and confirm:

       https://carloalbertogiordano.github.io/streamflix-kodi/

3. Name it `streamflix` and select **OK**.

Without a keyboard, you can instead download `repository.streamflix-1.0.0.zip` from the
[latest release](https://github.com/carloalbertogiordano/streamflix-kodi/releases/latest) on a computer and copy it to the device, for example with a USB stick.

### 3. Install the repository

1. Settings > **Add-ons** > **Install from zip file**.
2. Open `streamflix`, or the folder you copied the file to, and select `repository.streamflix-1.0.0.zip`.
3. Wait for the notification that says it is installed.

### 4. Install StreamFlix

1. In the same menu: **Install from repository** > **StreamFlix Repository** >
   **Video add-ons** > **StreamFlix** > **Install**.
2. It is about 36 MB, so give it a minute.

### 5. Open it

From Kodi's home page: **Add-ons** > **Video add-ons** > **StreamFlix**. Choose a provider: those in your language come first.
The first start can take a few seconds more, while the backend boots.

## How to use it

Everything works with a remote control, a keyboard or the Kore app.

| Key | What it does |
|---|---|
| Arrows | Move. Left from the first column opens the sidebar |
| OK | Open, or play |
| Menu, or `C` on a keyboard | Options for the selected title |
| Back | Previous page. From the sidebar, it closes StreamFlix |

### Sidebar

From top to bottom: profile, provider, Search, Home, Movies, TV series, Genres, Favorites, Settings.

### Search

After typing, choose whether to search only the current provider or all those in its language. Each provider gets a row as
soon as it answers. Opening a title switches to its provider.

If a video works badly, open the options of its title and choose **Search in the other providers**. Each provider has its own
history, so there the title starts from the beginning.

### Continue watching

Stop a video whenever you like: after 20 seconds it appears under Continue watching, and starts again from there.
A video counts as watched after 90%. When an episode is finished, the next one takes its place.

To take something off the row, select it, open the options and choose **Remove from Continue watching**.
What you already watched stays marked.

### Mark as watched

Open a series, then a season, select an episode and open the options:

- **Mark as watched**: only this episode
- **Mark as watched up to here**: this one and all those before it, in every earlier season too

On an episode already watched, the same entries remove the marks.

### Next episode

A box offers the next episode when the credits start, if TheIntroDB knows when, or in the last 30 seconds. **Play now** plays it
at once, **Hide** hides the box. If you do nothing, it starts 3 seconds before the end, so scenes after the credits are not lost. Hiding the box does not cancel this: to stop it, turn off
automatic playback in the settings.

To go to the next episode at any other time, pause: the same box appears, with **Resume** already selected.

### Favorites

Add a title with the button on its page, or from the options. In Favorites, the options also offer:

- **Sort favorites**: by hand, latest first, or by title
- **Rearrange favorite**: move the title with left and right, then press OK
- **Swap movies and series**: which of the two rows comes first

### Profiles

Select the colored square at the top of the sidebar. **Add profile** creates a profile. To rename it, change its color or
delete it, select it and open the options. Deleting a profile also deletes its history and favorites.
A profile can be locked with a PIN from its options. The PIN is asked when you enter it, also after a restart, and before changing or
deleting it. It keeps family members out, not someone who can read the files of the device: if you forget it, delete the `pin` entry
from `profiles.json`.

### Audio and subtitles

While a video plays, open Kodi's player menu and use the audio and subtitle settings. Kore can change them too.
What you choose for a movie or a series is kept for the next times and the next episodes.

If the subtitles you need are missing, Kodi can look for them elsewhere. For [SubDL](https://subdl.com):

1. In Kodi, install **SubDL** from the official repository: Add-ons, Install from repository, Subtitles.
2. Create a free key at <https://subdl.com/panel/api> and write it in that add-on's settings.
3. While a video plays, open the subtitle settings and choose **Download subtitle**.

Fast forward and rewind jump 10 seconds at each press, because these streams cannot play at another speed.

## Settings

Open Settings, the last entry of the sidebar.

| Entry | What it does |
|---|---|
| Play the next episode automatically, Seconds before the end to switch | Whether the next episode starts by itself, and how early |
| Skip intro | Never, with a button, or always. "Never" also turns off the box at the credits |
| Show Recently watched in the home page | That row, without what is already under Continue watching |
| Skin | Classic, Cinema (the selected title fills the top of the page, with wide pictures below) or Light (no backgrounds and no animations). One per profile |
| Color theme | The ten color themes of StreamFlix, or one [from a file](THEMES.md). One per profile |
| Clear Recently watched history | Empties that row for the current profile and provider |
| DNS over HTTPS (DoH) | Which server finds the providers' addresses. Cloudflare by default |
| Save a backup, Restore a backup | One zip file with profiles, history, favorites, installed themes and settings, on a disk or a network folder. Restoring replaces what is there. It also holds your TMDb key, so do not share it |
| Custom TMDb API key | Your own TMDb key, instead of the built-in one |
| Provider address | The address of the current provider |

If a DNS server does not answer, it is refused and the previous one stays. **System DNS** uses your network's DNS, which may
block some providers. DNS, TMDb key and addresses apply to all profiles.

## Updates

Kodi checks for updates by itself and installs them, as long as Settings > **System** > **Add-ons** > **Updates** is set to
install automatically, which is the default. Your history and favorites are kept.

Installing an update stops the video that is playing. If the device stays on, StreamFlix has Kodi check at six in the morning, when nothing is
playing, so this should not happen in the evening.

To check right away: Settings > **Add-ons** > **Install from repository**, select **StreamFlix Repository**, open the options
and choose **Check for updates**.

If you installed StreamFlix from its own zip, Kodi does not update it. Uninstall it, keep the data when Kodi asks, then
follow the [installation](#install) from step 3.

## Troubleshooting

**"Backend not reachable".** The backend is still starting, or could not start. Wait half a minute and try again. Then check that
`setpriv --version` works in a terminal, and that the system is 64-bit x86 (`uname -m` prints `x86_64`).

**A provider is empty or shows errors.** Try another one, to see whether the problem is that site. If only one fails, its site may
be down or may have moved: open it in a browser, and if the address is new, enter it as the provider address in Settings.
If they all fail, try another DNS server.

**"No server available".** None of the servers of that title works right now. Some need a full web browser to be opened, and
this version leaves it out because it does not fit in 2 GB of memory.

**The trailer does not start.** Open the YouTube add-on once by itself and finish its setup.

**No voices, only music and effects.** Check the audio output: a stereo device on a surround output can lose the center channel.
In Settings > **System** > **Audio**, set the number of channels to 2.0.

**The sound disappears after changing the audio track.** On systems with PipeWire, Kodi 20 can get stuck while it opens the audio
output again. Stop the video and play it again. To avoid it, in Settings > **System** > **Audio** set the output configuration to
**Fixed**. This turns off passthrough, so leave it as it is if your receiver decodes Dolby or DTS.

**Kodi shows an old version of the add-on.** Restart Kodi.

**Reporting a problem.** Open an issue with your system, the Kodi version, the provider and what you did. The lines containing
`StreamFlix` in `~/.kodi/temp/kodi.log` help. Read them before posting: the log may contain titles you watched and
addresses.

## Your data

Everything stays on the device, in `~/.kodi/userdata/addon_data/plugin.video.streamflix/`:

| File | Content |
|---|---|
| `streamflix.db` | History, favorites, languages and provider of the first profile |
| `streamflix-<id>.db` | The same, for each other profile |
| `profiles.json` | Profile names and colors |
| `themes.json` | The color themes you installed |
| `.streamflix/` | Backend settings: DNS, TMDb key, provider addresses |

To back up, use **Save a backup** in the settings. The backend accepts connections only from the device itself. It contacts the
providers, their video servers, TMDb and the DNS server you chose. Unless you set
"Skip intro" to "Never", it also asks TheIntroDB for each episode you play, sending the IMDb id, season and episode number.

## Translations

The texts are in `plugin.video.streamflix/resources/language/`, one folder per language. To add yours:

1. Copy the folder `resource.language.en_gb` and give it your language's code, for example `resource.language.es_es`.
   Use the same code as Kodi's own language add-on.
2. In its `strings.po`, change the `Language` line, then write each translation between the quotes of `msgstr`:

       msgctxt "#32006"
       msgid "Profile"
       msgstr "Perfil"

   Leave `msgctxt` and `msgid` as they are, and keep `%s` and `%d`: they become a name or a number.
   A text left empty is shown in English.
3. Run `python3 tests/test_translations.py`, which finds the most common mistakes, and open a pull request.

To add a text to the code, write it in English inside `tr("...")`, then add it with a new number to the English and Italian files.

## Development

| Path | Content |
|---|---|
| `plugin.video.streamflix/app.py` | The interface |
| `plugin.video.streamflix/service.py` | Runs the backend, saves progress, offers the next episode |
| `plugin.video.streamflix/backend.py` | Talks to the backend |
| `plugin.video.streamflix/store.py`, `profiles.py` | What is remembered |
| `themes/` | Color themes to install, see [THEMES.md](THEMES.md) |
| `backend/` | The StreamFlix Desktop commit in use, the changes made to it, and how to build it |
| `tools/` | Generators for the window layouts and the Kodi repository |

Run the tests, which need only Python:

    for test in tests/test_*.py; do python3 "$test"; done

Build the package, which needs git and a JDK 17:

    backend/build.sh     # dist/streamflix-backend-linux-x64.tar.gz
    backend/check.sh     # starts it and checks that it answers
    ./build.sh           # dist/plugin.video.streamflix-<version>.zip

The window layouts and icons are generated: change `tools/make_skin.py` and run it again. It needs Pillow, `rsvg-convert` and
a copy of StreamFlix in `streamflix/`.

### Releases

`.github/workflows/release.yml` runs every day. When StreamFlix Desktop has a new release it applies `backend/kodi.patch`, builds,
tests, raises the version, publishes the Kodi repository on GitHub Pages and adds both packages to the releases. If the patch no longer applies or a test
fails, nothing is published and everybody keeps the version they have.

A push to `main` publishes too, except when only Markdown files change. When you change the add-on, raise `version` in
`addon.xml`, or Kodi will not see an update.

To publish from a fork, set Settings > Pages > Source to **GitHub Actions**, and enable the workflow in the Actions tab. The repository
address is taken from the fork's name. GitHub pauses scheduled runs after 60 days without activity in the repository.

What is planned is in [TODO.md](TODO.md).

## License

GPL v3, see [LICENSE](LICENSE). StreamFlix and StreamFlix Desktop are under the Apache License 2.0; credits are in
[NOTICE](NOTICE).
