# jellyfin-msx (TV fork)

> **This is a fork of [SerhiyRomanov/jellyfin-msx](https://github.com/SerhiyRomanov/jellyfin-msx).**
> All credit for the original idea, the MSX models, the Jellyfin API client and the session handling goes to the
> original author. This fork builds on that foundation and adds a TV-friendly web page, subtitle/codec handling and
> watch progress. See [What this fork adds](#what-this-fork-adds).

A small Python (FastAPI) bridge that lets a smart TV use your own [Jellyfin](https://jellyfin.org/) server when there
is no native Jellyfin app for it.

## What the original project was

The original [jellyfin-msx](https://github.com/SerhiyRomanov/jellyfin-msx) implements a
[Media Station X (MSX)](https://msx.benzac.de/info/) portal for Jellyfin: a backend that serves MSX menus and content
JSON so that MSX on the TV can log in to Jellyfin, browse libraries, seasons and episodes, and start a video.
It describes itself as a proof of concept (login, user views, folders/content, direct video streams) and is written in
Python 3.12 with FastAPI, Pydantic and httpx. The MSX endpoints (`/msx/...`) are still in this fork, untouched in
behaviour except for the fixes listed below.

## What this fork adds

**A TV web page (`/tv/`)**
MSX running inside a TV *browser* is loaded over https and cannot talk to a plain-http bridge on your LAN (symptom in MSX:
"status 0 / data could not be loaded"; in the bridge log: `Invalid HTTP request received`). This fork serves its own
light web page instead, over plain http, built for a TV remote:
- no mouse cursor, D-pad navigation (arrows, OK, Back), on-screen keyboard for the login
- small posters, 48 items per page with a "More..." tile (keeps TV browser memory low)
- episodes and seasons in natural order
- HLS playback through [hls.js](https://github.com/video-dev/hls.js) with small buffers
- while playing: OK = pause/play, left/right = seek 10 s, down = audio / subtitle choice

**Subtitles and audio that behave**
- Choose audio track and subtitle track from a list before playing (or change them during playback).
- Exactly **one** subtitle track is burned into the picture by Jellyfin, so there are no missing, doubled or stacked
  subtitles, and image-based subtitles (PGS/VobSub) work too.
- Your language choice is remembered, so a series does not ask again on every episode.

**Codec compatibility**
- Jellyfin remuxes or transcodes only when needed (HLS), so MKV/HEVC/DTS files can play on a TV that cannot decode them
  natively. Allowed codecs, bitrate and channels are configurable.

**Sign in with a code (Jellyfin Quick Connect)**
- No typing a password with the TV remote: the TV page shows a short code, you approve it in Jellyfin on your phone or
  computer, and the TV is signed in. (Normal username + password login still works.)

**Watch progress, Continue watching and Next up**
- Playback is reported to Jellyfin (every 10 s, on pause/seek and when leaving), so *Resume* works across all your
  devices, and a position saved elsewhere is offered here.
- Home page rows: **Continue watching** and **Next up** (Jellyfin's own lists), with progress bars on cards.
- When an episode ends you are offered the next one.

**Fixes and extras**
- The stream URLs now carry the Jellyfin access token (the original sent none, which Jellyfin may reject).
- Poster images are downscaled (the original requested full-size artwork).
- Works on Windows: the session folder is created automatically, `run_windows.bat` starts everything.
- Unit tests for the track-selection, URL-building and progress logic.

## Quick start (Windows, no Docker)

1. Install **Python 3.12 or newer** (tick "Add Python to PATH"). Recent versions such as 3.13/3.14 work too: the
   requirements are version ranges, so pip picks packages that have ready-made builds for your Python.
2. Run, with the LAN IP of the PC running the bridge (find it with `ipconfig`):
   ```
   run_windows.bat 192.168.x.x
   ```
   The script creates a virtual environment on the first run and only runs `pip` when something from `requirements.txt` is missing. Jellyfin is assumed to be on the same PC
   (`http://<ip>:8096`); to use another server set `JELLYFIN_URL` before running the script.
3. Allow **port 8000** in the Windows firewall, and keep the PC on while you watch (a fixed IP / DHCP reservation for
   the PC in your router is recommended).
4. On the TV browser open `http://192.168.x.x:8000/tv/` and sign in (see below).

You can also launch the page from MSX with a `link:` action (essentially what I'm doing for my personal build) (e.g. `"action": "link:http://192.168.x.x:8000/tv/"` in an
MSX `menu.json`). Quickest way I found to set this up is creating a repo similar to [this](https://github.com/krymzone/msx) and using github pages to access github.io from MSX.

### Signing in

- **Quick Connect (easiest):** choose *Sign in with a code (Quick Connect)* on the TV. A code appears. On your phone or
  computer open Jellyfin, go to your profile > **Quick Connect**, and enter the code. The TV signs in within a few
  seconds. The code is valid for about 10 minutes; *Cancel* (or Back) aborts.
  Quick Connect needs **Jellyfin 10.8 or newer** and must be enabled by an admin under
  *Dashboard > General > Enable Quick Connect*.
- **Username and password:** type them with the TV's on-screen keyboard.

You stay signed in on that TV until you choose *Log out* on the home page.

## Run on Linux / macOS (Not tested - should work)

```
cd src
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
export MSX_URL=http://192.168.x.x:8000
export JELLYFIN_URL=http://192.168.x.x:8096
python -m uvicorn app.app:app --host 0.0.0.0 --port 8000
```

## Run with Docker

See [docker-compose-example.yml](docker-compose-example.yml). Set `MSX_URL` to the address the TV uses to reach the
bridge and, for the TV page, `JELLYFIN_URL` to your Jellyfin address. Both URLs must be reachable from the TV, so use
the LAN IP, not `localhost`.

## Using the original MSX mode

The `/msx/start.json` endpoint still works for MSX on devices where MSX is loaded over plain http (for example a native
MSX app): use `MSX_URL=http://<ip>:8000`, point MSX's start parameter at `<ip>:8000`, and type the Jellyfin address on
the TV login **including `http://`**. Playback there uses the same HLS/subtitle logic, but progress is only reported by
the TV page.

## Configuration

Set as environment variables (the `.bat` / compose file shows how).

| Variable | Default | Meaning |
|---|---|---|
| `MSX_URL` | `http://127.0.0.1:8000` | Address of the bridge **as seen by the TV** (MSX mode) |
| `JELLYFIN_URL` | empty | Fixed Jellyfin address for the TV page login (hides the server field) |
| `WEB_VIDEO_CODECS` | `h264` | Video codecs the **TV page** may receive |
| `WEB_AUDIO_CODECS` | `aac` | Audio codecs the TV page may receive (browsers cannot play AC3 through HLS) |
| `MAX_BITRATE_MBPS` | `20` | Maximum video bitrate (`run_windows.bat` sets `120`) |
| `MAX_AUDIO_CHANNELS` | `2` | Downmix limit |
| `PAGE_SIZE` | `48` | Items per page |
| `IMAGE_MAX_HEIGHT` / `IMAGE_QUALITY` | `400` / `80` | Poster downscaling |
| `PLAYBACK_MODE` | `hls` | MSX mode: `hls` or `direct` (original file when no subtitles/other audio chosen) |
| `VIDEO_CODECS` / `AUDIO_CODECS` | `h264` / `aac,mp3,ac3` | MSX mode codec lists (add `hevc` if the TV decodes it) |
| `SESSION_FILE_STORAGE_PATH` | `/tmp/jmsx_session` | Where login sessions are stored |

## Good to know

- **Subtitles are burned in**, so choosing one makes Jellyfin transcode the video: the server needs some CPU/GPU
  headroom. Without a subtitle, video is usually just remuxed.
- **The TV needs internet access** to load hls.js from jsDelivr (pinned version in `src/app/static/tv/index.html`).
  Without it the page shows "browser cannot play HLS".
- The bridge has no login of its own: it is meant for your **home network**. Do not expose port 8000 to the internet.
- Developed and tested with Jellyfin and a Philips Ambilight TV browser. Other TVs and Jellyfin versions are untested.

## Project structure

- `src/app` - FastAPI application: MSX endpoints, TV page API (`endpoints/web.py`), sessions
- `src/app/static/tv` - the TV web page (plain HTML/CSS/JS, no build step)
- `src/msx_models` - Pydantic models for MSX objects (from the original project)
- `src/jellyfin_api` - async Jellyfin API client (original) plus `playback.py` / `webmodels.py` (track selection, stream
  URLs, progress reports, cards)
- `src/tests` - unit tests

## Tests

```
cd src
python -m unittest discover -s tests -t .
```
(standard library only; the endpoints themselves are not covered by automated tests)

## Security notes

This project was made for a **home lab that is only reachable from the local network**, so it deliberately does not
go beyond basic hardening. In particular:

- **Prefer Quick Connect.** The username + password login sends the password from the TV to the bridge over plain http
  on your LAN. Quick Connect never sends your password to the bridge.
- Login sessions are stored as files (in `SESSION_FILE_STORAGE_PATH`) together with the Jellyfin access token and last
  up to five years. Stream URLs contain that token too.
- There is no login on the bridge itself and no HTTPS. Do **not** expose port 8000 to the internet. If you need remote
  access, put it behind a VPN or a properly hardened reverse proxy.

## Credits and license

- Original project: [SerhiyRomanov/jellyfin-msx](https://github.com/SerhiyRomanov/jellyfin-msx) by SerhiyRomanov.
- [Media Station X](https://msx.benzac.de/), [Jellyfin](https://jellyfin.org/),
  [hls.js](https://github.com/video-dev/hls.js).
- **License:** the additions and modifications made in this fork are released under the **MIT License**
  ([LICENSE](LICENSE)). The original project did not include a license, so the inherited original code is not covered
  by it and remains with its author. [NOTICE.md](NOTICE.md) lists exactly what is covered.
