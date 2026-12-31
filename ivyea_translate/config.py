"""配置读写：~/.ivyea-translate/config.json

所有默认值集中在 DEFAULT_CONFIG；load 时深合并，缺失键自动补默认，
保证旧版本配置文件升级后不缺字段。
"""
from __future__ import annotations

import json
import os
import threading
from copy import copy, deepcopy
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Any, Dict, List, Tuple

CONFIG_DIR = Path(os.environ.get("IVYEA_TRANSLATE_HOME", str(Path.home() / ".ivyea-translate")))
CONFIG_PATH = CONFIG_DIR / "config.json"

# OpenAI 兼容接口预设：选中后填 base_url，model 给个常用默认，api_key 用户自己填
PROVIDER_PRESETS: Dict[str, Dict[str, str]] = {
    "deepseek": {
        "label": "DeepSeek 官方",
        "base_url": "https://api.deepseek.com/v1",
        "model": "deepseek-chat",
    },
    "openai": {
        "label": "OpenAI",
        "base_url": "https://api.openai.com/v1",
        "model": "gpt-4o-mini",
    },
    "openrouter": {
        "label": "OpenRouter",
        "base_url": "https://openrouter.ai/api/v1",
        "model": "deepseek/deepseek-chat",
    },
    "siliconflow": {
        "label": "硅基流动",
        "base_url": "https://api.siliconflow.cn/v1",
        "model": "deepseek-ai/DeepSeek-V3",
    },
    "custom": {
        "label": "自定义",
        "base_url": "",
        "model": "",
    },
}

# 目标语言：code -> 中文名（prompt 里用英文名，见 translator.LANGUAGE_NAMES）
LANGUAGES: List[Tuple[str, str]] = [
    ("zh-CN", "简体中文"),
    ("zh-TW", "繁体中文"),
    ("en", "英语"),
    ("ja", "日语"),
    ("ko", "韩语"),
    ("fr", "法语"),
    ("de", "德语"),
    ("es", "西班牙语"),
    ("ru", "俄语"),
    ("pt", "葡萄牙语"),
    ("it", "意大利语"),
    ("ar", "阿拉伯语"),
    ("vi", "越南语"),
    ("th", "泰语"),
]

# 翻译风格：code -> 中文名。american/british 仅当目标语言为英语时生效（UI 会做联动提示）
STYLES: List[Tuple[str, str]] = [
    ("general", "通用"),
    ("american", "美式英语"),
    ("british", "英式英语"),
    ("formal", "正式"),
    ("casual", "口语"),
    ("academic", "学术"),
    ("concise", "简洁"),
]

FREE_PROVIDERS = {"google": "Google", "transmart": "腾讯 TranSmart", "bing": "必应"}


DEFAULT_CONFIG: Dict[str, Any] = {
    "provider": {
        "preset": "deepseek",
        "base_url": PROVIDER_PRESETS["deepseek"]["base_url"],
        "api_key": "",
        "model": PROVIDER_PRESETS["deepseek"]["model"],
        "temperature": 0.3,
        "timeout": 60,
    },
    "translate": {
        # 目标语言："auto"=智能方向(主语言文本→次语言,其余→主语言)，或具体语言码
        "target_language": "auto",
        "primary_language": "zh-CN",    # 自动方向的主语言
        "secondary_language": "en",     # 自动方向的次语言
        "style": "general",
        # 翻译引擎：auto(配了Key用大模型,否则免费,已装本地模型时断网兜底) /
        # free(免费源和已安装的离线模型) / llm / local / deepl(仅官方 API)
        "engine": "auto",
    },
    "email": {
        "target_language": "en",
        "tone": "business",
        "scenario": "email",      # 写作场景：email/message/comment/social/general
        "backtranslate": True,    # 生成后回译校对（确认意思没跑偏）
    },
    "hotkeys": {
        # 仅截图翻译需要全局热键；划词翻译走"Ctrl+C+C"，无需热键
        "screenshot_translate": "<ctrl>+<alt>+s",
        # 原位截图翻译：译文直接盖在原文位置上，不弹窗
        "screenshot_inplace": "<ctrl>+<alt>+d",
    },
    "double_copy": {
        # Ctrl+C+C 触发划词翻译，无需注入按键最可靠
        "enabled": True,
        "window_ms": 700,
        "max_chars": 3000,
    },
    "screenshot": {
        # 截图翻译目标语言；空 = 跟随全局 translate.target_language
        "target_language": "",
    },
    "ocr": {
        # 识别引擎：auto = Windows 系统 OCR 优先（快、零下载）、失败回退 RapidOCR；
        # windows = 只用系统 OCR；rapid = 只用 RapidOCR（小字/复杂排版更准）
        "engine": "auto",
    },
    "ui": {
        "popup_width": 520,
        "history_limit": 100,
        # 外观主题：ivy(常春藤) / starfield(星海) / sakura(樱花)
        # 纯色：mint(清绿) / midnight(墨夜)
        "theme": "ivy",
        "theme_motion": True,     # 背景与横幅的动效（关掉只留静态实拍图，零 CPU）
        "theme_banner": True,     # 标题栏下的主题横幅
        # 前景（卡片）不透明度 0.55~1.0；null = 跟随各主题的默认值
        "card_opacity": None,
        # Windows 用系统原生标题栏（放弃无边框圆角投影）；绕开外壳对分层弹出窗的怪行为
        "native_frame": False,
    },
    "update": {
        "auto_check": True,
        "feed_url": "https://translate.ivyea.com/download/version.json",
        "prompted_version": "",   # 已弹过更新提示的版本，避免每次启动都弹
    },
    "onboarded": False,  # 首次启动显示上手引导后置 True
    "free_engine": {
        "enabled": list(FREE_PROVIDERS),
        "priority": "",   # 用户指定的首选，留空时自动选择
        "preferred": "",  # 最近一次成功的免费端点
    },
    "deepl": {
        "api_key": "",    # 仅主动选择官方 API 时使用，与大模型配置分开
    },
    "local_model": {
        # 用户在设置里选的本地模型 id（见 local_model.MODELS）；下载/启动都按它来
        "model": "hy-mt2-1.8b-q4",
    },
}

