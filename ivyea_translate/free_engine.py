"""无需密钥的多源翻译。用户决定可用范围，只有通过校验的译文能赢得并发请求。

首次请求较慢时并行补发下一个来源。失败端点独立暂停，到期只允许一次样句
探测，通过后再接收原文。后台健康检测只发送固定例句，不消耗大模型或 DeepL 额度。
"""
from __future__ import annotations

import logging
import re
import threading
import time
import uuid
from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor, wait
from typing import Callable, Dict, List, Optional, Tuple

import httpx

from .config import FREE_PROVIDERS
from .llm import LLMError
from .translation_guard import PROBE_TEXT, InvalidTranslation, validate_probe, validate_translation

log = logging.getLogger(__name__)

_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
       "(KHTML, like Gecko) Chrome/126.0 Safari/537.36")

MAX_CHUNK = 900          # 单次请求字符上限
COOLDOWN_S = 600         # 最长暂停 10 分钟
TIMEOUT_S = 6.0
HEDGE_STAGGER_S = 0.35   # 慢请求并行补发下一家

GOOGLE_LANG: Dict[str, str] = {
    "zh-CN": "zh-CN", "zh-TW": "zh-TW", "en": "en", "ja": "ja", "ko": "ko",
    "fr": "fr", "de": "de", "es": "es", "ru": "ru", "pt": "pt", "it": "it",
    "ar": "ar", "vi": "vi", "th": "th",
}
# TranSmart 不支持繁体目标（传 zh-TW 会静默给简体），留给 Google/Bing
TRANSMART_LANG: Dict[str, str] = {
    "zh-CN": "zh", "en": "en", "ja": "ja", "ko": "ko", "fr": "fr", "de": "de",
    "es": "es", "ru": "ru", "pt": "pt", "it": "it", "ar": "ar", "vi": "vi", "th": "th",
}
BING_LANG: Dict[str, str] = {
    "zh-CN": "zh-Hans", "zh-TW": "zh-Hant", "en": "en", "ja": "ja", "ko": "ko",
    "fr": "fr", "de": "de", "es": "es", "ru": "ru", "pt": "pt", "it": "it",
    "ar": "ar", "vi": "vi", "th": "th",
}


def split_for_translate(text: str, max_chunk: int = MAX_CHUNK) -> List[str]:
    """按段落切块，每块不超过 max_chunk；超长单段落再按字符硬切。纯函数。"""
    if len(text) <= max_chunk:
        return [text]
    chunks: List[str] = []
    buf = ""
    for para in text.split("\n"):
        candidate = (buf + "\n" + para) if buf else para
        if len(candidate) <= max_chunk:
            buf = candidate
            continue
        if buf:
            chunks.append(buf)
            buf = ""
        while len(para) > max_chunk:
            chunks.append(para[:max_chunk])
            para = para[max_chunk:]
        buf = para
    if buf:
        chunks.append(buf)
    return chunks


def _client() -> httpx.Client:
    return httpx.Client(timeout=TIMEOUT_S, follow_redirects=True, headers={"User-Agent": _UA})


# 持久连接（keep-alive）：每次翻译新建 Client = 每次都重走 TCP+TLS 握手，
# 对境外端点 100-400ms，短文本场景握手比翻译本身还贵。httpx.Client 线程安全。
_client_lock = threading.Lock()
_shared: Optional[httpx.Client] = None


def _shared_client() -> httpx.Client:
    global _shared
    with _client_lock:
        if _shared is None or _shared.is_closed:
            _shared = _client()
        return _shared


_PREWARM_URLS = {
    "google": "https://translate.googleapis.com",
    "transmart": "https://transmart.qq.com",
    "bing": "https://www.bing.com",
}
_PREWARM_MIN_GAP_S = 20.0
_last_prewarm = 0.0


def prewarm_async(force: bool = False) -> None:
    """后台预热 preferred 端点的 TLS 连接：翻译时不付握手税。绝不抛。

    启动时预热一次不够：服务端几分钟就掐掉空闲连接，用户下一次截图又付一次
    850ms 握手（本机实测 Google 冷 854ms / 热 52ms）。所以热键按下（用户还在框选）
    时再预热一次，20 秒内重复调用直接忽略。
    """
    global _last_prewarm
    now = time.monotonic()
    if not force and now - _last_prewarm < _PREWARM_MIN_GAP_S:
        return
    _last_prewarm = now

    def run():
        name = free_engine.prewarm_provider()
        if name not in _PREWARM_URLS:
            return
        try:
            _shared_client().get(_PREWARM_URLS[name], timeout=4.0)
        except Exception as exc:
            log.debug("免费引擎预热失败 %s %s", name, type(exc).__name__)

    threading.Thread(target=run, daemon=True).start()


