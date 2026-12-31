"""免费源异常恢复、跨入口一致性和用户选择。全部使用合成响应，不触网。"""
import json
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import httpx
import pytest

from ivyea_translate import free_engine as fe
from ivyea_translate import local_model, translator
from ivyea_translate.config import Config
from ivyea_translate.llm import LLMError
from ivyea_translate.translation_guard import PROBE_TEXT, InvalidTranslation

GOOD = "会议九点开始。"
NOTICE = "You're using an older version of DeepL.\n\n您正在使用旧版本的 DeepL。"


@pytest.fixture
def sources(monkeypatch):
    answers = {"google": NOTICE, "transmart": GOOD, "bing": "备用译文"}
    calls = []

    def make(name):
        def translate(text, target):
            calls.append((name, text, target))
            reply = answers[name]
            if isinstance(reply, Exception):
                raise reply
            if callable(reply):
                return reply(text, target)
            return reply
        return translate

    monkeypatch.setattr(fe, "_ENGINES", [(name, make(name)) for name in answers])
    monkeypatch.setattr(fe, "free_engine", fe.FreeEngine())
    return fe.free_engine, answers, calls


def test_old_preferences_and_test_settings_are_isolated(tmp_path, sources):
    eng, _, calls = sources
    path = tmp_path / "config.json"
    path.write_text(json.dumps({"free_engine": {"preferred": "deepl"},
                                "translate": {"style": "formal"}}))
    cfg = Config(path)
    assert cfg.get("free_engine.preferred") == ""
    assert cfg.get("translate.style") == "formal"
    assert cfg.get("free_engine.enabled") == list(fe.FREE_PROVIDERS)
    cfg.set("deepl.api_key", "unused:fx")
    assert fe.resolve_engine(cfg) is eng
    draft = cfg.snapshot()
    draft.set("free_engine.enabled", ["transmart"])
    assert "腾讯" in fe.resolve_engine(draft, for_test=True).test_connection()
    assert eng.prewarm_provider() == "google"
    assert calls == [("transmart", PROBE_TEXT, "zh-CN")]
    cfg.set("translate.engine", "deepl")
    official = fe.resolve_engine(cfg)
    assert translator.is_direct_engine(official) and not fe.uses_free_engine(cfg)
    assert official.base_url == "https://api-free.deepl.com"
    assert "unused" not in str(translator.cache_key_for(official, "en", "general", "test"))
    cfg.set("deepl.api_key", "")
    with pytest.raises(LLMError, match="DeepL API Key"):
        fe.resolve_engine(cfg)


@pytest.mark.parametrize("bad", [NOTICE, "429 Too Many Requests", "<html>Forbidden</html>",
                                  "Please complete the CAPTCHA", " ", None])
def test_fake_success_never_wins_or_becomes_preferred(sources, bad):
    eng, answers, calls = sources
    answers["google"] = bad
    eng.preferred = "google"
    assert eng.translate("input", "zh-CN") == GOOD
    assert eng.preferred == "transmart"
    assert [c[0] for c in calls] == ["google", "transmart"]
    assert eng._cooldown["google"] > time.monotonic()
    assert eng.translate("new", "zh-CN") == GOOD
    assert calls[-1][0] == "transmart"


def test_priority_disabled_and_unsupported_never_receive_content(tmp_path, sources):
    eng, answers, calls = sources
    cfg = Config(tmp_path / "a.json")
    cfg.set("free_engine.enabled", ["transmart", "bing"])
    cfg.set("free_engine.priority", "transmart")
    eng.configure(cfg)
    eng.preferred = "bing"
    assert eng.prewarm_provider() == "transmart"
    assert eng.translate("one", "zh-TW") == answers["bing"]
    assert eng.translate("two", "zh-CN") == GOOD
    assert [c[0] for c in calls] == ["bing", "transmart"]
    assert not eng._cooldown
    scope = translator.cache_key_for(eng, "zh-CN", "general", "hello")
    cfg.set("free_engine.enabled", [])
    eng.configure(cfg)
    assert eng.prewarm_provider() is eng.preferred is None
    with pytest.raises(LLMError, match="未启用"):
        eng.translate("secret", "en")
    assert len(calls) == 2
    assert scope != translator.cache_key_for(eng, "zh-CN", "general", "hello")


