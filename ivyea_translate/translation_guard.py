"""识别伪装成成功译文的服务通知。只在固定探针上检查译文含义。"""
from __future__ import annotations

import html
import json
import re
import unicodedata

from .llm import LLMError


class InvalidTranslation(LLMError):
    """可切换到其他服务。异常信息不能含待译内容或服务返回正文。"""


PROBE_TEXT = "The meeting starts at nine."


def _normalized(text: str) -> str:
    text = unicodedata.normalize("NFKC", html.unescape(text)).casefold()
    text = re.sub(r"[\u200b-\u200f\ufeff\x00]", "", text)
    return re.sub(r" *\n *", "\n", re.sub(r"[^\S\n]+", " ", text)).strip()


# 上游把同一条升级通知拼成多种语言。分段翻译时也可能只收到其中一段。
_DEEPL_UPDATE = re.compile(
    r"you(?:['’]re|are)(?:currently)?using(?:an?|the)?(?:older|old|obsolete|outdated|out-of-date)versionofdeepl"
    r"|pleaseupdate(?:the)?deepl(?:app)?tothe(?:latest|newest)version"
    r"|[您你](?:目前|当前)?(?:正?在)?使用(?:的[是为])?"
    r"(?:(?:[较較]?[旧舊]版本?|过期版本?)的?deepl|deepl的?[旧舊]版本?)"
    r"|[请請](?:将|將)deepl(?:更新|升级|升級)(?:至|到)最新版本"
    r"|ältereversionvondeepl|старуюверсиюdeepl|ancienneversiondedeepl"
    r"|deeplの古いバージョン|versiónanteriordedeepl|старуверсіюdeepl"
    r"|versioneprecedentedideepl|deepl['’]ineskibirsürümünü"
    r"|starszejwersjideepl|versãomaisantigadodeepl|oudereversievandeepl"
    r"|menggunakandeeplversilama|staršíverzideepl"
)
_CHALLENGE = re.compile(
    r"(?m)^(?:please )?(?:(?:complete|solve|enter) (?:the |a )?(?:re)?captcha"
    r"|captcha (?:verification )?required"
    r"|(?:verify|confirm) (?:that )?you(?: are|'re|’re) (?:a human|human|not a robot))"
    r"|our systems have detected unusual traffic|checking your browser before accessing"
    r"|<[^<>]{1,256}(?:g-recaptcha|cf-turnstile|cf-chl-)"
    r"|^[请請](?:先)?(?:完成|通过|通過|进行|進行)(?:人机|人機|安全|验证码|驗證碼)?(?:验证|驗證)"
    r"|^[请請](?:输入|輸入)(?:验证码|驗證碼)(?:以|后|後|来|來)?(?:继续|繼續|访问|訪問)"
    r"|^[请請](?:验证|驗證)(?:您|你)(?:是人类|是真人|不是机器人|不是機器人)"
)
_LIMIT = re.compile(
    r"(?m)^(?:http(?:/\d[.\d]*)? +)?(?:error +)?(?:429[ :\-]*)?"
    r"(?:too many requests|requests (?:are )?too frequent|(?:api )?(?:rate|quota|request)[ -]limit exceeded|quota exceeded"
    r"|请求(?:过于|太)?频繁|请求频率过高|请求次数超限)(?:$|[.,!。，:])"
)
_WEB_PAGE = re.compile(r"<!doctype\s+html\b|<html(?:\s|>)|<title>\s*(?:just a moment|access denied)")
# 单独的 forbidden、not found 等常见词并不表示接口错误。
_SERVER_ERROR = re.compile(
    r"(?m)^(?:http(?:/\d[.\d]*)? +)?(?:error +)?"
    r"(?:[45]\d\d[ :\-]+(?:forbidden|unauthorized|bad request|not found)"
    r"|(?:[45]\d\d[ :\-]*)?(?:bad gateway|gateway time[ -]?out|service (?:temporarily )?unavailable"
    r"|internal server error|access denied|错误网关|网关超时|拒绝访问|服务(?:暂时|暂)?不可用|服务器内部错误))"
    r"(?:$|[.,!。:,]| - )"
)


def _error_object(text: str) -> bool:
    """识别常见错误封包，保留成功响应里的 error: null 或普通 JSON 文本。"""
    if not text.startswith(("{", "[")):
        return False
    try:
        data = json.loads(text)
    except (ValueError, RecursionError):
        # 有些服务给出单引号或无引号的伪 JSON。
        return bool(re.match(r"""\{\s*['"]?errors?['"]?\s*:""", text))
    if isinstance(data, list) and len(data) == 1:
        data = data[0]
    if not isinstance(data, dict):
        return False
    if data.get("error") or data.get("errors") or data.get("success") is False:
        return True
    for key in ("code", "status", "statuscode", "status_code"):
        value = data.get(key)
        if isinstance(value, (str, int)) and re.fullmatch(r"[45]\d\d|error|failed", str(value)):
            return True
    message = data.get("message") or data.get("msg")
    return isinstance(message, str) and bool(_LIMIT.match(message) or _SERVER_ERROR.match(message))


def _notices(text: str) -> set[str]:
    notices = set()
    if "deepl" in text:
        compact = re.sub(r"\s+|<[^<>]{1,128}>", "", text)
        hits = _DEEPL_UPDATE.findall(compact)
        if hits:
            notices.add("版本升级通知")
        if len(hits) > 1:
            notices.add("多语版本升级通知")
    if _WEB_PAGE.search(text):
        notices.add("网页")
    if _error_object(text):
        notices.add("错误数据")
    if "<" in text:
        # 有的反向代理只返回标题片段，省略外层 HTML。
        text = re.sub(r" *</?(?:h1|title|center|body)> *", "\n", text)
    if _CHALLENGE.search(text):
        notices.add("验证提示")
    if _LIMIT.search(text):
        notices.add("限流提示")
    if _SERVER_ERROR.search(text):
        notices.add("服务错误")
    return notices


def validate_translation(source: str, result: str) -> str:
    """只拒绝额外出现的服务提示。用户可能正在翻译错误消息或网页本身。"""
    text = _normalized(result) if isinstance(result, str) else ""
    if not text:
        raise InvalidTranslation("翻译服务返回空结果")
    notices = _notices(text)
    if notices:
        unexpected = notices - _notices(_normalized(source))
        if unexpected:
            raise InvalidTranslation("翻译服务返回了" + min(unexpected))
    return result


_NINE = r"(?:上午|早上|早晨|晚上)?(?:[九9](?:点|时)(?:钟|整|00分)?|0?9:00)"
_PROBE = re.compile(
    rf"(?:会议(?:将|会)?(?:于|在|从)?{_NINE}(?:正式)?(?:开始|召开)"
    rf"|{_NINE}(?:开会|(?:开始|召开)会议|会议开始))"
)


def validate_probe(result: str) -> str:
    """指定英文样例译简中，拒绝回显、无关内容以及夹带额外通知的结果。"""
    validate_translation(PROBE_TEXT, result)
    text = re.sub(r"\s+", "", _normalized(result)).rstrip("。.!！")
    if not _PROBE.fullmatch(text):
        raise InvalidTranslation("翻译测试未得到预期的中文译文")
    return result
