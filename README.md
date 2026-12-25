# StreamFlix for Kodi

StreamFlix's TV interface and providers in Kodi 20 or later, on 64-bit x86 Linux.
The StreamFlix Desktop backend is bundled and runs only on the device itself.

## Install

1. In Kodi, allow unknown sources and install `repository.streamflix-1.0.0.zip` from this project's page.
2. Install StreamFlix from that repository, under video add-ons. From then on Kodi updates it by itself.

Trailers need the YouTube add-on.

## Publishing

`.github/workflows/release.yml` looks for a new StreamFlix Desktop release every day, rebuilds, tests and publishes a
Kodi repository on GitHub Pages. In the repository settings, set Pages > Source to "GitHub Actions".
If upstream changes break `backend/kodi.patch` or a test, nothing is published and the installed version stays.

## Build by hand

    backend/build.sh            # needs a JDK 17
    backend/check.sh
    ./build.sh                  # dist/plugin.video.streamflix-<version>.zip

`tools/make_skin.py` and `tools/make_strings.py` generate the window layouts, icons and settings;
the first needs a copy of StreamFlix in `streamflix/`.

## License

GPL v3, see [LICENSE](LICENSE). Credits are in [NOTICE](NOTICE).
