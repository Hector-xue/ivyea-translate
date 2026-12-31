"""固定样例离线验证服务通知与用户原文本身的区别。"""
import pytest

from ivyea_translate.llm import LLMError
from ivyea_translate.translation_guard import (
    PROBE_TEXT,
    InvalidTranslation,
    validate_probe,
    validate_translation,
)

# 服务可能只返回一条，也可能把各语种拼在同一段译文里。
UPDATES = (
    "You're using an older version of DeepL.",
    "Sie verwenden eine ältere Version von DeepL.",
    "Вы используете старую версию DeepL.",
    "Vous utilisez une ancienne version de DeepL.",
    "您正在使用旧版本的 DeepL。",
    "DeepLの古いバージョンをご利用中です。",
    "Estás usando una versión anterior de DeepL.",
    "Ти використовуєш стару версію DeepL.",
    "Stai utilizzando una versione precedente di DeepL.",
    "DeepL'in eski bir sürümünü kullanıyorsun.",
    "Korzystasz ze starszej wersji DeepL.",
    "Está a utilizar uma versão mais antiga do DeepL.",
    "U gebruikt een oudere versie van DeepL.",
    "Anda menggunakan DeepL versi lama.",
    "Používáte starší verzi DeepL.",
)


@pytest.mark.parametrize("notice", UPDATES + (
    "\n\n".join(UPDATES),
    "You’re currently using an OUTDATED version of DeepL",
    "You're using an older\nversion of <b>DeepL</b>.",
    "您使用的是旧版的&ensp;ＤｅｅｐＬ。请更新。",
    "你在使用 DeepL 的舊版本。",
    "请将 DeepL 升级至最新版本。",
    "Please update DeepL to the latest version.",
    "You are using an obsolete version of DeepL.",
))
def test_upgrade_notice_even_in_another_chunk(notice):
    with pytest.raises(InvalidTranslation, match="升级"):
        validate_translation("Hello.\nWhat time is it?", "你好。\n" + notice + "\n现在几点？")


@pytest.mark.parametrize("result", [
    "", None, [], 0, "\r\n\t\u200b\ufeff", "&nbsp;",
    "Too Many Requests", "429 Too Many Requests", "HTTP/1.1 429 Too Many Requests",
    "Rate limit exceeded. Please try again later.", "请求过于频繁，请稍后再试。",
    "请先完成人机验证", "请验证您不是机器人", "请进行人机验证。", "请输入验证码以继续。",
    "正常段落\r\n    429   Too Many Requests  \n正常段落", "Requests too frequent. Please try again.",
    "Please complete the CAPTCHA before continuing.",
    "Verify you are human", "Our systems have detected unusual traffic from your computer network.",
    '<div class="cf-turnstile" data-sitekey="demo"></div>',
    "502 Bad Gateway\nnginx", "HTTP/1.1 503 Service Unavailable", "403 Forbidden",
    "504 Gateway Timeout", "Internal Server Error", "Access Denied",
    "<!DOCTYPE html><html lang='en'><head><title>Just a moment...</title></head></html>",
    "<html><body>Sign in to continue</body></html>",
    "<h1>502 Bad Gateway</h1><hr><center>nginx</center>",
    '{"error":{"code":429,"message":"slow down"}}',
    '{"statusCode":503,"message":"unavailable"}', '[{"code":"429"}]',
    '{"success":false,"message":"check your account"}', '{"message":"Too Many Requests"}',
    "{'error': 'unavailable'}", "{error: 'server error'}",
])
def test_invalid_service_result_is_retryable(result):
    with pytest.raises(InvalidTranslation) as info:
        validate_translation("Morning!", result)
    assert isinstance(info.value, LLMError)


def test_safe_error_does_not_expose_either_side():
    with pytest.raises(InvalidTranslation) as info:
        validate_translation("unpublished example", "请完成人机验证 https://example.invalid/private")
    assert "unpublished" not in str(info.value) and "private" not in str(info.value)


@pytest.mark.parametrize("source, result", [
    ("Hello", "Hello"), ("DeepL", "DeepL"), ("about DeepL", "关于 DeepL"),
    ("403", "403"), ("404", "404"), ("429", "429"), ("Nancy", "Nancy"),
    ("禁止", "Forbidden"), ("没有找到", "Not found"), ("验证码", "CAPTCHA"),
    ("This is a test.", "  这只是一个测试。\n"),
    ("Use the latest version", "请使用最新版本。"),
    ("My review of an older version of DeepL", "我对旧版本 DeepL 的评价"),
    ("I am using an older version of DeepL.", "我正在使用旧版本的 DeepL。"),
    ("你可以用鼠标完成验证码。", "You can solve the CAPTCHA with a mouse."),
    ("Please finish your safety training first", "请先完成安全培训。"),
    ("What is g-recaptcha?", "g-recaptcha 是什么？"),
    ("Print the heading.", "<b>打印标题。</b>"),
    ("<html><body>Hello!</body></html>", "<html><body>您好！</body></html>"),
    ("Print a JSON sample", '{"error": null, "status": 200, "message": "正常"}'),
    ("A lot of text", "描述" * 12000),
    ("123", "一二三"),
    (UPDATES[0], UPDATES[4]), (UPDATES[5], UPDATES[0]),
    ("请完成人机验证。", "Please complete the CAPTCHA."),
    ("Too many requests.", "请求过于频繁，请稍后再试。"),
    ("服务暂时不可用", "Service Temporarily Unavailable"),
    ("错误网关", "Bad Gateway"),
    ('{"error":"timeout"}', '{"error":"连接超时"}'),
    ("This endpoint returns HTTP 429 errors", "该接口返回 HTTP 429 错误。"),
])
def test_original_text_translations_are_retained_verbatim(source, result):
    assert validate_translation(source, result) is result


def test_a_single_update_phrase_in_input_does_not_excuse_multilingual_pollution():
    with pytest.raises(InvalidTranslation):
        validate_translation(UPDATES[0], "\n".join(UPDATES))


@pytest.mark.parametrize("result", [
    "会议九点开始。", "会议于上午9点开始", "会议将于九时开始。",
    "会议于 9:00 开始。", "会议在０９：００开始。", "九点开会。", "会议在九点钟开始！",
])
def test_health_probe_accepts_expected_variants(result):
    assert validate_probe(result) is result


@pytest.mark.parametrize("result", [
    PROBE_TEXT, "", "ok", "你好", "会议八点开始", "会议九点结束", "会议十九点开始",
    "会议不会在九点开始", "会议九点开始。\n登录后查看", "会议九点开始。" + UPDATES[0],
])
def test_health_probe_does_not_pass_on_transport_success_alone(result):
    with pytest.raises(InvalidTranslation):
        validate_probe(result)