def test_strict_health_check_recovers_only_selected_sources(sources):
    eng, answers, calls = sources
    answers["google"] = "其他无关内容"
    results = eng.check_health(["google", "transmart", "deepl"])
    assert "异常" in results["google"] and results["transmart"].startswith("正常")
    assert set(results) == {"google", "transmart"}
    assert all(text == PROBE_TEXT and lang == "zh-CN" for _, text, lang in calls)
    assert eng._cooldown.keys() == {"google"}
    answers["google"] = GOOD
    assert eng.check_health(["google"])["google"].startswith("正常")
    assert not eng._cooldown
    assert eng.preferred is None


def test_test_connection_rejects_meaningless_reply_without_using_local(sources, tmp_path, monkeypatch):
    eng, answers, _ = sources
    answers["google"] = PROBE_TEXT
    cfg = Config(tmp_path / "a.json")
    cfg.set("free_engine.enabled", ["google"])
    monkeypatch.setattr(local_model, "installed_model", lambda: "demo")
    with pytest.raises(LLMError):
        fe.resolve_engine(cfg, for_test=True).test_connection()
    assert not eng._cooldown


def test_all_down_wait_and_recovery_checks_fixed_sample_first(sources, tmp_path):
    eng, answers, calls = sources
    cfg = Config(tmp_path / "a.json")
    cfg.set("free_engine.enabled", ["google"])
    eng.configure(cfg)
    answers["google"] = httpx.ReadTimeout("fake network error")
    with pytest.raises(LLMError):
        eng.translate("first", "en")
    with pytest.raises(LLMError):
        eng.translate("no resending", "en")
    assert calls == [("google", "first", "en")]
    eng._cooldown["google"] = time.monotonic() - 1
    answers["google"] = "非空但错误"
    with pytest.raises(LLMError):
        eng.translate("second", "en")
    assert calls[1:] == [("google", PROBE_TEXT, "zh-CN")]
    eng._cooldown["google"] = time.monotonic() - 1
    answers["google"] = lambda text, target: GOOD if text == PROBE_TEXT else "Recovered"
    assert eng.translate("third", "en") == "Recovered"
    assert calls[-2:] == [("google", PROBE_TEXT, "zh-CN"), ("google", "third", "en")]
    assert not eng._cooldown and not eng._failures


def test_only_one_recovery_in_flight(sources, tmp_path):
    eng, answers, calls = sources
    cfg = Config(tmp_path / "a.json")
    cfg.set("free_engine.priority", "google")
    eng.configure(cfg)
    eng._cooldown["google"] = time.monotonic() - 1
    paused, resume = threading.Event(), threading.Event()

    def probe(text, target):
        if text == PROBE_TEXT:
            paused.set()
            resume.wait(3)
        return GOOD

    answers["google"] = probe
    with ThreadPoolExecutor(1) as pool:
        first = pool.submit(eng.translate, "one", "zh-CN", stagger_s=5)
        assert paused.wait(2)
        try:
            assert eng.translate("two", "zh-CN") == GOOD
        finally:
            resume.set()
        assert first.result(timeout=3) == GOOD
    assert [c[:2] for c in calls] == [
        ("google", PROBE_TEXT), ("transmart", "two"), ("google", "one")]


def test_late_bad_reply_is_quarantined_without_changing_winner(sources):
    eng, answers, _ = sources
    release = threading.Event()

    def late(*args):
        release.wait(2)
        return NOTICE

    answers["google"] = late
    try:
        assert eng.translate("first", "en", stagger_s=0.02) == GOOD
    finally:
        release.set()
    end = time.monotonic() + 2
    while "google" not in eng._cooldown and time.monotonic() < end:
        time.sleep(0.005)
    assert "google" in eng._cooldown and eng.preferred == "transmart"


