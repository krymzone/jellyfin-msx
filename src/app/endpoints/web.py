"""
JSON API + page for the TV web UI (/tv/). Plain http pages open fine in TV browsers (unlike MSX, which is loaded
over https and therefore cannot talk to this plain-http bridge).
"""
from pathlib import Path

import httpx
from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel

from app.config import AppConfig
from app.dependencies import JellyFinDep, UserSessionDep
from app.endpoints.player import KEY_PREF_AUDIO, KEY_PREF_SUBTITLE, remember_choices
from app.session.user_session import JellyfinAuthData
from jellyfin_api import playback, webmodels

STATIC_DIR = Path(__file__).resolve().parent.parent / "static" / "tv"

router = APIRouter(prefix="/tv")


@router.get("/")
async def tv_index():
    return FileResponse(STATIC_DIR / "index.html", headers={"Cache-Control": "no-cache"})


@router.get("/api/status")
async def status(session: UserSessionDep):
    config = AppConfig()
    auth = await session.get_auth_data()
    return dict(
        logged_in=auth is not None,
        server_url=config.jellyfin_url or (auth.server_url if auth else ""),
        fixed_server=bool(config.jellyfin_url),
    )


class LoginBody(BaseModel):
    server_url: str = ""
    username: str
    password: str = ""


def _resolve_server_url(typed: str) -> str:
    server_url = (AppConfig().jellyfin_url or typed).strip()
    if not server_url:
        raise HTTPException(400, "Enter the Jellyfin server address")
    if not server_url.startswith("http"):
        server_url = "http://" + server_url
    return server_url


def _prepare_client(jellyfin_client, session, server_url: str) -> None:
    """ Point the (not yet authenticated) client at the server and identify this TV as a device """
    jellyfin_client.app_config.device = "Jellyfin-TV"
    jellyfin_client.app_config.device_id = session.session_key
    jellyfin_client.auth_config.server_url = server_url


async def _store_login(session, server_url: str, resp: dict) -> None:
    await session.store_auth_data(JellyfinAuthData(
        server_url=server_url, access_token=resp["AccessToken"], user_id=resp["User"]["Id"]
    ))


@router.post("/api/login")
async def login(body: LoginBody, jellyfin_client: JellyFinDep, session: UserSessionDep):
    server_url = _resolve_server_url(body.server_url)
    _prepare_client(jellyfin_client, session, server_url)
    try:
        resp = await jellyfin_client.request(
            "POST", "/Users/AuthenticateByName", json=dict(Username=body.username, Pw=body.password)
        )
    except httpx.HTTPStatusError:
        raise HTTPException(401, "Wrong username or password")
    except httpx.HTTPError:
        raise HTTPException(502, f"Cannot reach Jellyfin at {server_url}")

    await _store_login(session, server_url, resp)
    return dict(ok=True)


# ---- Quick Connect: the TV shows a code, the user approves it in Jellyfin on a phone/PC (no typing on the TV).
# The secret never leaves the bridge; the page only sees the short code.
KEY_QC_SECRET = "quick_connect_secret"
KEY_QC_SERVER = "quick_connect_server"


class QuickConnectBody(BaseModel):
    server_url: str = ""


@router.post("/api/qc/start")
async def quick_connect_start(body: QuickConnectBody, jellyfin_client: JellyFinDep, session: UserSessionDep):
    server_url = _resolve_server_url(body.server_url)
    _prepare_client(jellyfin_client, session, server_url)
    try:
        enabled = await jellyfin_client.request("GET", "/QuickConnect/Enabled")
        if enabled is not True:
            raise HTTPException(
                400, "Quick Connect is turned off on this Jellyfin server (Dashboard > General > Enable Quick Connect)"
            )
        resp = await jellyfin_client.request("POST", "/QuickConnect/Initiate")
    except httpx.HTTPStatusError:
        raise HTTPException(400, "This Jellyfin server does not support Quick Connect (needs Jellyfin 10.8 or newer)")
    except httpx.HTTPError:
        raise HTTPException(502, f"Cannot reach Jellyfin at {server_url}")

    await session.set_key(KEY_QC_SECRET, resp["Secret"])
    await session.set_key(KEY_QC_SERVER, server_url)
    return dict(code=resp["Code"])


