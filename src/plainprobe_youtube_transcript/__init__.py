"""YouTube transcripts for servers that YouTube blocks. Same fetch() call as youtube-transcript-api."""
from __future__ import annotations

import json
import os
import re
import urllib.error
import urllib.request
from dataclasses import asdict, dataclass
from typing import Iterable, Iterator, Sequence
from urllib.parse import parse_qs, urlsplit

__version__ = "0.1.0"
ENDPOINT = "https://api.apify.com/v2/acts/plainprobe~youtube-transcript-ai/run-sync-get-dataset-items"
MAX_VIDEOS = 50
_ID = re.compile(r"[\w-]{11}", re.ASCII)


class YouTubeTranscriptApiException(Exception):
    """Base class. `retryable` is True when the same call may work later."""

    def __init__(self, message, video_id=None, status=None, code=None, retryable=False):
        super().__init__(message)
        self.video_id, self.status, self.code, self.retryable = video_id, status, code, retryable


class CouldNotRetrieveTranscript(YouTubeTranscriptApiException):
    """This video gave no transcript."""


class InvalidVideoId(CouldNotRetrieveTranscript):
    pass


class TranscriptsDisabled(CouldNotRetrieveTranscript):
    """The video has no captions."""


class NoTranscriptFound(CouldNotRetrieveTranscript):
    """The video has captions, but not in the languages asked for."""


class VideoUnavailable(CouldNotRetrieveTranscript):
    """Private, removed or members-only."""


class AgeRestricted(VideoUnavailable):
    pass


class RequestBlocked(CouldNotRetrieveTranscript):
    """YouTube refused the hosted service too. Try later."""


class ServiceError(YouTubeTranscriptApiException):
    """Apify refused or did not answer: token, credit, network, timeout."""


_ERRORS = {
    "no_captions": TranscriptsDisabled,
    "language_unavailable": NoTranscriptFound,
    "private": VideoUnavailable,
    "unavailable": VideoUnavailable,
    "members_only": VideoUnavailable,
    "age_restricted": AgeRestricted,
    "blocked": RequestBlocked,
}


@dataclass
class FetchedTranscriptSnippet:
    text: str
    start: float
    duration: float


@dataclass
class FetchedTranscript:
    snippets: list[FetchedTranscriptSnippet]
    video_id: str
    language: str
    language_code: str
    is_generated: bool

    def __iter__(self) -> Iterator[FetchedTranscriptSnippet]:
        return iter(self.snippets)

    def __getitem__(self, index):
        return self.snippets[index]

    def __len__(self) -> int:
        return len(self.snippets)

    def to_raw_data(self) -> list[dict]:
        return [asdict(s) for s in self.snippets]


def get_video_id(video: str) -> str:
    """The ID in a link to one video. Playlists and channels are refused: they could return many paid videos."""
    value = str(video or "").strip()
    if _ID.fullmatch(value):
        return value
    try:
        url = urlsplit(value if re.match(r"https?://", value, re.I) else "https://" + value)
        host = re.sub(r"^(www|m|music)\.", "", (url.hostname or "").lower())
    except ValueError:
        host = ""
    found = ""
    if host == "youtu.be":
        found = url.path.strip("/").split("/")[0]
    elif host in ("youtube.com", "youtube-nocookie.com"):
        parts = [p for p in url.path.split("/") if p]
        if len(parts) > 1 and parts[0] in ("shorts", "embed", "live", "v"):
            found = parts[1]
        else:
            found = parse_qs(url.query).get("v", [""])[0]
    if _ID.fullmatch(found):
        return found
    raise InvalidVideoId(f"Not a YouTube video link or ID: {value[:100]}", code="INVALID_INPUT")


class YouTubeTranscriptApi:
    def __init__(self, token: str | None = None, timeout: float = 300):
        self._token = token
        self._timeout = timeout

    def fetch(self, video_id: str, languages: Iterable[str] = ("en",)) -> FetchedTranscript:
        """One video, ID or link. `languages` is ordered by preference, as in youtube-transcript-api."""
        result = self.fetch_many([video_id], languages)[0]
        if isinstance(result, Exception):
            raise result
        return result

    def fetch_many(self, video_ids: Sequence[str], languages: Iterable[str] = ("en",)) -> list[FetchedTranscript | YouTubeTranscriptApiException]:
        """1 to 50 videos in one call. One item per input, in order: a transcript, or the exception for that video."""
        if isinstance(video_ids, str) or not 1 <= len(video_ids) <= MAX_VIDEOS:
            raise ValueError(f"Pass a list of 1 to {MAX_VIDEOS} videos.")
        languages = [languages] if isinstance(languages, str) else list(languages)
        if not languages:
            raise ValueError("Pass at least one language code.")
        ids = [get_video_id(v) for v in video_ids]
        records = {r.get("videoId"): r for r in self._call(list(dict.fromkeys(ids)), languages)}
        return [_convert(i, records.get(i)) for i in ids]

    def _call(self, ids, languages):
        token = self._token or os.environ.get("APIFY_TOKEN")
        if not token:
            raise ServiceError("No Apify token. Pass token= or set APIFY_TOKEN.", code="NO_TOKEN")
        cap = f"{0.01 + 0.002 * len(ids):.3f}"  # spending limit of this call, in USD
        body = {"videos": ids, "preferredLanguages": languages, "languageFallback": False,
                "cleanText": False, "includeSegments": True, "includeChunks": False}
        request = urllib.request.Request(
            f"{ENDPOINT}?maxTotalChargeUsd={cap}", data=json.dumps(body).encode(), method="POST",
            headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json",
                     "User-Agent": f"plainprobe-youtube-transcript/{__version__}"})
        try:
            with urllib.request.urlopen(request, timeout=self._timeout) as response:
                data = json.load(response)
        except urllib.error.HTTPError as error:
            try:
                detail = json.load(error)["error"]
            except Exception:
                detail = {}
            raise ServiceError(f"Apify answered {error.code}: {detail.get('message') or error.reason}",
                               code=detail.get("type") or f"HTTP_{error.code}",
                               retryable=error.code == 429 or error.code >= 500) from error
        except OSError as error:  # URLError, timeouts and dropped connections
            raise ServiceError(f"Could not get an answer from Apify: {error}", code="NETWORK", retryable=True) from error
        except ValueError as error:
            raise ServiceError("Apify answered without valid JSON.", code="BAD_RESPONSE", retryable=True) from error
        if not isinstance(data, list):
            raise ServiceError("Unexpected answer from Apify.", code="BAD_RESPONSE", retryable=True)
        return data


def _convert(video_id, record):
    if record is None:
        return ServiceError(f"No result for video {video_id}.", video_id, code="NO_RESULT", retryable=True)
    status = record.get("status")
    if status == "ok":
        code = record.get("language") or ""
        return FetchedTranscript(
            [FetchedTranscriptSnippet(s["text"], s["start"], s["dur"]) for s in record.get("segments") or []],
            video_id, record.get("languageName") or code, code, record.get("captionType") == "auto")
    error = record.get("error") or {}
    return _ERRORS.get(status, CouldNotRetrieveTranscript)(
        error.get("message") or f"Video {video_id}: {status}", video_id, status, error.get("code"),
        status in ("blocked", "error"))
