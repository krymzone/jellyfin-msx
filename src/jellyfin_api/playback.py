"""
Pure helpers (standard library only) to inspect the audio/subtitle tracks of a Jellyfin item
and to build playback URLs.

Why burn-in subtitles?
    Every TV player (Tizen, webOS, Android, ...) handles external subtitle files differently, which is
    what produces missing / doubled / multiple subtitles. Asking Jellyfin to burn exactly ONE chosen
    subtitle track into the video makes the result identical on every player and also supports
    image based subtitles (PGS/VobSub) that no TV player can load as external files.
"""
from dataclasses import dataclass, field
from urllib.parse import urlencode
from uuid import uuid4

NO_SUBTITLE = -1
NO_PREFERENCE = "none"


@dataclass
class Track:
    index: int
    language: str  # ISO 639-2 code as reported by Jellyfin, lowercase ("" when unknown)
    label: str
    is_default: bool = False
    is_forced: bool = False
    codec: str = ""


@dataclass
class MediaInfo:
    item_id: str
    name: str
    media_source_id: str
    container: str = ""
    audio: list[Track] = field(default_factory=list)
    subtitles: list[Track] = field(default_factory=list)

    @property
    def default_audio_index(self) -> int | None:
        if not self.audio:
            return None
        for track in self.audio:
            if track.is_default:
                return track.index
        return self.audio[0].index

    def get_audio(self, index: int) -> Track | None:
        return next((t for t in self.audio if t.index == index), None)

    def get_subtitle(self, index: int) -> Track | None:
        return next((t for t in self.subtitles if t.index == index), None)


def _language(stream: dict) -> str:
    lang = (stream.get("Language") or "").strip().lower()
    return "" if lang in ("und", "unk", "zxx") else lang


def _label(stream: dict, fallback: str) -> str:
    label = (stream.get("DisplayTitle") or "").strip()
    if not label:
        label = (stream.get("Title") or "").strip() or stream.get("Language") or fallback
    lowered = label.lower()
    if stream.get("IsExternal") and "external" not in lowered:
        label += " (external)"
    if stream.get("IsForced") and "forced" not in lowered:
        label += " (forced)"
    return label


def parse_media_info(item: dict) -> MediaInfo:
    """ Build MediaInfo from the JSON of GET /Users/{userId}/Items/{itemId} """
    sources = item.get("MediaSources") or []
    source = sources[0] if sources else {}
    info = MediaInfo(
        item_id=item["Id"],
        name=item.get("Name", ""),
        media_source_id=source.get("Id") or item["Id"],
        container=(source.get("Container") or "").lower(),
    )

    for stream in source.get("MediaStreams") or []:
        kind = stream.get("Type")
        if kind not in ("Audio", "Subtitle"):
            continue
        index = stream["Index"]
        track = Track(
            index=index,
            language=_language(stream),
            label=_label(stream, f"Track {index}"),
            is_default=bool(stream.get("IsDefault")),
            is_forced=bool(stream.get("IsForced")),
            codec=(stream.get("Codec") or "").lower(),
        )
        (info.audio if kind == "Audio" else info.subtitles).append(track)

    return info


def find_by_language(tracks: list[Track], language: str) -> Track | None:
    """ Best track for a remembered language: prefer full (non forced) tracks, then the default flag, then order """
    if not language:
        return None
    candidates = [t for t in tracks if t.language == language]
    if not candidates:
        return None
    candidates.sort(key=lambda t: (t.is_forced, not t.is_default, t.index))
    return candidates[0]


def new_play_session_id() -> str:
    return uuid4().hex


def _join(server_url: str, path: str) -> str:
    return server_url.rstrip("/") + path