@router.post("/api/qc/poll")
async def quick_connect_poll(jellyfin_client: JellyFinDep, session: UserSessionDep):
    secret = await session.get_key(KEY_QC_SECRET)
    server_url = await session.get_key(KEY_QC_SERVER)
    if not secret or not server_url:
        raise HTTPException(400, "Quick Connect was not started")
    _prepare_client(jellyfin_client, session, server_url)
    try:
        state = await jellyfin_client.request("GET", "/QuickConnect/Connect", params=dict(secret=secret))
        if not state.get("Authenticated"):
            return dict(status="waiting")
        resp = await jellyfin_client.request(
            "POST", "/Users/AuthenticateWithQuickConnect", json=dict(Secret=secret)
        )
    except httpx.HTTPStatusError:
        await session.set_key(KEY_QC_SECRET, "")
        raise HTTPException(410, "The code expired. Start again.")
    except httpx.HTTPError:
        raise HTTPException(502, f"Cannot reach Jellyfin at {server_url}")

    await _store_login(session, server_url, resp)
    await session.set_key(KEY_QC_SECRET, "")
    return dict(status="ok")


@router.post("/api/logout")
async def logout(session: UserSessionDep):
    await session.clear()
    return dict(ok=True)


@router.post("/api/reset_prefs")
async def reset_prefs(session: UserSessionDep):
    await session.set_key(KEY_PREF_AUDIO, "")
    await session.set_key(KEY_PREF_SUBTITLE, "")
    return dict(ok=True)


def _require_login(jellyfin_client) -> None:
    if not jellyfin_client.auth_config.access_token:
        raise HTTPException(401, "Not logged in")


@router.get("/api/views")
async def views(jellyfin_client: JellyFinDep):
    _require_login(jellyfin_client)
    config = AppConfig()
    resp = await jellyfin_client.request("GET", "/UserViews")
    server_url = jellyfin_client.auth_config.server_url
    cards = [webmodels.to_card(i, server_url, config.image_max_height, config.image_quality) for i in resp["Items"]]
    return dict(items=[c for c in cards if c])


@router.get("/api/items")
async def items(jellyfin_client: JellyFinDep, parent: str, start: int = 0):
    _require_login(jellyfin_client)
    config = AppConfig()

    parent_item = await jellyfin_client.get_item(parent)
    sort_by, sort_order = webmodels.sort_for_parent(parent_item.get("Type"))

    resp = await jellyfin_client.request(
        "GET", "/Items",
        params=dict(
            ParentId=parent, SortBy=sort_by, SortOrder=sort_order,
            StartIndex=start, Limit=config.page_size,
            UserId=jellyfin_client.auth_config.user_id, EnableUserData="true",
        ),
    )
    server_url = jellyfin_client.auth_config.server_url
    cards = [webmodels.to_card(i, server_url, config.image_max_height, config.image_quality) for i in resp["Items"]]
    next_start = start + config.page_size
    return dict(
        title=parent_item.get("Name", ""),
        items=[c for c in cards if c],
        next=next_start if next_start < resp.get("TotalRecordCount", 0) else None,
    )


@router.get("/api/resume")
async def resume(jellyfin_client: JellyFinDep):
    """ "Continue watching": partly watched movies/episodes, newest first (same list as Jellyfin's home screen) """
    _require_login(jellyfin_client)
    config = AppConfig()
    user_id = jellyfin_client.auth_config.user_id
    params = dict(Limit=12, MediaTypes="Video", Recursive="true", EnableUserData="true")
    try:
        resp = await jellyfin_client.request("GET", "/UserItems/Resume", params=dict(UserId=user_id, **params))
    except httpx.HTTPError:  # Jellyfin older than 10.9
        resp = await jellyfin_client.request("GET", f"/Users/{user_id}/Items/Resume", params=params)
    server_url = jellyfin_client.auth_config.server_url
    cards = [
        webmodels.to_card(i, server_url, config.image_max_height, config.image_quality, landscape=True)
        for i in resp.get("Items", [])
    ]
    return dict(items=[c for c in cards if c])


@router.get("/api/nextup")
async def nextup(jellyfin_client: JellyFinDep):
    """ "Next up": the next unwatched episode of every series being watched (Jellyfin's own list) """
    _require_login(jellyfin_client)
    config = AppConfig()
    resp = await jellyfin_client.request(
        "GET", "/Shows/NextUp",
        params=dict(
            UserId=jellyfin_client.auth_config.user_id, Limit=12,
            EnableUserData="true", EnableResumable="false",  # resumable ones are in "Continue watching"
        ),
    )
    server_url = jellyfin_client.auth_config.server_url
    cards = [
        webmodels.to_card(i, server_url, config.image_max_height, config.image_quality, landscape=True)
        for i in resp.get("Items", [])
    ]
    return dict(items=[c for c in cards if c])


