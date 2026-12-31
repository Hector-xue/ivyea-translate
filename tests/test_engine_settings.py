"""引擎管理和连接测试的 UI 回归，使用隔离配置与内存桩。"""
import json
import threading
import time

import pytest
from PySide6.QtWidgets import QLineEdit

from ivyea_translate import free_engine as fe
from ivyea_translate.config import Config
from ivyea_translate.ui.main_window import MainWindow


@pytest.fixture
def window(qapp, tmp_path):
    win = MainWindow(Config(tmp_path / "c.json"))
    win.resize(600, 530)
    win.tabs.setCurrentIndex(3)
    win.show()
    qapp.processEvents()
    yield win
    win.really_quit = True
    win.close()


def _wait(qapp, predicate):
    end = time.monotonic() + 4
    while not predicate():
        qapp.processEvents()
        assert time.monotonic() < end
        time.sleep(0.01)


def _fits(qapp, win):
    qapp.processEvents()
    scroll = win.tabs.currentWidget()
    assert scroll.widget().minimumSizeHint().width() <= scroll.viewport().width()
    assert scroll.widget().width() <= scroll.viewport().width()


def test_free_controls_preserve_user_selection_and_explicit_empty_list(window, qapp):
    w = window
    assert w.free_manage_btn.isVisible()
    assert not w.free_priority_combo.isVisible()
    w.free_manage_btn.click()
    assert w.free_priority_combo.isVisible()
    assert list(w.free_checks) == ["google", "transmart", "bing"]
    w.free_checks["bing"].click()
    assert w.free_priority_combo.findData("bing") < 0
    w._select_combo_data(w.free_priority_combo, "transmart")
    w._on_save_settings()
    saved = Config(w.cfg.path)
    assert saved.get("free_engine.enabled") == ["google", "transmart"]
    assert saved.get("free_engine.priority") == "transmart"
    reopened = MainWindow(saved)
    assert reopened.free_priority_combo.currentData() == "transmart"
    assert not reopened.free_checks["bing"].isChecked()
    reopened.really_quit = True
    reopened.close()
    w.free_checks["transmart"].click()
    assert w.free_priority_combo.currentData() == ""
    w.free_checks["google"].click()
    assert not w.free_check_btn.isEnabled()
    assert not w.free_priority_combo.isEnabled()
    w._on_save_settings()
    assert Config(w.cfg.path).get("free_engine.enabled") == []
    _fits(qapp, w)


def test_free_health_only_checks_selection_and_never_sends_editor_content(window, qapp, monkeypatch):
    w = window
    w.free_manage_btn.click()
    w.source_edit.setPlainText("仅供本地测试的输入")
    w.free_checks["transmart"].click()
    received = []
    ready = threading.Event()

    def fake_health(names):
        received.append((names, threading.current_thread()))
        ready.wait(3)
        return {"google": "正常 · 70 ms", "bing": "失败 · " + "请求超时" * 16}

    monkeypatch.setattr(fe.free_engine, "check_health", fake_health)
    w.free_check_btn.click()
    assert not w.free_check_btn.isEnabled()
    assert not w.free_checks["bing"].isEnabled()
    ready.set()
    _wait(qapp, w.free_check_btn.isEnabled)
    assert received[0][0] == ["google", "bing"]
    assert received[0][1] is not threading.current_thread()
    assert w.free_status["transmart"].text() == "已关闭"
    assert w.free_status["google"].text().startswith("正常")
    assert "超时" in w.free_status["bing"].text()
    assert w.free_checks["bing"].isEnabled()
    assert w.cfg.get("free_engine.enabled") == ["google", "transmart", "bing"]
    _fits(qapp, w)

    def broken(names):
        raise RuntimeError("不应显示原始错误")

    monkeypatch.setattr(fe.free_engine, "check_health", broken)
    w.free_check_btn.click()
    _wait(qapp, w.free_check_btn.isEnabled)
    assert w.free_status["google"].text() == "检测失败，请重试"