def _parallel_chunks(chunks: List[str], translate: Callable[[str], str]) -> str:
    def checked(chunk):
        return validate_translation(chunk, translate(chunk)) if chunk.strip() else chunk

    if len(chunks) == 1:
        return checked(chunks[0])
    # 不等到拼接后才检查空结果，任何一块失败都交由下一个来源重新翻译整段。
    with ThreadPoolExecutor(max_workers=2) as pool:
        return "\n".join(pool.map(checked, chunks))


# ---------- Google gtx ----------

def _google_translate(text: str, target_language: str) -> str:
    to_lang = GOOGLE_LANG.get(target_language, target_language)
    c = _shared_client()
    chunks = split_for_translate(text)
    return _parallel_chunks(chunks, lambda ch: _google_chunk(c, ch, to_lang))


def _google_chunk(client: httpx.Client, text: str, to_lang: str) -> str:
    resp = client.get(
        "https://translate.googleapis.com/translate_a/single",
        params={"client": "gtx", "sl": "auto", "tl": to_lang, "dt": "t", "q": text},
    )
    resp.raise_for_status()
    data = resp.json()
    if not isinstance(data, list) or not data or not isinstance(data[0], list) or not data[0]:
        raise InvalidTranslation("翻译服务返回空结果")
    parts = []
    for seg in data[0]:
        if not isinstance(seg, list) or not seg or not isinstance(seg[0], str):
            raise InvalidTranslation("翻译分段格式异常")
        # Google 的响应按句分段。每句单独回传错误时也要拒绝整单。
        source = seg[1] if len(seg) > 1 and isinstance(seg[1], str) else text
        if source.strip() or seg[0].strip():
            validate_translation(source, seg[0])
        parts.append(seg[0])
    return "".join(parts)


# ---------- 腾讯交互翻译 TranSmart ----------

_TRANSMART_URL = "https://transmart.qq.com/api/imt"
_transmart_client_key = (
    f"browser-chrome-126.0.0-Windows 10-{uuid.uuid4()}-{int(time.time() * 1000)}")


def _transmart_translate(text: str, target_language: str) -> str:
    to_lang = TRANSMART_LANG.get(target_language)
    if not to_lang:
        raise LLMError(f"TranSmart 不支持目标语言 {target_language}")
    c = _shared_client()
    chunks = split_for_translate(text)
    return _parallel_chunks(chunks, lambda ch: _transmart_chunk(c, ch, to_lang))


def _transmart_chunk(client: httpx.Client, text: str, to_lang: str) -> str:
    # 按行送 text_list：服务端逐项返回，空行原样保留，段落结构不丢
    lines = text.split("\n")
    payload = {
        "header": {"fn": "auto_translation", "client_key": _transmart_client_key},
        "type": "plain",
        "model_category": "normal",
        "source": {"lang": "auto", "text_list": lines},
        "target": {"lang": to_lang},
    }
    resp = client.post(
        _TRANSMART_URL, json=payload,
        headers={"Referer": "https://transmart.qq.com/", "Origin": "https://transmart.qq.com"},
    )
    resp.raise_for_status()
    data = resp.json()
    header = data.get("header") or {}
    if header.get("ret_code") != "succ":
        raise LLMError("腾讯翻译暂不可用")
    out = data.get("auto_translation") or []
    if not isinstance(out, list) or len(out) != len(lines):
        raise LLMError("TranSmart 返回段数不匹配")
    for source, result in zip(lines, out):
        if source.strip() or (isinstance(result, str) and result.strip()):
            validate_translation(source, result)
    return "\n".join(out)


# ---------- 必应 ----------