#: 已下架的主题（配套素材已从仓库删除），老配置里遇到就归位到默认主题
_REMOVED_THEMES = frozenset({"patriot", "cyber", "alpine"})


def _deep_merge(base: Dict[str, Any], override: Dict[str, Any]) -> Dict[str, Any]:
    """override 覆盖 base，嵌套 dict 递归合并；返回新 dict。"""
    out = deepcopy(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = _deep_merge(out[key], value)
        else:
            out[key] = deepcopy(value)
    return out


class Config:
    """线程安全的配置对象。get/set 走点号路径，save 原子写。"""

    def __init__(self, path: Path = CONFIG_PATH):
        self._path = Path(path)
        self._lock = threading.RLock()
        self._data: Dict[str, Any] = deepcopy(DEFAULT_CONFIG)
        self.load()

    @property
    def path(self) -> Path:
        return self._path

    def load(self) -> None:
        with self._lock:
            if self._path.exists():
                try:
                    with open(self._path, "r", encoding="utf-8") as f:
                        user_data = json.load(f)
                    if isinstance(user_data, dict):
                        self._data = _deep_merge(DEFAULT_CONFIG, user_data)
                        self._migrate()
                except (json.JSONDecodeError, OSError):
                    # 配置损坏时不覆盖用户文件，用默认值继续跑
                    self._data = deepcopy(DEFAULT_CONFIG)

    def _migrate(self) -> None:
        """老配置的默认值升级（用户自定义过的值不动）。"""
        free = self._data["free_engine"]
        if not isinstance(free, dict):
            free = self._data["free_engine"] = deepcopy(DEFAULT_CONFIG["free_engine"])
        enabled = free["enabled"]
        free["enabled"] = [name for name in FREE_PROVIDERS
                           if isinstance(enabled, list) and name in enabled]
        # 旧匿名 DeepL 已下线。移除无效首选，不能把它当成用户对官方 API 的授权。
        for key in ("preferred", "priority"):
            if free[key] not in free["enabled"]:
                free[key] = ""
        ui = self._data.get("ui", {})
        # v0.1.x 默认弹窗宽 420 偏小；等于旧默认值视为未自定义，升到新默认
        if ui.get("popup_width") == 420:
            ui["popup_width"] = DEFAULT_CONFIG["ui"]["popup_width"]
        tr = self._data.get("translate", {})
        # v0.8 起默认智能方向；旧默认 zh-CN 视为未自定义，升级到 auto
        if tr.get("target_language") == "zh-CN":
            tr["target_language"] = "auto"
        # 已移除的主题（红旗/赛博/雪山）：老配置还存着的话，资源目录已经不在，
        # 界面会退回默认主题却显示不出选中项，这里直接把配置也归位
        if ui.get("theme") in _REMOVED_THEMES:
            ui["theme"] = DEFAULT_CONFIG["ui"]["theme"]
        hk = self._data.get("hotkeys", {})
        # 已移除的快捷键/功能：清掉老配置里的残留键，避免误导
        hk.pop("show_main_window", None)
        hk.pop("select_translate", None)   # v0.7 起划词走Ctrl+C+C，不再用热键
        self._data.pop("selection_bubble", None)  # 划词气泡已删除
        # clipboard_watch(复制翻译)已删除；把老的 max_chars 迁到 double_copy。
        # 老配置必无 double_copy（是本版新增），故直接赋值即可保留用户自定义值。
        cw = self._data.pop("clipboard_watch", None)
        if isinstance(cw, dict) and "max_chars" in cw:
            self._data.setdefault("double_copy", {})["max_chars"] = cw["max_chars"]

    def snapshot(self) -> Config:
        """仅在内存中测试尚未保存的设置，不重新读取实际配置。"""
        cfg = copy(self)
        cfg._lock = threading.RLock()
        cfg._data = self.as_dict()
        return cfg

    def save(self) -> None:
        with self._lock:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            # 配置可能含用户密钥。使用仅当前用户可读写的临时文件，关闭后再原子替换。
            tmp = NamedTemporaryFile("w", encoding="utf-8", dir=self._path.parent,
                                     prefix=".config-", delete=False)
            try:
                with tmp:
                    json.dump(self._data, tmp, ensure_ascii=False, indent=2)
                os.replace(tmp.name, self._path)
            finally:
                Path(tmp.name).unlink(missing_ok=True)

    def get(self, dotted_key: str, default: Any = None) -> Any:
        with self._lock:
            node: Any = self._data
            for part in dotted_key.split("."):
                if not isinstance(node, dict) or part not in node:
                    return default
                node = node[part]
            return deepcopy(node)

    def set(self, dotted_key: str, value: Any) -> None:
        with self._lock:
            parts = dotted_key.split(".")
            node = self._data
            for part in parts[:-1]:
                node = node.setdefault(part, {})
            node[parts[-1]] = value

    def as_dict(self) -> Dict[str, Any]:
        with self._lock:
            return deepcopy(self._data)
