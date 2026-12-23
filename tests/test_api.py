import io
import json
import urllib.error

import pytest

import plainprobe_youtube_transcript as m

A, B = "jNQXAC9IVRw", "dQw4w9WgXcQ"


def ok(i):
    return {"videoId": i, "status": "ok", "language": "en", "languageName": "English", "captionType": "auto",
            "segments": [{"start": 1.2, "dur": 2.16, "text": "hello"}]}


@pytest.fixture
def net(monkeypatch):
    calls = []

    def install(answer):
        def urlopen(request, timeout):
            calls.append(request)
            if isinstance(answer, Exception):
                raise answer
            return io.BytesIO(answer if isinstance(answer, bytes) else json.dumps(answer).encode())
        monkeypatch.setattr(m.urllib.request, "urlopen", urlopen)
        return calls
    return install


api = m.YouTubeTranscriptApi(token="x")


def test_same_shape(net):
    calls = net([ok(A)])
    t = api.fetch(A)
    assert t.to_raw_data() == [{"text": "hello", "start": 1.2, "duration": 2.16}]
    assert (t.language, t.language_code, t.is_generated, len(t), t[0].text) == ("English", "en", True, 1, "hello")
    assert calls[0].full_url.endswith("maxTotalChargeUsd=0.012") and calls[0].get_header("Authorization") == "Bearer x"
    sent = json.loads(calls[0].data)
    assert sent["preferredLanguages"] == ["en"] and sent["languageFallback"] is False


def test_languages(net):
    calls = net([ok(A)])
    api.fetch(A, languages=["de", "en"])
    api.fetch(A, languages="de")
    assert [json.loads(c.data)["preferredLanguages"] for c in calls] == [["de", "en"], ["de"]]
    with pytest.raises(ValueError):
        api.fetch(A, languages=[])


@pytest.mark.parametrize("link", [A, f" {A} ", f"https://www.youtube.com/watch?v={A}&list=PL1", f"youtu.be/{A}?si=x",
                                  f"https://m.youtube.com/shorts/{A}", f"https://www.youtube-nocookie.com/embed/{A}"])
def test_links(link):
    assert m.get_video_id(link) == A


@pytest.mark.parametrize("link", ["", None, "@veritasium", "https://www.youtube.com/playlist?list=PLZHQObOWTQDN", "http://[",
                                  "https://www.youtube.com/@veritasium", f"https://youtube.com.evil.example/watch?v={A}"])
def test_refused_before_any_call(net, link):
    calls = net([])
    with pytest.raises(m.InvalidVideoId):
        api.fetch(link)
    assert not calls


@pytest.mark.parametrize("status,cls,retry", [("no_captions", m.TranscriptsDisabled, False), ("blocked", m.RequestBlocked, True),
                                              ("language_unavailable", m.NoTranscriptFound, False),
                                              ("age_restricted", m.AgeRestricted, False), ("private", m.VideoUnavailable, False),
                                              ("new_one", m.CouldNotRetrieveTranscript, False)])
def test_errors(net, status, cls, retry):
    net([{"videoId": A, "status": status, "error": {"code": "C", "message": "why"}}])
    with pytest.raises(cls) as e:
        api.fetch(A)
    assert type(e.value) is cls and (str(e.value), e.value.status, e.value.retryable) == ("why", status, retry)


def test_many(net):
    calls = net([ok(B), {"videoId": A, "status": "no_captions"}])
    r = api.fetch_many([A, B, B])
    assert json.loads(calls[0].data)["videos"] == [A, B]
    assert isinstance(r[0], m.TranscriptsDisabled) and r[1].video_id == r[2].video_id == B
    for bad in ([], [A] * 51, A):
        with pytest.raises(ValueError):
            api.fetch_many(bad)


def test_service_errors(net, monkeypatch):
    for answer, code, retry in [
        (urllib.error.HTTPError("u", 401, "Unauthorized", {}, io.BytesIO(b'{"error":{"type":"bad-token","message":"no"}}')), "bad-token", False),
        (urllib.error.HTTPError("u", 502, "Bad Gateway", {}, io.BytesIO(b"<html>")), "HTTP_502", True),
        (TimeoutError("slow"), "NETWORK", True), (b"<html>", "BAD_RESPONSE", True), ({}, "BAD_RESPONSE", True), ([], "NO_RESULT", True)]:
        net(answer)
        with pytest.raises(m.ServiceError) as e:
            api.fetch(A)
        assert (e.value.code, e.value.retryable) == (code, retry)
    monkeypatch.delenv("APIFY_TOKEN", raising=False)
    with pytest.raises(m.ServiceError, match="No Apify token"):
        m.YouTubeTranscriptApi().fetch(A)
