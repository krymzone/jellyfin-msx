from msx_models.config import Config as MsxModelConfig


class AppConfig(MsxModelConfig):
    # Session settings
    # session_secret_key: str = "super-secret-key"
    session_max_age: int = 60 * 60 * 24 * 365 * 5  # 5 years
    session_file_storage_path: str = '/tmp/jmsx_session'

    # Playback. Every field can be set with an environment variable of the same name (e.g. VIDEO_CODECS=h264,hevc)
    # "hls"    - Jellyfin remuxes/transcodes only when needed (recommended, works for mkv/HEVC/DTS...)
    # "direct" - send the original file when no subtitles/other audio track are chosen (no server load)
    playback_mode: str = "hls"
    # Codecs your TV can decode. Add hevc if the TV supports it, e.g. "h264,hevc"
    video_codecs: str = "h264"
    audio_codecs: str = "aac,mp3,ac3"
    max_bitrate_mbps: int = 20
    max_audio_channels: int = 2

    # Browsing. Smaller posters and paging keep the TV app's memory usage low.
    page_size: int = 48
    image_max_height: int = 400
    image_quality: int = 80

    # TV web page (/tv/). Chromium based TV browsers play HLS through hls.js, which cannot use AC3/HEVC, hence separate lists.
    web_video_codecs: str = "h264"
    web_audio_codecs: str = "aac"
    # When set, the TV page always logs in to this Jellyfin server (e.g. http://192.168.0.232:8096)
    jellyfin_url: str = ""
