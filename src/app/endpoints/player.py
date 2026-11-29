from fastapi import APIRouter, Request

from app.config import AppConfig
from app.dependencies import JellyFinDep, UserSessionDep
from app.endpoints.utils import build_msx_uri
from jellyfin_api import playback
from msx_models.content import ContentItem, ContentRoot, Template
from msx_models.plugins.play_plugin import PlayPlugin
from msx_models.response import Response, ResponseBody
from msx_models.utils import add_query_params

router = APIRouter()

# Remembered per MSX session so that a series does not ask for audio/subtitles on every episode.
# Reset from the "Server info" page.
KEY_PREF_AUDIO = "pref_audio_language"
KEY_PREF_SUBTITLE = "pref_subtitle_language"


async def remember_choices(session, media: playback.MediaInfo, audio: int | None, sub: int | None) -> None:
    """ Remember explicit choices by language, so they carry over to the next episode """
    if sub is not None:
        track = media.get_subtitle(sub)
        if sub == playback.NO_SUBTITLE:
            await session.set_key(KEY_PREF_SUBTITLE, playback.NO_PREFERENCE)
        elif track and track.language:
            await session.set_key(KEY_PREF_SUBTITLE, track.language)
    if audio is not None and len(media.audio) > 1:
        track = media.get_audio(audio)
        if track and track.language:
            await session.set_key(KEY_PREF_AUDIO, track.language)


def _player_url(request: Request, item_id: str, **params) -> str:
    url = build_msx_uri(str(request.url_for("player_json")), ["ID", "PLATFORM", "PLAYER"])
    return add_query_params(url, dict(item_id=item_id, **params))


def _options_url(request: Request, item_id: str, **params) -> str:
    url = build_msx_uri(str(request.url_for("options_json")))
    return add_query_params(url, dict(item_id=item_id, **params))


def _action_response(action: str) -> Response:
    return Response(response=ResponseBody(data=dict(action=action)))


@router.get("/player.json")
async def player_json(
        request: Request, item_id: str, jellyfin_client: JellyFinDep, session: UserSessionDep,
        platform: str = "", player: str = "",
        audio: int | None = None, sub: int | None = None,
):
    """
    Called when an item is selected. Either returns the play action or, when there is something to choose
    (several audio tracks / subtitles) and no remembered preference, opens the selection page.
    `sub` = -1 means "no subtitles".
    """
    config = AppConfig()
    media = playback.parse_media_info(await jellyfin_client.get_item(item_id))

    selection = playback.resolve_selection(
        media, audio, sub,
        pref_audio=await session.get_key(KEY_PREF_AUDIO),
        pref_subtitle=await session.get_key(KEY_PREF_SUBTITLE),
    )

    if not selection.complete:
        extra = {} if selection.audio is None else dict(audio=selection.audio)
        return _action_response("content:" + _options_url(request, item_id, **extra))

    await remember_choices(session, media, audio, sub)

    auth = jellyfin_client.auth_config
    if config.playback_mode == "direct" and not playback.needs_transcode(media, selection.audio, selection.subtitle):
        url = playback.build_direct_url(auth.server_url, auth.access_token, media, session.session_key)
        action = PlayPlugin().build_action(url)
    else:
        url = playback.build_hls_url(
            auth.server_url, auth.access_token, media, session.session_key,
            audio_index=selection.audio, subtitle_index=selection.subtitle,
            video_codecs=config.video_codecs, audio_codecs=config.audio_codecs,
            max_bitrate=config.max_bitrate_mbps * 1_000_000, max_audio_channels=config.max_audio_channels,
        )
        action = f"video:{url}"

    return _action_response(action)


@router.get("/options.json")
async def options_json(
        request: Request, item_id: str, jellyfin_client: JellyFinDep,
        audio: int | None = None,
):
    """ Selection page: first the audio track (only if there are several), then the subtitle track """
    media = playback.parse_media_info(await jellyfin_client.get_item(item_id))

    items = []
    if audio is None and len(media.audio) > 1:
        headline = f"Audio - {media.name}"
        for track in media.audio:
            if media.subtitles:
                action = "content:" + _options_url(request, item_id, audio=track.index)
            else:
                action = "execute:fetch:" + _player_url(request, item_id, audio=track.index, sub=playback.NO_SUBTITLE)
            items.append(ContentItem(title=track.label, action=action, enumerate=False))
    else:
        headline = f"Subtitles - {media.name}"
        extra = {} if audio is None else dict(audio=audio)
        items.append(ContentItem(
            title="No subtitles",
            action="execute:fetch:" + _player_url(request, item_id, sub=playback.NO_SUBTITLE, **extra),
            enumerate=False,
        ))
        for track in media.subtitles:
            items.append(ContentItem(
                title=track.label,
                action="execute:fetch:" + _player_url(request, item_id, sub=track.index, **extra),
                enumerate=False,
            ))

    return ContentRoot(
        type=ContentRoot.Type.list.value,
        headline=headline,
        template=Template(layout="0,0,12,1"),
        items=items,
    )
