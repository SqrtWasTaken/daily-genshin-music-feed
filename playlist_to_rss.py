#!/usr/bin/env python3
"""
Build an RSS feed from a YouTube playlist.

The feed's pubDate values use YouTube's playlist-item snippet.publishedAt
timestamp (when the video was added to the playlist), not the video's
original publication date.

Configuration:
    1. Set PLAYLIST_ID below.
    2. Set the YOUTUBE_API_KEY environment variable.
    3. Run: python playlist_to_rss.py

Only the Python standard library is used.
"""

from __future__ import annotations

import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET

from dotenv import load_dotenv
from datetime import datetime, timezone
from email.utils import format_datetime
from pathlib import Path
from typing import Any


# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

# The ID is the value after "list=" in your YouTube playlist URL.
PLAYLIST_ID = "PLPkMLQcgV_GM"

# Keep your API key out of the source file. Set it as an environment variable
# named YOUTUBE_API_KEY instead.
load_dotenv()
YOUTUBE_API_KEY = os.getenv("YOUTUBE_API_KEY")

RSS_TITLE = "sqrt's daily genshin music"
RSS_DESCRIPTION = "Feed for youtube playlist"
RSS_LINK = f"https://www.youtube.com/playlist?list={PLAYLIST_ID}"

# These files are created beside this script.
STATE_FILE_NAME = "playlist_state.json"
RSS_FILE_NAME = "feed.xml"

SCRIPT_DIR = Path(__file__).resolve().parent
STATE_FILE = SCRIPT_DIR / STATE_FILE_NAME
RSS_FILE = SCRIPT_DIR / RSS_FILE_NAME

YOUTUBE_API_URL = "https://www.googleapis.com/youtube/v3/playlistItems"
MAX_RESULTS_PER_PAGE = 50
REQUEST_TIMEOUT_SECONDS = 30



# ---------------------------------------------------------------------------
# YouTube API
# ---------------------------------------------------------------------------

class PlaylistError(Exception):
    """Raised when the playlist cannot be retrieved or parsed."""


def fetch_playlist_items(api_key: str) -> list[dict[str, Any]]:
    """Retrieve every current item in the playlist, following API pages."""
    items: list[dict[str, Any]] = []
    page_token: str | None = None

    while True:
        params = {
            "part": "snippet,contentDetails",
            "playlistId": PLAYLIST_ID,
            "maxResults": MAX_RESULTS_PER_PAGE,
            "key": api_key,
        }
        if page_token:
            params["pageToken"] = page_token

        url = f"{YOUTUBE_API_URL}?{urllib.parse.urlencode(params)}"
        request = urllib.request.Request(
            url,
            headers={"Accept": "application/json"},
        )

        try:
            with urllib.request.urlopen(
                request, timeout=REQUEST_TIMEOUT_SECONDS
            ) as response:
                payload = json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            details = exc.read().decode("utf-8", errors="replace")
            raise PlaylistError(
                f"YouTube API returned HTTP {exc.code}: {details}"
            ) from exc
        except urllib.error.URLError as exc:
            raise PlaylistError(f"Could not reach YouTube: {exc.reason}") from exc
        except json.JSONDecodeError as exc:
            raise PlaylistError("YouTube returned invalid JSON.") from exc

        items.extend(payload.get("items", []))
        page_token = payload.get("nextPageToken")

        if not page_token:
            break

    return items


# ---------------------------------------------------------------------------
# Persistent history
# ---------------------------------------------------------------------------

def load_history(path: Path) -> dict[str, dict[str, Any]]:
    """Load saved playlist entries, keyed by YouTube playlist-item ID."""
    if not path.exists():
        return {}

    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise PlaylistError(f"Cannot read state file {path}: {exc}") from exc

    if not isinstance(data, dict):
        raise PlaylistError(f"State file {path} has an unexpected format.")

    return data