def build_hls_url(
        server_url: str, access_token: str, media: MediaInfo, device_id: str,
        audio_index: int | None, subtitle_index: int,
        video_codecs: str, audio_codecs: str, max_bitrate: int, max_audio_channels: int,
        play_session_id: str | None = None,
) -> str:
    """
    HLS stream. Jellyfin copies (remuxes) the video/audio when the source already matches the allowed
    codecs and only re-encodes what is necessary. A subtitle track forces a video re-encode (burn-in).
    """
    params = {
        "MediaSourceId": media.media_source_id,
        "DeviceId": device_id,
        "PlaySessionId": play_session_id or new_play_session_id(),
        "VideoCodec": video_codecs,
        "AudioCodec": audio_codecs,
        "VideoBitRate": max_bitrate,
        "AudioBitRate": 192000 if max_audio_channels <= 2 else 384000,  # multichannel AAC needs more than stereo
        "MaxAudioChannels": max_audio_channels,
        "TranscodingMaxAudioChannels": max_audio_channels,
        "SegmentContainer": "ts",
        "MinSegments": 1,
        "BreakOnNonKeyFrames": "True",
        "api_key": access_token,
    }
    if audio_index is not None:
        params["AudioStreamIndex"] = audio_index
    if subtitle_index != NO_SUBTITLE:
        params["SubtitleStreamIndex"] = subtitle_index
        params["SubtitleMethod"] = "Encode"

    return _join(server_url, f"/Videos/{media.item_id}/master.m3u8") + "?" + urlencode(params, safe=",")


def build_direct_url(server_url: str, access_token: str, media: MediaInfo, device_id: str) -> str:
    """ The untouched original file (no transcoding). Same behaviour as the original project, plus auth. """
    params = {
        "static": "true",
        "MediaSourceId": media.media_source_id,
        "DeviceId": device_id,
        "api_key": access_token,
    }
    return _join(server_url, f"/Videos/{media.item_id}/stream.mp4") + "?" + urlencode(params)


def needs_transcode(media: MediaInfo, audio_index: int | None, subtitle_index: int) -> bool:
    """ Direct play can only deliver the default audio track and no subtitles """
    if subtitle_index != NO_SUBTITLE:
        return True
    return audio_index is not None and audio_index != media.default_audio_index


@dataclass
class Selection:
    audio: int | None  # None: nothing to select (no audio tracks) or still undecided, see ask_audio
    subtitle: int  # NO_SUBTITLE or the stream index; only meaningful when ask_subtitle is False
    ask_audio: bool = False
    ask_subtitle: bool = False

    @property
    def complete(self) -> bool:
        return not (self.ask_audio or self.ask_subtitle)


def resolve_selection(
        media: MediaInfo,
        audio: int | None, subtitle: int | None,
        pref_audio: str | None, pref_subtitle: str | None,
) -> Selection:
    """
    Decide which audio/subtitle track to play.
    Order: explicit choice -> remembered language -> only one option -> ask the user.
    """
    # Audio
    ask_audio = False
    if audio is None:
        if len(media.audio) <= 1:
            audio = media.default_audio_index
        else:
            match = find_by_language(media.audio, pref_audio or "")
            if match:
                audio = match.index
            else:
                ask_audio = True

    # Subtitles
    ask_subtitle = False
    if subtitle is None:
        if not media.subtitles or pref_subtitle == NO_PREFERENCE:
            subtitle = NO_SUBTITLE
        else:
            match = find_by_language(media.subtitles, pref_subtitle or "")
            if match:
                subtitle = match.index
            else:
                subtitle = NO_SUBTITLE
                ask_subtitle = True

    return Selection(audio=audio, subtitle=subtitle, ask_audio=ask_audio, ask_subtitle=ask_subtitle)


TICKS_PER_SECOND = 10_000_000


def build_report_payload(
        item_id: str, media_source_id: str, play_session_id: str,
        position_seconds: float, paused: bool, audio: int | None, subtitle: int | None,
) -> dict:
    """ Body for POST /Sessions/Playing, /Sessions/Playing/Progress and /Sessions/Playing/Stopped """
    payload = {
        "ItemId": item_id,
        "MediaSourceId": media_source_id,
        "PlaySessionId": play_session_id,
        "PositionTicks": int(max(0.0, position_seconds) * TICKS_PER_SECOND),
        "IsPaused": paused,
        "IsMuted": False,
        "CanSeek": True,
        "PlayMethod": "Transcode",
    }
    if audio is not None:
        payload["AudioStreamIndex"] = audio
    if subtitle is not None and subtitle != NO_SUBTITLE:
        payload["SubtitleStreamIndex"] = subtitle
    return payload
