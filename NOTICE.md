# Notice: what the MIT license covers

This repository is a fork of [SerhiyRomanov/jellyfin-msx](https://github.com/SerhiyRomanov/jellyfin-msx).
At the time of forking, the original project did not include a license file.

- **MIT (see [LICENSE](LICENSE)) covers the additions made in this fork**, i.e. the files created for it:
  `src/app/endpoints/web.py`, `src/app/static/tv/*`, `src/jellyfin_api/playback.py`, `src/jellyfin_api/webmodels.py`,
  `src/check_requirements.py`, `src/tests/*`, `run_windows.bat`, `README.md`, `NOTICE.md`, and the changes made to
  existing files (for example the new code in `src/app/endpoints/player.py`, `content.py`, `login.py`,
  `src/jellyfin_api/api.py`, `src/app/config.py`, `src/app/app.py`, `src/app/session/file_storage.py`).
- **The inherited original code is not covered by this license.** Its rights remain with the original author. This
  includes the unchanged parts of the files above and, for example, `src/msx_models/*`, the rest of `src/app/*`,
  `Dockerfile` and `docker-compose-example.yml`.

If the original author adds a license to the upstream project, that license applies to the inherited code.
Third-party software used at run time keeps its own license (FastAPI, Pydantic, httpx, uvicorn, hls.js, and others).