def merge_playlist_items(
    history: dict[str, dict[str, Any]],
    api_items: list[dict[str, Any]],
) -> dict[str, dict[str, Any]]:
    """
    Add newly discovered playlist entries to history and refresh their
    metadata. Entries already in history are retained even if later removed
    from the live playlist.
    """
    for item in api_items:
        playlist_item_id = item.get("id")
        snippet = item.get("snippet") or {}
        resource_id = snippet.get("resourceId") or {}
        video_id = resource_id.get("videoId")

        if not playlist_item_id or not video_id:
            # For example, a deleted or unavailable video may have no video ID.
            continue

        added_at = snippet.get("publishedAt")
        if not added_at:
            # Do not silently substitute the video's original publication date:
            # that would give the RSS feed a misleading addition date.
            raise PlaylistError(
                f"YouTube did not provide an addition timestamp for "
                f"playlist item {playlist_item_id}."
            )

        thumbnails = snippet.get("thumbnails") or {}
        thumbnail_url = (
            (thumbnails.get("high") or {}).get("url")
            or (thumbnails.get("medium") or {}).get("url")
            or (thumbnails.get("default") or {}).get("url")
        )

        history[playlist_item_id] = {
            "playlist_item_id": playlist_item_id,
            "video_id": video_id,
            "title": snippet.get("title") or "Untitled video",
            "description": snippet.get("description") or "",
            "added_at": added_at,
            "video_url": f"https://www.youtube.com/watch?v={video_id}",
            "thumbnail_url": thumbnail_url,
        }

    return history


def save_history(path: Path, history: dict[str, dict[str, Any]]) -> None:
    """Write history atomically to reduce the risk of a partially written file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary_path = path.with_suffix(path.suffix + ".tmp")

    temporary_path.write_text(
        json.dumps(history, ensure_ascii=False, indent=2, sort_keys=True),
        encoding="utf-8",
    )
    temporary_path.replace(path)


# ---------------------------------------------------------------------------
# RSS generation
# ---------------------------------------------------------------------------

def parse_youtube_timestamp(value: str) -> datetime:
    """Parse an ISO-8601 timestamp returned by the YouTube API."""
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise PlaylistError(f"Invalid YouTube timestamp: {value}") from exc

    # RSS dates must represent an unambiguous point in time.
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)

    return parsed.astimezone(timezone.utc)


def build_rss_xml(history: dict[str, dict[str, Any]]) -> bytes:
    """Create an RSS 2.0 document, newest playlist additions first."""
    rss = ET.Element("rss", {"version": "2.0"})
    channel = ET.SubElement(rss, "channel")

    ET.SubElement(channel, "title").text = RSS_TITLE
    ET.SubElement(channel, "description").text = RSS_DESCRIPTION
    ET.SubElement(channel, "link").text = RSS_LINK
    ET.SubElement(channel, "lastBuildDate").text = format_datetime(
        datetime.now(timezone.utc), usegmt=True
    )

    # Sort by the recorded playlist-addition timestamp, newest first.
    entries = sorted(
        history.values(),
        key=lambda entry: parse_youtube_timestamp(entry["added_at"]),
        reverse=True,
    )

    for entry in entries:
        item = ET.SubElement(channel, "item")
        ET.SubElement(item, "title").text = entry["title"]
        ET.SubElement(item, "link").text = entry["video_url"]

        # A stable GUID identifies this playlist entry, including if the same
        # video is added to the playlist more than once.
        guid = ET.SubElement(item, "guid", {"isPermaLink": "false"})
        guid.text = entry["playlist_item_id"]

        added_at = parse_youtube_timestamp(entry["added_at"])
        ET.SubElement(item, "pubDate").text = format_datetime(
            added_at, usegmt=True
        )

        if entry.get("description"):
            ET.SubElement(item, "description").text = entry["description"]

    return ET.tostring(rss, encoding="utf-8", xml_declaration=True)


def write_rss_file(path: Path, xml_data: bytes) -> None:
    """Write the generated feed to disk."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(xml_data)


# ---------------------------------------------------------------------------
# Program entry point
# ---------------------------------------------------------------------------

def main() -> int:
    """Run one update: fetch playlist, merge history, and write the feed."""
    if PLAYLIST_ID == "PASTE_YOUR_PLAYLIST_ID_HERE":
        print("Edit PLAYLIST_ID near the top of this script first.", file=sys.stderr)
        return 1

    if not YOUTUBE_API_KEY:
        print(
            f"Set the \"YOUTUBE_API_KEY\" environment variable before running.",
            file=sys.stderr,
        )
        return 1

    try:
        api_items = fetch_playlist_items(YOUTUBE_API_KEY)
        history = load_history(STATE_FILE)
        previous_count = len(history)

        merge_playlist_items(history, api_items)
        save_history(STATE_FILE, history)

        rss_data = build_rss_xml(history)
        write_rss_file(RSS_FILE, rss_data)

    except (PlaylistError, OSError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    added_count = len(history) - previous_count
    print(f"Playlist items currently returned by YouTube: {len(api_items)}")
    print(f"New entries added to local history: {added_count}")
    print(f"Total entries in RSS history: {len(history)}")
    print(f"RSS feed written to: {RSS_FILE.resolve()}")
    print(f"History saved to: {STATE_FILE.resolve()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
