"""仅由用户主动选择的 DeepL 官方文本翻译服务，使用用户自己的 API Key。"""
from __future__ import annotations

import json
from collections.abc import Callable, Iterator

import httpx

from .llm import LLMError, _http_client
from .translation_guard import PROBE_TEXT, validate_probe, validate_translation

_TARGETS = {
    "zh-CN": "ZH-HANS", "zh-TW": "ZH-HANT", "en": "EN-US", "pt": "PT-PT",
    "de": "DE", "fr": "FR", "ja": "JA", "ko": "KO", "es": "ES", "ru": "RU",
    "it": "IT", "ar": "AR", "vi": "VI", "th": "TH",
}

# 官方限制是整个 JSON 请求体 128 KiB。UTF-8 直传，控制字符转义至多占 6 字节。
_CHUNK_CHARS = 20 * 1024
_TIMEOUT = httpx.Timeout(30, connect=6)


def _chunks(text: str) -> Iterator[str]:
    """按段落或词边界切分，超长无间隔文本按 Unicode 字符切分。"""
    start = 0
    while len(text) - start > _CHUNK_CHARS:
        end = start + _CHUNK_CHARS
        for sep in ("\n", " "):
            cut = text.rfind(sep, start + _CHUNK_CHARS // 2, end)
            if cut >= 0:
                end = cut + 1
                break
        yield text[start:end]
        start = end
    yield text[start:]


def _http_error(status: int) -> LLMError:
    # 服务端/代理可能在 message 或 HTML 中回显正文与凭据，绝不拼接响应内容。
    if status in (401, 403):
        hint = "请检查 DeepL API Key 和翻译权限"
    elif status == 456:
        hint = "翻译额度已用完，请检查账户用量与限额"
    elif status in (429, 529):
        hint = "请求过于频繁，请稍后重试"
    elif status == 400:
        hint = "请检查原文和目标语言是否受支持"
    elif status == 413:
        hint = "请求过长，请缩短原文再试"
    elif status >= 500:
        hint = "服务暂时不可用，请稍后重试"
    else:
        hint = "请求未成功，请检查网络或服务状态"
    return LLMError(f"DeepL API（HTTP {status}）{hint}")


class DeepLClient:
    """独立的直译引擎。计量请求不自动重发，也不转交给其他服务。"""

    is_direct = True
    model = "deepl-v2"

    def __init__(self, api_key: str):
        key = api_key.strip() if isinstance(api_key, str) else ""
        if not key:
            raise LLMError("请在设置中填写 DeepL API Key")
        if not key.isascii() or not key.isprintable() or " " in key:
            raise LLMError("请检查 DeepL API Key 格式")
        self._key = key

    @property
    def base_url(self) -> str:
        if self._key.endswith(":fx"):
            return "https://api-free.deepl.com"
        return "https://api.deepl.com"

    def _request(self, text: str, target: str) -> str:
        try:
            body = json.dumps({"text": [text], "target_lang": target},
                              ensure_ascii=False).encode("utf-8")
            response = _http_client(self.base_url).post(
                self.base_url + "/v2/translate",
                headers={"Authorization": f"DeepL-Auth-Key {self._key}",
                         "Content-Type": "application/json"},
                content=body, follow_redirects=False, timeout=_TIMEOUT,
            )
        except httpx.TimeoutException:
            raise LLMError("DeepL API 请求超时，请稍后重试") from None
        except (httpx.HTTPError, httpx.InvalidURL, OSError, ValueError, RuntimeError):
            raise LLMError("无法连接 DeepL API，请检查网络或代理设置") from None
        if response.status_code != 200:
            raise _http_error(response.status_code)
        try:
            data = response.json()
        except (ValueError, RecursionError):
            raise LLMError("DeepL API 未返回有效的翻译数据") from None
        rows = data.get("translations") if isinstance(data, dict) else None
        if not isinstance(rows, list) or len(rows) != 1 or not isinstance(rows[0], dict):
            raise LLMError("DeepL API 返回的译文数量或格式异常")
        result = rows[0].get("text")
        if not isinstance(result, str):
            raise LLMError("DeepL API 未返回有效译文")
        if self._key in result:
            raise LLMError("DeepL API 返回了异常内容")
        return validate_translation(text, result)

    def translate(self, text: str, target_language: str,
                  should_abort: Callable[[], bool] | None = None) -> str:
        if not text.strip():
            return ""
        target = _TARGETS.get(target_language)
        if not target:
            raise LLMError("DeepL API 不支持所选目标语言")
        parts = []
        for chunk in _chunks(text):
            if should_abort and should_abort():
                raise LLMError("已取消")
            # 不依赖服务保留分段处的换行和空格，纯空白也无需计量。
            source = chunk.strip()
            if not source:
                parts.append(chunk)
                continue
            result = self._request(source, target)
            if should_abort and should_abort():
                raise LLMError("已取消")
            parts.append(chunk.replace(source, result, 1))
        return "".join(parts)

    def test_connection(self) -> str:
        validate_probe(self.translate(PROBE_TEXT, "zh-CN"))
        return "DeepL 官方 API 翻译正常"
