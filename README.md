# plainprobe-youtube-transcript

YouTube transcripts for Python code that runs **on a server YouTube blocks**. Same `fetch()` call and same result as the free [`youtube-transcript-api`](https://pypi.org/project/youtube-transcript-api/). No dependencies.

**This package is free, the service behind it is paid.** It calls our Actor [`plainprobe/youtube-transcript-ai`](https://apify.com/plainprobe/youtube-transcript-ai) on Apify with your own Apify token: $0.002 per transcript on the free Apify plan, and the first 100 transcripts of each Apify account are free until 31 January 2027. Videos without a transcript, private or blocked are not charged.

## Do you need it?

- `youtube-transcript-api` works where your code runs: keep it, it is free.
- You get `RequestBlocked` or `IpBlocked` on a server: this package is for you.
- You already pay for rotating proxies: `youtube-transcript-api` accepts them directly.

## Use it

```bash
pip install "git+https://github.com/Plainprobe/youtube-transcript-python"
```

The package is not on PyPI yet. Without git, install `https://github.com/Plainprobe/youtube-transcript-python/archive/refs/heads/main.zip` instead.

Create a token in the [Apify Console](https://console.apify.com/settings/integrations) and set it as `APIFY_TOKEN`.

```python
from plainprobe_youtube_transcript import YouTubeTranscriptApi

transcript = YouTubeTranscriptApi().fetch("jNQXAC9IVRw", languages=["en"])
print(transcript.language_code, transcript[0])
# en FetchedTranscriptSnippet(text='All right, so here we are, in front of the elephants', start=1.2, duration=2.16)
```

### Free library first, this one only when it is blocked

```python
from requests.exceptions import RetryError
from youtube_transcript_api import RequestBlocked, YouTubeTranscriptApi as Direct
from plainprobe_youtube_transcript import YouTubeTranscriptApi as Hosted

def get_transcript(video_id, languages=("en",)):
    try:
        return Direct().fetch(video_id, languages=languages)
    except (RequestBlocked, RetryError):  # RetryError: HTTP 429 behind a Webshare proxy
        return Hosted().fetch(video_id, languages=languages)
```

### Several videos

One call for up to 50 videos is much faster than 50 calls. A video that fails gives its exception as a value and does not stop the others.

```python
for result in YouTubeTranscriptApi().fetch_many(["jNQXAC9IVRw", "aaaaaaaaaaa"]):
    if isinstance(result, Exception):
        print(result.video_id, type(result).__name__, result)
    else:
        print(result.video_id, len(result), "lines")
# jNQXAC9IVRw 6 lines
# aaaaaaaaaaa VideoUnavailable This video is unavailable (removed, deleted or never existed).
```

## Exceptions

All extend `YouTubeTranscriptApiException`, with `video_id`, `status`, `code` and `retryable`. The names follow `youtube-transcript-api`, but they are this package's own classes: import them from here.

| Class | When |
|---|---|
| `TranscriptsDisabled` | The video has no captions |
| `NoTranscriptFound` | No captions in the languages you asked for |
| `VideoUnavailable`, `AgeRestricted` | Private, removed, members-only, or age-restricted |
| `RequestBlocked` | YouTube blocked the hosted service as well. Try later |
| `ServiceError` | Apify refused or did not answer: token, credit, network |

## Good to know

- **It is slower than a direct request**: each call starts a run on Apify. In our tests the same request took from 7 to 69 seconds. Use it in a background job, and store the result.
- Only `fetch()` is covered. There is no `list()`, no translation and no `preserve_formatting`.
- It reads captions that exist. It does not transcribe audio.
- Each call has a spending limit: $0.01 plus $0.002 per video. `YouTubeTranscriptApi(timeout=300)` sets how long to wait; a run may still finish on Apify after that, and be charged.
- Only single videos are accepted. For channels, playlists and searches, call [the Actor](https://apify.com/plainprobe/youtube-transcript-ai) directly.
- Your video IDs go to Apify and nowhere else. Transcripts belong to their authors: check your right to reuse them.

Not affiliated with YouTube, nor with the author of `youtube-transcript-api`. MIT license.