class _BingSession:
    def __init__(self):
        self.client: Optional[httpx.Client] = None
        self.ig = self.iid = self.key = self.token = None
        self.expire_at = 0.0
        self.iid_seq = 0
        # 会话状态（token/iid_seq/共享 client）非线程安全；弹窗+原位可能并发翻译
        self.lock = threading.Lock()

    def http(self) -> httpx.Client:
        if self.client is None:
            self.client = _client()
        return self.client

    def ensure(self) -> None:
        if self.token and time.time() < self.expire_at:
            return
        resp = self.http().get("https://www.bing.com/translator")
        resp.raise_for_status()
        html = resp.text
        m_ig = re.search(r'IG:"([A-Za-z0-9]+)"', html)
        m_iid = re.search(r'data-iid="([^"]+)"', html)
        m_helper = re.search(
            r'params_AbusePreventionHelper\s*=\s*\[\s*(\d+)\s*,\s*"([^"]+)"\s*,\s*(\d+)\s*\]', html)
        if not (m_ig and m_helper):
            raise LLMError("必应握手失败")
        self.ig = m_ig.group(1)
        self.iid = m_iid.group(1) if m_iid else "translator.5028"
        self.key = m_helper.group(1)
        self.token = m_helper.group(2)
        self.expire_at = time.time() + int(m_helper.group(3)) / 1000 - 60

    def chunk(self, text: str, to_lang: str) -> str:
        with self.lock:
            return self._chunk_locked(text, to_lang)

    def _chunk_locked(self, text: str, to_lang: str) -> str:
        self.ensure()
        self.iid_seq += 1
        url = f"https://www.bing.com/ttranslatev3?isVertical=1&IG={self.ig}&IID={self.iid}.{self.iid_seq}"
        resp = self.http().post(
            url,
            headers={"Referer": "https://www.bing.com/translator"},
            data={"fromLang": "auto-detect", "text": text, "to": to_lang,
                  "token": self.token, "key": self.key},
        )
        resp.raise_for_status()
        data = resp.json()
        if isinstance(data, dict) and data.get("statusCode"):
            self.token = None
            raise InvalidTranslation("必应翻译暂不可用")
        return validate_translation(text, data[0]["translations"][0]["text"])


_bing = _BingSession()


def _bing_translate(text: str, target_language: str) -> str:
    to_lang = BING_LANG.get(target_language, target_language)
    out = []
    for chunk in split_for_translate(text):
        if not chunk.strip():
            out.append(chunk)
            continue
        try:
            out.append(_bing.chunk(chunk, to_lang))
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code == 401:
                _bing.token = None
            raise
    return "\n".join(out) if len(out) > 1 else out[0]


# ---------- 组合引擎（质量排序 + 熔断回退） ----------

_ENGINES: List[Tuple[str, Callable[[str, str], str]]] = [
    ("google", _google_translate),
    ("transmart", _transmart_translate),
    ("bing", _bing_translate),
]

# 对冲请求的执行池：一次翻译最多同时挂 2-3 个端点，弹窗+原位并发也够用。
# 被放弃的请求会在这里跑到超时为止（httpx 同步请求没法中途掐），不占主线程。
_hedge_pool = ThreadPoolExecutor(max_workers=8, thread_name_prefix="free-hedge")


class _Unavailable(LLMError):
    """来源已暂停、已被关闭或已有请求在探测，不重复计作失败。"""


