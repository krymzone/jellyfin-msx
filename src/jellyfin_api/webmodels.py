"""
Pure helpers (standard library only) that turn Jellyfin item JSON into the small cards used by the TV web page.
"""
from urllib.parse import urlencode

FOLDER_TYPES = {"Series", "Season", "BoxSet", "Folder", "CollectionFolder", "UserView", "PlaylistsFolder"}
VIDEO_TYPES = {"Movie", "Episode", "Video", "MusicVideo"}


TICKS_PER_SECOND = 10_000_000


def image_url(server_url: str, item: dict, max_height: int, quality: int, landscape: bool = False) -> str:
    """ landscape: prefer a 16:9 picture (Thumb, then Backdrop) for movies/series shown in wide cards """
    tags = item.get("ImageTags") or {}
    base = f"{server_url.rstrip('/')}/Items/{item['Id']}/Images"
    candidates = []
    if landscape and item.get("Type") != "Episode":
        if "Thumb" in tags:
            candidates.append(("Thumb", tags["Thumb"]))
        if item.get("BackdropImageTags"):
            candidates.append(("Backdrop/0", item["BackdropImageTags"][0]))
    if "Primary" in tags:
        candidates.append(("Primary", tags["Primary"]))
    if not candidates:
        return ""
    kind, tag = candidates[0]
    return f"{base}/{kind}?" + urlencode({"maxHeight": max_height, "quality": quality, "tag": tag})


def watch_progress(item: dict) -> int:
    """ Percent watched (0-100) for items that are partly watched, else 0 """
    ticks = (item.get("UserData") or {}).get("PlaybackPositionTicks") or 0
    runtime = item.get("RunTimeTicks") or 0
    if not ticks or not runtime:
        return 0
    return max(1, min(99, round(100 * ticks / runtime)))


def resume_info(item: dict) -> tuple[float, float]:
    """ (resume position, duration) in seconds; resume is 0 when nothing is saved """
    ticks = (item.get("UserData") or {}).get("PlaybackPositionTicks") or 0
    runtime = item.get("RunTimeTicks")
    if not runtime:
        sources = item.get("MediaSources") or [{}]
        runtime = sources[0].get("RunTimeTicks") or 0
    return ticks / TICKS_PER_SECOND, runtime / TICKS_PER_SECOND


def to_card(item: dict, server_url: str, max_height: int = 400, quality: int = 80, landscape: bool = False) -> dict | None:
    """ Returns None for item types the TV page cannot show """
    kind = item.get("Type")
    if kind in FOLDER_TYPES:
        card_type = "folder"
    elif kind in VIDEO_TYPES:
        card_type = "video"
    else:
        return None

    title = item.get("Name", "")
    if kind == "Episode" and item.get("IndexNumber") is not None:
        season = item.get("ParentIndexNumber")
        if landscape and season is not None:  # rows like "Next up": show S1E3 since there is no season page around
            title = f"S{season}E{item['IndexNumber']} - {title}"
        else:
            title = f"{item['IndexNumber']}. {title}"

    if kind == "Episode":
        subtitle = item.get("SeriesName", "")
    else:
        subtitle = str(item.get("ProductionYear") or "")

    return {
        "id": item["Id"],
        "type": card_type,
        "title": title,
        "subtitle": subtitle,
        "image": image_url(server_url, item, max_height, quality, landscape),
        "wide": kind == "Episode",
        "progress": watch_progress(item),
    }


def sort_for_parent(parent_type: str | None) -> tuple[str, str]:
    """ (SortBy, SortOrder): seasons/episodes in natural order, everything else newest first """
    if parent_type in ("Series", "Season"):
        return "ParentIndexNumber,IndexNumber,SortName", "Ascending"
    return "DateCreated", "Descending"