def test_deepl_draft_uses_masked_key_and_does_not_change_active_engine(window, qapp, monkeypatch):
    w = window
    assert not w.deepl_key_edit.isVisible()
    w._select_combo_data(w.engine_combo, "deepl")
    assert w.deepl_key_edit.isVisible() and not w.free_manage_btn.isVisible()
    assert w.deepl_key_edit.echoMode() == QLineEdit.Password
    w.deepl_key_edit.setText("example:fx")
    assert "example" not in w.deepl_key_edit.displayText()
    _fits(qapp, w)
    seen = []

    class FakeDeepL:
        is_direct = True

        def test_connection(self):
            return "DeepL 官方 API 翻译正常"

    def resolve(cfg, *, for_test=False):
        seen.append((cfg.get("translate.engine"), cfg.get("deepl.api_key"), for_test))
        return FakeDeepL()

    monkeypatch.setattr(fe, "resolve_engine", resolve)
    w.test_btn.click()
    _wait(qapp, w.test_btn.isEnabled)
    assert w.test_result.text() == "DeepL 官方 API 翻译正常"
    assert seen == [("deepl", "example:fx", True)]
    assert w.cfg.get("translate.engine") == "auto"
    assert not Config(w.cfg.path).get("deepl.api_key")
    w._on_save_settings()
    saved = Config(w.cfg.path)
    assert saved.get("translate.engine") == "deepl"
    assert saved.get("deepl.api_key") == "example:fx"
    w._select_combo_data(w.engine_combo, "auto")
    assert w.test_result.text() == ""
    assert not w.deepl_key_edit.isVisible() and w.free_manage_btn.isVisible()


def test_slow_connection_test_cannot_report_success_on_another_engine(window, qapp, monkeypatch):
    w = window
    release = threading.Event()

    class SlowFree:
        is_free = True

        def test_connection(self):
            release.wait(3)
            return "免费翻译可用"

    monkeypatch.setattr(fe, "resolve_engine", lambda cfg, for_test: SlowFree())
    w.test_btn.click()
    assert not w.test_btn.isEnabled()
    w._select_combo_data(w.engine_combo, "deepl")
    release.set()
    _wait(qapp, w.test_btn.isEnabled)
    assert w.test_result.text() == ""


def test_direct_deepl_composition_skips_prompt(window, qapp, monkeypatch):
    w = window
    calls = []

    class FakeDeepL:
        is_direct = True
        base_url = "https://example.invalid"
        model = "demo"

        def translate(self, text, target, should_abort=None):
            calls.append((text, target))
            return "See you next week."

    monkeypatch.setattr(fe, "resolve_engine", lambda cfg: FakeDeepL())
    w.cfg.set("email.backtranslate", False)
    w.email_source.setPlainText("下周见。")
    w._on_email_clicked()
    _wait(qapp, w.email_btn.isEnabled)
    assert calls == [("下周见。", "en")]
    assert "DeepL" in w.email_hint.text() and "直译" in w.email_hint.text()
    assert w.email_subject.text() == ""
    assert w.email_body.toPlainText() == "See you next week."


def test_service_notices_cannot_enter_history(window):
    w = window
    w.add_history("Hello!", "你好！", "zh-CN", "general")
    saved = w._history_path.read_bytes()
    for bad in ("You're using an older version of DeepL.", "429 Too many requests", ""):
        w.add_history("Hello again", bad, "zh-CN", "general")
    assert w._history_path.read_bytes() == saved
    assert len(w._history) == 1 and json.loads(saved)[0]["result"] == "你好！"


def test_injected_update_notice_is_never_shown_cached_or_saved(window, qapp, monkeypatch):
    """经真实主窗、工作线程和缓存验证，未选来源不能在最后补发。"""
    from ivyea_translate import local_model, translator

    w = window
    source = "Please bring a blue notebook."
    warning = "You're using an older version of DeepL.\n\n您正在使用旧版本的 DeepL。"
    valid = "请带上一本蓝色笔记本。"
    sent = []
    monkeypatch.setattr(local_model, "installed_model", lambda: None)
    monkeypatch.setattr(fe, "_ENGINES", [
        ("google", lambda *a: sent.append("google") or warning),
        ("transmart", lambda *a: sent.append("transmart") or valid),
        ("bing", lambda *a: sent.append("bing") or "意外调用"),
    ])
    monkeypatch.setattr(fe, "free_engine", fe.FreeEngine())
    monkeypatch.setattr(translator, "_CACHE", translator.OrderedDict())
    w.free_checks["bing"].setChecked(False)
    w._on_save_settings()
    w.tabs.setCurrentIndex(0)
    changes = []
    w.result_view.textChanged.connect(lambda: changes.append(w.result_view.toPlainText()))
    w.source_edit.setPlainText(source)
    w.translate_btn.click()
    _wait(qapp, w.translate_btn.isEnabled)
    assert sent == ["google", "transmart"] and fe.free_engine.preferred == "transmart"
    assert w.result_view.toPlainText() == valid
    assert list(translator._CACHE.values()) == [valid]
    assert w._history[0]["result"] == valid
    before = w._history_path.read_bytes()
    w.free_checks["transmart"].setChecked(False)
    w._on_save_settings()
    w.translate_btn.click()
    _wait(qapp, w.translate_btn.isEnabled)
    assert "暂不可用" in w.result_view.toPlainText()
    assert sent == ["google", "transmart"]
    assert "DeepL" not in "".join(changes)
    assert w._history_path.read_bytes() == before