class FreeEngine:
    """共享来源状态。锁只保护调度，不在网络访问期间持有。"""

    is_free = True

    def __init__(self):
        self._state_lock = threading.Lock()
        self._enabled = tuple(name for name, _ in _ENGINES)
        self._priority = ""
        self._preferred: Optional[str] = None
        self._cooldown: Dict[str, float] = {}
        self._failures: Dict[str, int] = {}
        self._probing: set[str] = set()
        self._generation: Dict[str, int] = {}

    def configure(self, cfg) -> None:
        enabled = cfg.get("free_engine.enabled", list(FREE_PROVIDERS))
        priority = cfg.get("free_engine.priority", "")
        with self._state_lock:
            self._enabled = tuple(name for name, _ in _ENGINES
                                  if isinstance(enabled, list) and name in enabled)
            self._priority = priority if priority in self._enabled else ""
            if self._preferred not in self._enabled:
                self._preferred = None

    @property
    def cache_scope(self):
        with self._state_lock:
            return ("free", self._enabled, self._priority)

    @property
    def preferred(self) -> Optional[str]:
        with self._state_lock:
            return self._preferred

    @preferred.setter
    def preferred(self, value: Optional[str]) -> None:
        with self._state_lock:
            self._preferred = value if value in self._enabled else None

    def _order(self, now: float, target: str = "") -> list:
        # 不支持某个语种不代表整个来源故障。
        eligible = [(name, fn) for name, fn in _ENGINES
                    if name in self._enabled and self._cooldown.get(name, 0) <= now
                    and (name != "transmart" or not target or target in TRANSMART_LANG)]
        return sorted(eligible, key=lambda x: (x[0] != self._priority, x[0] != self._preferred))

    def prewarm_provider(self) -> Optional[str]:
        with self._state_lock:
            for name, _ in self._order(time.monotonic()):
                if name not in self._cooldown:
                    return name
        return None

    def _request(self, name, fn, text: str, target: str, *, probe=False,
                 abandoned: Optional[threading.Event] = None) -> str:
        """包含探测和校验，慢请求即使落败也会记录错误，不会改写首选。"""
        with self._state_lock:
            if not probe and (name not in self._enabled or
                              self._cooldown.get(name, 0) > time.monotonic()):
                raise _Unavailable("已暂停")
            recovering = name in self._cooldown
            if probe or recovering:
                if name in self._probing:
                    raise _Unavailable("检测中")
                self._probing.add(name)
            generation = self._generation.get(name, 0)

        try:
            if probe or recovering:
                result = validate_probe(fn(PROBE_TEXT, "zh-CN"))
            if not probe:
                # 恢复探测期间，其他来源可能已经胜出，用户也可能已经取消。
                if abandoned is not None and abandoned.is_set():
                    raise _Unavailable("请求已结束")
                if recovering:
                    with self._state_lock:
                        if name not in self._enabled:
                            raise _Unavailable("已关闭")
                result = validate_translation(text, fn(text, target))
        except _Unavailable:
            raise
        except Exception as exc:
            # 同一批并发翻译的失败只记一次。禁止把原文、带 q 的请求网址写入日志。
            with self._state_lock:
                if self._generation.get(name, 0) == generation:
                    self._generation[name] = generation + 1
                    n = self._failures.get(name, 0) + 1
                    self._failures[name] = n
                    status = exc.response.status_code if isinstance(exc, httpx.HTTPStatusError) else 0
                    delay = (COOLDOWN_S if isinstance(exc, InvalidTranslation) or status == 429
                             else min(COOLDOWN_S, 20 * 2 ** min(n - 1, 5)))
                    self._cooldown[name] = time.monotonic() + delay
                    if self._preferred == name:
                        self._preferred = None
                    log.info("免费来源 %s 暂停 %ds（%s）", name, delay, type(exc).__name__)
            raise
        else:
            with self._state_lock:
                if self._generation.get(name, 0) == generation:
                    self._failures.pop(name, None)
                    self._cooldown.pop(name, None)
            return result
        finally:
            if probe or recovering:
                with self._state_lock:
                    self._probing.discard(name)

    def check_health(self, names: List[str]) -> Dict[str, str]:
        """只测设置中明确勾选的来源。手动检测可提前解除暂停。"""
        def check(name, fn):
            start = time.monotonic()
            try:
                self._request(name, fn, "", "", probe=True)
            except _Unavailable:
                return "检测中"
            except Exception as exc:
                if isinstance(exc, InvalidTranslation):
                    reason = "译文异常"
                elif isinstance(exc, httpx.TimeoutException):
                    reason = "超时"
                elif isinstance(exc, httpx.HTTPStatusError):
                    reason = f"HTTP {exc.response.status_code}"
                elif isinstance(exc, httpx.ConnectError):
                    reason = "连接失败"
                else:
                    reason = "请求失败"
                with self._state_lock:
                    seconds = max(1, round(self._cooldown.get(name, 0) - time.monotonic()))
                return f"{reason}，暂停 {seconds} 秒"
            return f"正常 · {round((time.monotonic() - start) * 1000)} ms"

        tasks = {n: _hedge_pool.submit(check, n, fn) for n, fn in _ENGINES if n in names}
        return {name: fut.result() for name, fut in tasks.items()}

    def translate(self, text: str, target_language: str,
                  should_abort: Optional[Callable[[], bool]] = None,
                  stagger_s: float = HEDGE_STAGGER_S) -> str:
        return self._race(text, target_language, should_abort, stagger_s)[0]

    def _race(self, text, target, should_abort, stagger_s, *, probe=False):
        if not text.strip():
            return "", ""
        with self._state_lock:
            if not self._enabled:
                raise LLMError("未启用免费来源，请在设置中选择翻译来源或安装本地模型")
            pending = self._order(time.monotonic(), target)
            if probe:
                # 主动测试可重试暂停的来源，但不会越过禁用设置。
                pending += [(n, fn) for n, fn in _ENGINES
                            if n in self._enabled and (n, fn) not in pending]
        abandoned = threading.Event()
        running: Dict[Future, str] = {}
        next_launch_at = 0.0
        try:
            while pending or running:
                if should_abort and should_abort():
                    raise LLMError("已取消")
                now = time.monotonic()
                if pending and (not running or now >= next_launch_at):
                    name, fn = pending.pop(0)
                    fut = _hedge_pool.submit(self._request, name, fn, text, target,
                                             probe=probe, abandoned=abandoned)
                    running[fut] = name
                    next_launch_at = now + stagger_s
                timeout = min(0.25, max(0.0, next_launch_at - now)) if pending else 0.25
                done, _ = wait(running, timeout=timeout, return_when=FIRST_COMPLETED)
                for fut in done:
                    name = running.pop(fut)
                    try:
                        result = fut.result()
                    except Exception:
                        continue
                    if should_abort and should_abort():
                        raise LLMError("已取消")
                    with self._state_lock:
                        if name not in self._enabled:
                            continue
                        if not probe and name not in self._cooldown:
                            self._preferred = name
                    log.info("免费来源%s成功 %s", "检测" if probe else "翻译", name)
                    return result, name
        finally:
            abandoned.set()
            # 已在执行的任务仍校验结果，尚未出队的任务不必再发送原文。
            for fut in running:
                fut.cancel()
        if should_abort and should_abort():
            raise LLMError("已取消")
        raise LLMError("所选免费来源暂不可用或不支持目标语言，请在设置中检测来源或使用本地模型")

    def test_connection(self) -> str:
        _, name = self._race(PROBE_TEXT, "zh-CN", None, HEDGE_STAGGER_S, probe=True)
        return f"免费翻译正常（{FREE_PROVIDERS.get(name, name)}）"