@router.get("/api/next")
async def next_episode(jellyfin_client: JellyFinDep, item_id: str):
    """ The episode after `item_id` in its series (crosses seasons), or null """
    _require_login(jellyfin_client)
    config = AppConfig()
    item = await jellyfin_client.get_item(item_id)
    series_id = item.get("SeriesId")
    if item.get("Type") != "Episode" or not series_id:
        return dict(next=None)

    resp = await jellyfin_client.request(
        "GET", f"/Shows/{series_id}/Episodes",
        params=dict(UserId=jellyfin_client.auth_config.user_id, StartItemId=item_id, Limit=2),
    )
    episodes = resp.get("Items", [])
    ids = [e["Id"] for e in episodes]
    if item_id not in ids or ids.index(item_id) + 1 >= len(episodes):
        return dict(next=None)
    following = episodes[ids.index(item_id) + 1]
    card = webmodels.to_card(
        following, jellyfin_client.auth_config.server_url,
        config.image_max_height, config.image_quality, landscape=True,
    )
    return dict(next=card)


class ReportBody(BaseModel):
    item_id: str
    media_source_id: str
    play_session_id: str
    position_seconds: float = 0
    paused: bool = False
    audio: int | None = None
    sub: int | None = None


REPORT_ENDPOINTS = {
    "start": "/Sessions/Playing",
    "progress": "/Sessions/Playing/Progress",
    "stop": "/Sessions/Playing/Stopped",
}


@router.post("/api/report")
async def report(body: ReportBody, kind: str, jellyfin_client: JellyFinDep):
    """ Playback start/progress/stop -> Jellyfin, which stores the position (resume works on every device) """
    _require_login(jellyfin_client)
    endpoint = REPORT_ENDPOINTS.get(kind)
    if not endpoint:
        raise HTTPException(400, "kind must be start, progress or stop")
    payload = playback.build_report_payload(
        body.item_id, body.media_source_id, body.play_session_id,
        body.position_seconds, body.paused, body.audio, body.sub,
    )
    try:
        await jellyfin_client.request("POST", endpoint, json=payload)
    except httpx.HTTPError:
        return dict(ok=False)  # a lost progress report must never interrupt playback
    return dict(ok=True)


@router.get("/api/tracks")
async def tracks(jellyfin_client: JellyFinDep, item_id: str):
    _require_login(jellyfin_client)
    media = playback.parse_media_info(await jellyfin_client.get_item(item_id))
    return dict(
        audio=[dict(index=t.index, label=t.label) for t in media.audio],
        subtitles=[dict(index=t.index, label=t.label) for t in media.subtitles],
    )


@router.get("/api/play")
async def play(
        jellyfin_client: JellyFinDep, session: UserSessionDep, item_id: str,
        audio: int | None = None, sub: int | None = None,
):
    """
    Either {"url", "title"} to play, or {"choose": {...}} when the user has to pick an audio/subtitle track.
    The page calls this again with the picked params added. sub=-1 means no subtitles.
    """
    _require_login(jellyfin_client)
    config = AppConfig()
    item = await jellyfin_client.get_item(item_id)
    media = playback.parse_media_info(item)
    resume_seconds, duration_seconds = webmodels.resume_info(item)
    resume = dict(resume_seconds=resume_seconds, duration_seconds=duration_seconds)

    selection = playback.resolve_selection(
        media, audio, sub,
        pref_audio=await session.get_key(KEY_PREF_AUDIO),
        pref_subtitle=await session.get_key(KEY_PREF_SUBTITLE),
    )

    if selection.ask_audio:
        return dict(choose=dict(
            kind="audio", title=f"Audio - {media.name}",
            options=[dict(label=t.label, params=dict(audio=t.index)) for t in media.audio],
        ), **resume)
    if selection.ask_subtitle:
        options = [dict(label="No subtitles", params=dict(sub=playback.NO_SUBTITLE))]
        options += [dict(label=t.label, params=dict(sub=t.index)) for t in media.subtitles]
        return dict(choose=dict(kind="subtitle", title=f"Subtitles - {media.name}", options=options), **resume)

    await remember_choices(session, media, audio, sub)

    auth = jellyfin_client.auth_config
    play_session_id = playback.new_play_session_id()
    url = playback.build_hls_url(
        auth.server_url, auth.access_token, media, session.session_key,
        audio_index=selection.audio, subtitle_index=selection.subtitle,
        video_codecs=config.web_video_codecs, audio_codecs=config.web_audio_codecs,
        max_bitrate=config.max_bitrate_mbps * 1_000_000, max_audio_channels=config.max_audio_channels,
        play_session_id=play_session_id,
    )
    # media_source_id / play_session_id / audio / sub are echoed back by the page in its progress reports
    return dict(
        url=url, title=media.name, media_source_id=media.media_source_id, play_session_id=play_session_id,
        audio=selection.audio, sub=selection.subtitle, **resume,
    )