@pytest.mark.parametrize("mode", ["free", "auto"])
def test_installed_offline_fallback_never_bills_or_calls_disabled(mode, tmp_path, sources, monkeypatch):
    eng, answers, calls = sources
    cfg = Config(tmp_path / "a.json")
    cfg.set("translate.engine", mode)
    cfg.set("free_engine.enabled", ["google"])
    cfg.set("deepl.api_key", "not-selected")
    monkeypatch.setattr(local_model, "installed_model", lambda: "demo")
    local_calls = []

    class Local:
        def chat(self, messages):
            local_calls.append(messages)
            return "本机译文"

    monkeypatch.setattr(local_model, "local_client", Local)
    resolved = fe.resolve_engine(cfg)
    assert resolved.translate("hello", "zh-CN") == "本机译文"
    assert len(calls) == len(local_calls) == 1
    cfg.set("free_engine.enabled", [])
    assert fe.resolve_engine(cfg).translate("hello", "zh-CN") == "本机译文"
    assert len(calls) == 1
    with pytest.raises(LLMError, match="取消"):
        resolved.translate("hello", "zh-CN", should_abort=lambda: True)
    assert len(local_calls) == 2


@pytest.mark.parametrize("bad", [[], [[["", "b"]]], [[[NOTICE, "b"]]], [[["OK", "b"], ["429 Too Many Requests", "c"]]]])
def test_bad_google_chunk_rejects_entire_document(monkeypatch, bad):
    def serve(req):
        return httpx.Response(200, json=[[["一", "a"]]] if req.url.params["q"].startswith("a") else bad)

    with httpx.Client(transport=httpx.MockTransport(serve)) as client:
        monkeypatch.setattr(fe, "_shared_client", lambda: client)
        with pytest.raises(InvalidTranslation):
            fe._google_translate("a" * 700 + "\n" + "b" * 700, "zh-CN")


def test_cache_and_workers_reject_bad_direct_output(qapp):
    class Direct:
        is_direct = True
        base_url = "https://example.invalid"
        model = "demo"

        def translate(self, *args, **kwargs):
            return NOTICE

    client = Direct()
    text = "cache and display safety"
    key = translator.cache_key_for(client, "zh-CN", "general", text)
    translator.cache_put(key, NOTICE)
    assert key not in translator._CACHE
    translator._CACHE[key] = NOTICE
    assert translator.cache_get(key) is None and key not in translator._CACHE
    worker = translator.TranslateWorker(client, text, "zh-CN", "general")
    displayed, errors = [], []
    worker.chunk.connect(displayed.append)
    worker.finished_ok.connect(displayed.append)
    worker.failed.connect(errors.append)
    worker.run()
    pt = translator.ParagraphTranslator(client, "zh-CN", "general")
    pt.done.connect(lambda i, s: displayed.append(s))
    pt.failed.connect(lambda i, s: errors.append(s))
    pt._run_one(0, text, key)
    pt.cancel()
    blocks = translator.BlockTranslateWorker(client, [text], "zh-CN", "general")
    blocks.block_done.connect(lambda i, s: displayed.append(s))
    blocks.block_failed.connect(lambda i, s: errors.append(s))
    blocks.run()
    assert not displayed and len(errors) == 3
    assert "DeepL" not in "".join(errors)
    assert translator.cache_get(key) is None



def test_abandoned_probe_does_not_forward_source(sources):
    eng, answers, calls = sources
    eng._cooldown["google"] = time.monotonic() - 1
    started, release = threading.Event(), threading.Event()

    def recover(text, target):
        started.set()
        release.wait(2)
        return GOOD

    answers["google"] = recover
    try:
        assert eng.translate("do not resend", "zh-CN", stagger_s=0.05) == GOOD
        assert started.is_set()
    finally:
        release.set()
    deadline = time.monotonic() + 3
    while eng._probing and time.monotonic() < deadline:
        time.sleep(0.005)
    assert not eng._probing
    assert calls == [("google", PROBE_TEXT, "zh-CN"), ("transmart", "do not resend", "zh-CN")]


def test_probe_shows_only_safe_status_code(sources):
    eng, answers, _ = sources
    req = httpx.Request("GET", "https://example.invalid/?q=private-text")
    answers["bing"] = httpx.HTTPStatusError("private-message", request=req, response=httpx.Response(401))
    msg = eng.check_health(["bing"])["bing"]
    assert "HTTP 401" in msg and "private" not in msg