free_engine = FreeEngine()


class OfflineFallbackEngine:
    """已安装离线模型时，免费来源全部不可用才启动本地服务。"""

    is_free = True

    def __init__(self, free, local_factory: Callable[[], object]):
        self._free = free
        self._local_factory = local_factory

    @property
    def preferred(self):
        return self._free.preferred

    @property
    def cache_scope(self):
        return ("with-local", self._free.cache_scope)

    def translate(self, text: str, target_language: str,
                  should_abort: Optional[Callable[[], bool]] = None) -> str:
        try:
            return self._free.translate(text, target_language, should_abort=should_abort)
        except LLMError as e:
            if "已取消" in str(e) or (should_abort and should_abort()):
                raise LLMError("已取消") from None
        from .translator import build_local_messages

        log.info("免费翻译不可用，使用本地模型")
        client = self._local_factory()
        if should_abort and should_abort():
            raise LLMError("已取消")
        result = client.chat(build_local_messages(text, target_language, "general"))
        return validate_translation(text, result)

    def test_connection(self) -> str:
        return self._free.test_connection()


def resolve_engine(cfg, *, for_test=False):
    """官方 DeepL 只接受显式选择。连接测试不修改工作中的引擎，也不掩盖在线故障。"""
    from .llm import client_from_config

    mode = cfg.get("translate.engine", "auto")
    if mode == "deepl":
        from .deepl_api import DeepLClient
        return DeepLClient(cfg.get("deepl.api_key") or "")
    if mode == "local":
        from .local_model import local_client
        return local_client()
    if not uses_free_engine(cfg):
        return client_from_config(cfg)

    engine = FreeEngine() if for_test else free_engine
    engine.configure(cfg)
    if not for_test:
        from .local_model import installed_model, local_client
        if installed_model() is not None:
            return OfflineFallbackEngine(engine, local_client)
    return engine


def uses_free_engine(cfg) -> bool:
    mode = cfg.get("translate.engine", "auto")
    if mode == "free":
        return True
    if mode in ("llm", "local", "deepl"):
        return False
    return not (cfg.get("provider.api_key") or "").strip()
