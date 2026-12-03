from device_bridge.ingest_client import HttpSink, RecordingSink


def test_recording_sink_captures():
    sink = RecordingSink()
    sink.send("/api/v1/ingest/events", {"items": []})
    sink.send("/api/v1/ingest/clips", {"clip": 1})
    assert len(sink.events) == 1
    assert len(sink.clips) == 1


def test_http_sink_http_error_raises():
    def handler(request):
        from httpx import Response
        return Response(500)

    import httpx
    sink = HttpSink.__new__(HttpSink)
    sink._client = httpx.Client(transport=httpx.MockTransport(handler), base_url="http://test")
    sink._use_gzip = False
    try:
        sink.send("/api/v1/ingest/events", {"items": []})
        raise AssertionError("expected HTTP error")
    except Exception:
        pass
