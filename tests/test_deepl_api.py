"""DeepL API 契约测试。所有请求都由内存中的 MockTransport 接收。"""
import json

import httpx
import pytest

from ivyea_translate import deepl_api
from ivyea_translate.config import LANGUAGES
from ivyea_translate.deepl_api import DeepLClient
from ivyea_translate.llm import LLMError
from ivyea_translate.translation_guard import PROBE_TEXT

_SECRET = "example-only-test-key"
_PRIVATE = "test-only-private-text"


def _reply(text):
    return httpx.Response(200, json={"translations": [{"text": text}]})


@pytest.fixture
def endpoint(monkeypatch):
    class Requests(list):
        def reply(self, request):
            return _reply("会议九点开始。")

        def __call__(self, request):
            self.append(request)
            return self.reply(request)

    requests = Requests()
    with httpx.Client(transport=httpx.MockTransport(requests), follow_redirects=True) as client:
        monkeypatch.setattr(deepl_api, "_http_client", lambda _: client)
        yield requests


@pytest.mark.parametrize("key,host", [
    (_SECRET + ":fx", "api-free.deepl.com"),
    (_SECRET, "api.deepl.com"),
])
def test_official_endpoints_and_private_auth(endpoint, key, host):
    client = DeepLClient(f" {key} ")
    assert client.is_direct and not getattr(client, "is_free", False)
    assert client.translate(PROBE_TEXT, "zh-TW") == "会议九点开始。"
    assert len(endpoint) == 1
    req = endpoint[0]
    assert req.method == "POST" and str(req.url) == f"https://{host}/v2/translate"
    assert req.headers["authorization"] == f"DeepL-Auth-Key {key}"
    assert req.headers["content-type"] == "application/json"
    assert json.loads(req.content) == {"text": [PROBE_TEXT], "target_lang": "ZH-HANT"}
    assert key not in repr(client) + repr(req.headers)
    assert req.extensions["timeout"]["connect"] > 0


def test_all_configured_languages_have_target_mapping(endpoint):
    client = DeepLClient(_SECRET)
    mapped = {}
    for code, _ in LANGUAGES:
        client.translate("hello", code)
        mapped[code] = json.loads(endpoint[-1].content)["target_lang"]
    assert mapped == {
        "zh-CN": "ZH-HANS", "zh-TW": "ZH-HANT", "en": "EN-US", "pt": "PT-PT",
        **{code: code.upper() for code in ("ja", "ko", "fr", "de", "es", "ru", "it", "ar", "vi", "th")},
    }


def test_reject_invalid_input_without_network(endpoint):
    for value in ["", None, "  ", "fake\r\ninvalid:header", "带空格 key"]:
        with pytest.raises(LLMError, match="API Key"):
            DeepLClient(value)
    client = DeepLClient(_SECRET)
    with pytest.raises(LLMError, match="目标语言"):
        client.translate("x", "unknown")
    assert client.translate("    \t", "en") == ""
    assert not endpoint


def test_long_text_boundaries_control_chars_and_unicode(endpoint):
    endpoint.reply = lambda r: _reply(json.loads(r.content)["text"][0])
    text = "  首段\r\n" + "你😀" * 25000 + "\n\n" + "\x01" * 35000 + " end   "
    assert DeepLClient(_SECRET).translate(text, "en") == text
    assert len(endpoint) > 1
    assert all(0 < len(r.content) <= 128 * 1024 for r in endpoint)


def test_cancellation_stops_further_billable_requests(endpoint):
    engine = DeepLClient(_SECRET)
    with pytest.raises(LLMError, match="已取消"):
        engine.translate("one", "en", should_abort=lambda: True)
    assert not endpoint
    with pytest.raises(LLMError, match="已取消"):
        engine.translate("a" * 100000, "en", should_abort=lambda: bool(endpoint))
    assert len(endpoint) == 1


@pytest.mark.parametrize("code,hint", [
    (400, "目标语言"), (403, "API Key"), (413, "过长"), (429, "频繁"),
    (456, "额度"), (503, "暂时"), (307, "HTTP 307"),
])
def test_http_error_never_forwards_key_or_replays_request(endpoint, code, hint):
    endpoint.reply = lambda _: httpx.Response(
        code, headers={"location": "https://example.invalid/untrusted"},
        json={"message": _SECRET + _PRIVATE},
    )
    with pytest.raises(LLMError, match=hint) as exc:
        DeepLClient(_SECRET).translate(_PRIVATE, "zh-CN")
    assert _SECRET not in str(exc.value) and _PRIVATE not in str(exc.value)
    assert len(endpoint) == 1


@pytest.mark.parametrize("error", [
    httpx.ReadTimeout, httpx.ConnectError, httpx.InvalidURL, OSError, RuntimeError,
])
def test_network_exception_is_sanitized(endpoint, error):
    def fail(request):
        raise error(_SECRET + _PRIVATE)

    endpoint.reply = fail
    with pytest.raises(LLMError) as exc:
        DeepLClient(_SECRET).translate(_PRIVATE, "zh-CN")
    assert _SECRET not in str(exc.value) and _PRIVATE not in str(exc.value)
    assert len(endpoint) == 1


@pytest.mark.parametrize("reply", [
    httpx.Response(200, text=_SECRET + _PRIVATE),
    httpx.Response(200, json={"translations": []}),
    httpx.Response(200, json={"translations": [{"text": "1"}, {"text": "2"}]}),
    _reply(None), _reply(""), _reply(_SECRET),
    _reply("You're using an older version of DeepL. To continue using the app, "
           "please update to the latest version."),
])
def test_invalid_translation_is_never_reported_as_success(endpoint, reply):
    endpoint.reply = lambda _: reply
    with pytest.raises(LLMError) as exc:
        DeepLClient(_SECRET).translate(_PRIVATE, "zh-CN")
    assert _SECRET not in str(exc.value) and _PRIVATE not in str(exc.value)


def test_connection_checks_actual_probe_result(endpoint):
    client = DeepLClient(_SECRET)
    assert "正常" in client.test_connection()
    assert json.loads(endpoint[0].content) == {"text": [PROBE_TEXT], "target_lang": "ZH-HANS"}
    endpoint.reply = lambda _: _reply("这是一条无关的消息")
    with pytest.raises(LLMError):
        client.test_connection()
