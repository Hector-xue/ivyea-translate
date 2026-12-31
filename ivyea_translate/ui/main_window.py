"""主窗口：翻译 / 历史 / 设置 三页签，粉彩玻璃风格。"""
from __future__ import annotations

import json
import logging
import sys
import threading
import time
from typing import List, Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFormLayout,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListView,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QPushButton,
    QScrollArea,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from ..config import Config, LANGUAGES, PROVIDER_PRESETS, STYLES
from ..llm import LLMError
from ..translator import TranslateWorker, is_direct_engine
from . import theme
from .backdrop import Backdrop
from .hero import HeroBanner
from .titlebar import RESIZE_BAND, ShellWindowMixin, TitleBar, apply_frameless
from .widgets import AutoGrowTextEdit


log = logging.getLogger(__name__)


class QComboBox(QComboBox):  # noqa: F811  —— 全模块下拉框统一为"悬停滚轮不改值"
    """悬停时滚轮不改选项（避免误触），并把滚轮交给父级滚动页面；
    下拉列表用 QListView 以保证 QSS 美化生效。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFocusPolicy(Qt.StrongFocus)  # 去掉 WheelFocus：滚轮不再聚焦到它
        self.setView(QListView())
        # 允许随窗口收缩（默认下拉框不肯低于内容宽度，会把整排顶宽导致横向溢出）；
        # 窄到放不下时当前项文字自动省略号，拉宽后恢复
        self.setMinimumWidth(64)  # 关键：允许被压缩（否则最小=内容宽，顶宽整排）
        from PySide6.QtWidgets import QSizePolicy

        # Preferred：有空间时保持内容宽（左对齐紧凑），窗口变窄时收缩并省略号
        self.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)

    def wheelEvent(self, event):
        event.ignore()  # 不消费滚轮 -> 冒泡给 QScrollArea 滚动页面


def _glass_card() -> QWidget:
    card = QWidget()
    card.setObjectName("GlassCard")
    return card


def _row_label(text: str, pad_top: int = 7) -> QLabel:
    """表单左侧标签。

    字段整体顶对齐（字段里可能带一行说明，垂直居中会让标签飘到说明中间），
    再用 pad_top 把标签文字压到控件首行的视觉中线上；控件高度不同的行
    （复选框、纯文本状态）自己传 pad_top。
    """
    label = QLabel(text)
    label.setStyleSheet(f"padding-top: {pad_top}px; background: transparent;")
    return label


def _with_hint(field, hint: str) -> QWidget:
    """把控件和它的浅色说明合成一个表单 field：说明紧贴控件下方并左对齐。

    之前是 form.addRow("", hint) 让说明单独占一行 —— 说明没有控件的内边距，
    文字比控件里的文字左移 13px，看着两头不靠；行间距又把它和所属控件拉开。
    """
    box = QWidget()
    v = QVBoxLayout(box)
    v.setContentsMargins(0, 0, 0, 0)
    v.setSpacing(4)
    if isinstance(field, QWidget):
        v.addWidget(field)
    else:
        v.addLayout(field)
    label = QLabel(hint)
    label.setObjectName("FieldHint")
    label.setWordWrap(True)
    # 说明里出现 <ctrl>+<alt>+s 这类尖括号时，QLabel 会当富文本标签吞掉
    label.setTextFormat(Qt.PlainText)
    v.addWidget(label)
    return box


def _scrollable(inner: QWidget) -> QScrollArea:
    """把页面包进滚动容器：窗口变小时整页滚动，不再挤压/溢出/裁切。"""
    from .widgets import SmoothScrollArea

    sa = SmoothScrollArea()
    sa.setWidgetResizable(True)
    sa.setFrameShape(QScrollArea.NoFrame)
    sa.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
    sa.setStyleSheet(
        "QScrollArea { background: transparent; }"
        " QScrollArea > QWidget > QWidget { background: transparent; }"
    )
    sa.setWidget(inner)
    return sa


class _ElideLabel(QLabel):
    """单行标签：文本超宽时右侧省略号，且不会把最小宽度顶大（避免横向溢出）。"""

    def __init__(self, text: str = "", parent=None):
        super().__init__(parent)
        self._full = text
        super().setText(text)

    def setFullText(self, text: str) -> None:
        self._full = text
        self._apply()

    def _apply(self) -> None:
        fm = self.fontMetrics()
        super().setText(fm.elidedText(self._full, Qt.ElideRight, max(16, self.width())))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._apply()

    def minimumSizeHint(self):
        from PySide6.QtCore import QSize
        return QSize(16, super().minimumSizeHint().height())


class _ThemeChip(QWidget):
    """设置页里的一枚主题卡：实拍底图缩略 + 主题名，点一下即时换肤。"""

    picked = Signal(str)

    def __init__(self, key: str, parent=None):
        super().__init__(parent)
        self.key = key
        self.setObjectName("ThemeCard")
        self.setAttribute(Qt.WA_StyledBackground, True)  # 否则 QSS 卡片背景不绘制
        self.setCursor(Qt.PointingHandCursor)
        v = QVBoxLayout(self)
        v.setContentsMargins(6, 6, 6, 5)
        v.setSpacing(4)
        self.thumb = QLabel()
        self.thumb.setFixedSize(128, 72)
        self.thumb.setScaledContents(True)
        self.thumb.setAttribute(Qt.WA_TransparentForMouseEvents, True)

        path = theme.theme_asset("thumb.jpg", key)
        pm = QPixmap(path) if path else QPixmap()
        if pm.isNull():
            pm = self._swatch(key)          # 纯色主题没有照片，画一枚配色小样
        self.thumb.setPixmap(pm)
        v.addWidget(self.thumb, 0, Qt.AlignHCenter)
        self.name = QLabel(theme.theme_label(key))
        self.name.setObjectName("ThemeName")
        self.name.setAlignment(Qt.AlignCenter)
        self.name.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        v.addWidget(self.name)


    @staticmethod
    def _swatch(key: str) -> "QPixmap":
        """纯色主题的预览小样：底色 + 一张卡 + 一枚主色药丸，一眼看出是什么调子。"""
        from PySide6.QtCore import QRectF
        from PySide6.QtGui import QColor, QLinearGradient, QPainter

        t = theme.spec(key)
        w, h = 256, 144
        pm = QPixmap(w, h)
        p = QPainter(pm)
        p.setRenderHint(QPainter.Antialiasing, True)
        g = QLinearGradient(0, 0, w * 0.7, h)
        b0, b1, b2 = t["base"]
        g.setColorAt(0.0, QColor(b0))
        g.setColorAt(0.55, QColor(b1))
        g.setColorAt(1.0, QColor(b2))
        p.fillRect(0, 0, w, h, g)
        p.setBrush(QColor(t["card"]))
        p.setPen(QColor(t["card_border"]))
        p.drawRoundedRect(QRectF(26, 30, w - 52, h - 62), 12, 12)
        p.setBrush(QColor(t["accent"]))
        p.setPen(Qt.NoPen)
        p.drawRoundedRect(QRectF(w - 104, h - 62, 60, 20), 10, 10)
        p.setBrush(QColor(t["ink3"]))
        p.drawRoundedRect(QRectF(46, 52, 96, 9), 4, 4)
        p.drawRoundedRect(QRectF(46, 70, 140, 9), 4, 4)
        p.end()
        return pm

    def set_selected(self, on: bool) -> None:
        # 用 objectName 切换而不是动态属性：动态属性在 PySide6 里回读不稳，
        # 属性选择器实测不命中（titlebar 里踩过同一个坑）
        self.setObjectName("ThemeCardOn" if on else "ThemeCard")
        self.name.setObjectName("ThemeNameOn" if on else "ThemeName")
        for w in (self, self.name):
            w.style().unpolish(w)
            w.style().polish(w)

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.picked.emit(self.key)


class _HistoryRow(QWidget):
    """历史条目卡片：时间/语言（弱）+ 原文（弱）+ 译文（醒目），双击回填。"""

    activated = Signal()

    def __init__(self, meta: str, source: str, result: str, parent=None):
        super().__init__(parent)
        self.setObjectName("HistRow")
        self.setAttribute(Qt.WA_StyledBackground, True)  # 否则 QSS 卡片背景/边框不绘制
        v = QVBoxLayout(self)
        v.setContentsMargins(14, 9, 14, 11)
        v.setSpacing(3)
        m = QLabel(meta)
        m.setObjectName("HistMeta")
        s = _ElideLabel(source)
        s.setObjectName("HistSrc")
        r = _ElideLabel(result)
        r.setObjectName("HistRes")
        for w in (m, s, r):
            w.setAttribute(Qt.WA_TransparentForMouseEvents, True)  # 双击落到卡片
            v.addWidget(w)

    def mouseDoubleClickEvent(self, event):
        self.activated.emit()


class MainWindow(ShellWindowMixin, QMainWindow):
    settings_saved = Signal()
    # 测试连接在后台线程跑，结果必须经信号回主线程；
    # 之前用 QTimer.singleShot(0,...) 在非 Qt 线程启动定时器，回调永不执行，
    # 界面会永远停在"测试中…"
    _test_finished = Signal(str, bool)
    _health_finished = Signal(dict)

    def __init__(self, cfg: Config):
        super().__init__()
        self.cfg = cfg
        # 关窗默认藏到托盘；真正退出前由 app 置 True，否则 closeEvent 的
        # ignore() 会把 QEvent::Quit 触发的 closeAllWindows 拒掉，导致退出被取消
        self.really_quit = False
        self._worker: Optional[TranslateWorker] = None
        self._history_path = cfg.path.parent / "history.json"
        self._history: List[dict] = self._load_history()

        self.setWindowTitle("Ivyea Translate · 随手即译")
        self._test_finished.connect(self._show_test_result)
        self._health_finished.connect(self._show_free_health)

        # 无边框 + 透明底：系统白色标题栏去掉，窗体圆角与投影由 ShellWindowMixin 自绘
        self._frameless = apply_frameless(self, native_frame=bool(cfg.get("ui.native_frame", False)))
        if self._frameless:
            self.setMouseTracking(True)  # 贴边时光标变缩放箭头
        if self._native_chrome:
            # 先建原生窗口再补系统样式（WS_CAPTION|WS_THICKFRAME）、摘掉分层、开 DWM 按像素 alpha 合成；
            # 之后 WM_NCCALCSIZE 由 nativeEvent 接管，把非客户区算成 0
            from . import winshell

            if not winshell.install_native_chrome(int(self.winId())):
                self._native_chrome = False

        root = QWidget()
        root.setObjectName("Root")
        root.setMouseTracking(True)
        self.setCentralWidget(root)
        self._root_layout = QVBoxLayout(root)
        margin = self._shell_margin()
        self._root_layout.setContentsMargins(margin, margin, margin, margin)
        self._root_layout.setSpacing(0)

        # Shell = 看得见的那扇窗（圆角 + 描边 + 渐变），内容全挂在它上面
        self.shell = QWidget()
        self.shell.setObjectName("Shell")
        self.shell.setAttribute(Qt.WA_StyledBackground, True)
        self.shell.setMouseTracking(True)
        self._root_layout.addWidget(self.shell)
        outer = QVBoxLayout(self.shell)
        outer.setContentsMargins(0, 6, 0, 0)
        outer.setSpacing(0)

        # 主题背景层：实拍底图 + 动效，沉在 Shell 最底下、不吃鼠标事件
        motion_on = bool(cfg.get("ui.theme_motion", True))
        self.backdrop = Backdrop(self.shell, motion_enabled=motion_on)
        self.backdrop.lower()

        # 标题栏即应用头部（Mac 上保留原生红绿灯，这里只当横幅不画窗口按钮）
        self.titlebar = TitleBar("Ivyea Translate", with_buttons=self._frameless, parent=self.shell)
        self.head_status = self.titlebar.status  # 兼容旧引用
        outer.addWidget(self.titlebar)

        # 主题横幅（可收起）
        self.hero = HeroBanner(self.shell, motion_enabled=motion_on)
        self.hero.collapse_requested.connect(self._collapse_hero)
        self.hero.setVisible(bool(cfg.get("ui.theme_banner", True)))
        outer.addWidget(self.hero)
        self._sync_backdrop_band()

        body = QWidget()
        body.setMouseTracking(True)
        body_lay = QVBoxLayout(body)
        body_lay.setContentsMargins(16, 2, 16, 14)
        body_lay.setSpacing(8)
        outer.addWidget(body, 1)

        self.tabs = QTabWidget()
        self.tabs.addTab(self._build_translate_tab(), "翻译")
        self.tabs.addTab(self._build_email_tab(), "写作")
        self.tabs.addTab(self._build_history_tab(), "历史")
        self.tabs.addTab(self._build_settings_tab(), "设置")
        body_lay.addWidget(self.tabs, 1)

        # 默认高度按"翻译页正好装下两张卡"给，之前 780 高多出一大片空底
        self.resize(760, 620)
        # 各页有滚动容器兜底纵向；横向的下限由内容里不能再窄的那排决定（外观卡 3 列主题
        # 缩略图 + 动效/横幅/透明度一排 ≈ 513px），窄于它右边会被裁而不是出滚动条
        self.setMinimumSize(600, 430)

    # ================= 翻译页 =================

    def _build_translate_tab(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 6, 6, 8)
        lay.setSpacing(10)

        card = _glass_card()
        card_lay = QVBoxLayout(card)
        card_lay.setContentsMargins(16, 13, 16, 14)
        card_lay.setSpacing(10)

        # 语言/风格选择行
        opts = QHBoxLayout()
        opts.addWidget(QLabel("目标语言"))
        self.lang_combo = QComboBox()
        self.lang_combo.addItem(self._auto_label(), "auto")  # 智能方向
        for code, label in LANGUAGES:
            self.lang_combo.addItem(label, code)
        self._select_combo_data(self.lang_combo, self.cfg.get("translate.target_language"))
        self.lang_combo.currentIndexChanged.connect(self._on_lang_style_changed)
        opts.addWidget(self.lang_combo)
        opts.addSpacing(12)
        opts.addWidget(QLabel("风格"))
        self.style_combo = QComboBox()
        for code, label in STYLES:
            self.style_combo.addItem(label, code)
        self._select_combo_data(self.style_combo, self.cfg.get("translate.style"))
        self.style_combo.currentIndexChanged.connect(self._on_lang_style_changed)
        opts.addWidget(self.style_combo)
        self.style_hint = QLabel("")
        self.style_hint.setObjectName("Hint")
        opts.addWidget(self.style_hint)
        opts.addStretch(1)
        card_lay.addLayout(opts)

        self.source_edit = AutoGrowTextEdit(min_height=88)
        self.source_edit.setPlaceholderText("输入或粘贴要翻译的内容…（Ctrl+Enter 翻译）")
        card_lay.addWidget(self.source_edit)

        btn_row = QHBoxLayout()
        from ..platform_ui import double_copy_label

        hint = QLabel("选中文字后按 {copy} 即翻译 · 截图翻译 {shot}".format(
            copy=double_copy_label(),
            shot=self._pretty_hotkey(self.cfg.get("hotkeys.screenshot_translate", "")),
        ))
        hint.setObjectName("Hint")
        hint.setWordWrap(True)  # 窄窗自动换行，避免长文案顶宽导致横向溢出
        # 只给提示一个伸展位：再加 addStretch 会把空间对半分，宽窗里提示也被迫折行
        btn_row.addWidget(hint, 1)
        self.source_count = self._count_label()
        btn_row.addWidget(self.source_count)
        self.clear_btn = QPushButton("清空")
        self.clear_btn.setObjectName("Ghost")
        self.clear_btn.clicked.connect(self._clear_translate)
        btn_row.addWidget(self.clear_btn)
        self.translate_btn = QPushButton("翻译")
        self.translate_btn.setObjectName("Primary")
        self.translate_btn.setMinimumWidth(120)
        self.translate_btn.clicked.connect(self._on_translate_clicked)
        btn_row.addWidget(self.translate_btn)
        card_lay.addLayout(btn_row)

        result_card = _glass_card()
        res_lay = QVBoxLayout(result_card)
        res_lay.setContentsMargins(16, 12, 16, 13)
        res_head = QHBoxLayout()
        rt = QLabel("译文")
        rt.setObjectName("CardTitle")
        res_head.addWidget(rt)
        self.result_count = self._count_label()
        res_head.addWidget(self.result_count)
        res_head.addStretch(1)
        self.copy_result_btn = QPushButton("复制译文")
        self.copy_result_btn.setObjectName("Ghost")
        self.copy_result_btn.clicked.connect(self._copy_result)
        res_head.addWidget(self.copy_result_btn)
        res_lay.addLayout(res_head)
        self.result_view = AutoGrowTextEdit(min_height=140)
        self.result_view.setReadOnly(True)
        self.result_view.setPlaceholderText("译文会出现在这里")
        # 译文区跟着窗口长：否则窗口高度一大，底下就空出一整片没人用的留白
        self.result_view.set_free()
        res_lay.addWidget(self.result_view, 1)

        lay.addWidget(card)
        lay.addWidget(result_card, 1)

        self.source_edit.installEventFilter(self)
        # 源文被清空时译文一起清掉，不再残留上一条结果（译文只读，用户手删不掉）
        self.source_edit.textChanged.connect(self._on_source_changed)
        # 源文这一侧还要按当前引擎给长文本提示，走带预警的绑定
        self._bind_counter(self.source_edit, self.source_count, warn=True)
        self._bind_counter(self.result_view, self.result_count)
        self._on_lang_style_changed()
        return _scrollable(page)

    # ---------- 字符统计 ----------

    @staticmethod
    def _count_label() -> QLabel:
        """计数标签：走全局 QSS 的 #Hint，换肤自动跟色（预警态才内联覆盖）。"""
        lb = QLabel("")
        lb.setObjectName("Hint")
        return lb

    def _bind_counter(self, edit, label: QLabel, warn: bool = False) -> None:
        """把文本框的字符数常驻显示到 label 上。

        只连 textChanged 就够：setPlainText（清空、历史回填、失败回填）、流式
        insertPlainText、用户手敲，全都会发这个信号，不用在每条业务分支里补调用。
        """
        label.setProperty("countWarn", warn)
        edit.textChanged.connect(lambda e=edit, l=label: self._sync_counter(e, l))
        self._sync_counter(edit, label)

    def _sync_counter(self, edit, label: QLabel) -> None:
        from .. import textstats

        text = edit.toPlainText()
        stats = textstats.count(text)
        label.setText(textstats.brief(stats))
        tip = textstats.detail(stats)
        color = ""
        if label.property("countWarn"):
            note, color = self._length_warning(stats.chars, text)
            if note:
                tip = f"{tip}\n\n{note}" if tip else note
        label.setToolTip(tip)
        # 内联样式会盖过全局 QSS，换肤后不跟色 → restyle() 里会重跑本方法补上
        label.setStyleSheet(f"color: {color}; background: transparent;" if color else "")

    def _length_warning(self, chars: int, text: str = "") -> tuple:
        """长文本提示（文案, 颜色）。只说代码里真实存在的限制，不编阈值。

        - 免费引擎 MAX_CHUNK：超了会切块串行请求，内容不丢但段间互不参照
        - double_copy.max_chars：真硬限，超了双击复制**静默不翻**（clipboard_watch），
          主窗口本身不受这个限制，得说清楚，否则用户以为这里也翻不了
        """
        from ..free_engine import MAX_CHUNK, split_for_translate, uses_free_engine

        hard = int(self.cfg.get("double_copy.max_chars", 3000) or 0)
        if hard > 0 and chars > hard:
            return (f"超过 {hard} 字符：双击复制的划词翻译不会触发"
                    f"（设置 → 划词翻译 可调）。主窗口不受此限，仍会完整翻译。",
                    theme.DANGER)
        if chars > MAX_CHUNK and uses_free_engine(self.cfg):
            # 段数直接问真正干活的那个切分函数，别按 chars/MAX_CHUNK 估——它是按
            # 段落边界切的，估出来的数和实际请求数对不上
            n = len(split_for_translate(text))
            return (f"免费引擎按 {MAX_CHUNK} 字符切段，本次分 {n} 段分别请求，"
                    f"段与段之间互不参照。配置 API Key 改用大模型可整篇翻译。",
                    theme.ACCENT)
        return ("", "")

    def _refresh_counters(self) -> None:
        """换肤 / 换引擎后重算各计数（预警色是内联样式，不跟全局 QSS 走）。"""
        for edit_name, label_name in (
            ("source_edit", "source_count"),
            ("result_view", "result_count"),
            ("email_source", "email_source_count"),
            ("email_body", "email_body_count"),
        ):
            edit = getattr(self, edit_name, None)
            label = getattr(self, label_name, None)
            if edit is not None and label is not None:
                self._sync_counter(edit, label)

    def _on_source_changed(self) -> None:
        if self.source_edit.toPlainText().strip():
            return
        if self._worker is not None and self._worker.isRunning():
            return  # 翻译进行中不打断流式回填
        self.result_view.setPlainText("")

    @staticmethod
    def _detach_worker(worker) -> None:
        """cancel 是协作式的，已在途的 chunk/finished 仍可能回填 → 断开信号再清空。"""
        if worker is None:
            return
        worker.cancel()
        for sig in (worker.chunk, worker.finished_ok, worker.failed):
            try:
                sig.disconnect()
            except (RuntimeError, TypeError):
                pass

    def _clear_translate(self) -> None:
        if self._worker is not None and self._worker.isRunning():
            self._detach_worker(self._worker)
            self.translate_btn.setEnabled(True)
            self.translate_btn.setText("翻译")
        self.source_edit.setPlainText("")
        self.result_view.setPlainText("")
        self.source_edit.setFocus()

    def eventFilter(self, obj, event):
        if obj is self.source_edit and event.type() == event.Type.KeyPress:
            if event.key() in (Qt.Key_Return, Qt.Key_Enter) and event.modifiers() & Qt.ControlModifier:
                self._on_translate_clicked()
                return True
        return super().eventFilter(obj, event)

    @staticmethod
    def _select_combo_data(combo: QComboBox, data) -> None:
        idx = combo.findData(data)
        if idx >= 0:
            combo.setCurrentIndex(idx)

    @staticmethod
    def _pretty_hotkey(combo: str) -> str:
        from ..platform_ui import pretty_hotkey

        return pretty_hotkey(combo)

    @staticmethod
    def _lang_label(code: str) -> str:
        return dict(LANGUAGES).get(code, code)

    def _auto_label(self) -> str:
        primary = self._lang_label(self.cfg.get("translate.primary_language", "zh-CN"))
        secondary = self._lang_label(self.cfg.get("translate.secondary_language", "en"))
        return f"自动（{primary} ↔ {secondary}）"

    def _resolve_target_lang(self, text: str, setting: str) -> str:
        if setting == "auto":
            from ..langdetect import choose_target

            return choose_target(
                text,
                self.cfg.get("translate.primary_language", "zh-CN"),
                self.cfg.get("translate.secondary_language", "en"),
            )
        return setting

    def _on_lang_style_changed(self) -> None:
        lang = self.lang_combo.currentData()
        style = self.style_combo.currentData()
        if style in ("american", "british") and lang not in ("en", "auto"):
            self.style_hint.setText("（美式/英式仅目标为英语时生效）")
        else:
            self.style_hint.setText("")
        self.cfg.set("translate.target_language", lang)
        self.cfg.set("translate.style", style)
        self.cfg.save()

    def _on_translate_clicked(self) -> None:
        text = self.source_edit.toPlainText().strip()
        if not text:
            return
        if self._worker is not None and self._worker.isRunning():
            self._worker.cancel()
        from ..free_engine import resolve_engine

        try:
            client = resolve_engine(self.cfg)
        except LLMError as e:
            self.result_view.setPlainText(str(e))
            return
        self.result_view.setPlainText("")
        self.translate_btn.setEnabled(False)
        self.translate_btn.setText("翻译中…")
        style = self.style_combo.currentData()
        target = self._resolve_target_lang(text, self.lang_combo.currentData())
        self._worker = TranslateWorker(client, text, target, style, parent=self)
        self._worker.chunk.connect(self._append_result)
        self._worker.finished_ok.connect(lambda full: self._translate_done(text, full, target, style))
        self._worker.failed.connect(self._translate_failed)
        self._worker.start()

    def _append_result(self, piece: str) -> None:
        self.result_view.moveCursor(self.result_view.textCursor().MoveOperation.End)
        self.result_view.insertPlainText(piece)

    def _translate_done(self, source: str, result: str, lang: str, style: str) -> None:
        self.translate_btn.setEnabled(True)
        self.translate_btn.setText("翻译")
        self.add_history(source, result, lang, style)

    def _translate_failed(self, message: str) -> None:
        self.translate_btn.setEnabled(True)
        self.translate_btn.setText("翻译")
        self.result_view.setPlainText(message)

    def _copy_result(self) -> None:
        text = self.result_view.toPlainText()
        if text:
            from PySide6.QtGui import QGuiApplication
            from PySide6.QtWidgets import QApplication

            app = QApplication.instance()
            if app and hasattr(app, "mark_own_copy"):
                app.mark_own_copy(text)
            QGuiApplication.clipboard().setText(text)

    # ================= 邮件页 =================

    def _build_email_tab(self) -> QWidget:
        from ..translator import EMAIL_TONES

        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 6, 6, 8)
        lay.setSpacing(10)

        card = _glass_card()
        card_lay = QVBoxLayout(card)
        card_lay.setContentsMargins(16, 13, 16, 14)
        card_lay.setSpacing(10)

        from ..translator import COMPOSE_SCENARIOS

        opts = QHBoxLayout()
        opts.addWidget(QLabel("场景"))
        self.email_scenario_combo = QComboBox()
        for code, (label, _desc, _sub) in COMPOSE_SCENARIOS.items():
            self.email_scenario_combo.addItem(label, code)
        self._select_combo_data(self.email_scenario_combo, self.cfg.get("email.scenario", "email"))
        self.email_scenario_combo.currentIndexChanged.connect(self._on_scenario_changed)
        opts.addWidget(self.email_scenario_combo)
        opts.addSpacing(10)
        opts.addWidget(QLabel("目标语言"))
        self.email_lang_combo = QComboBox()
        for code, label in LANGUAGES:
            self.email_lang_combo.addItem(label, code)
        self._select_combo_data(self.email_lang_combo, self.cfg.get("email.target_language", "en"))
        opts.addWidget(self.email_lang_combo)
        opts.addSpacing(10)
        opts.addWidget(QLabel("语气"))
        self.email_tone_combo = QComboBox()
        for code, (label, _rule) in EMAIL_TONES.items():
            self.email_tone_combo.addItem(label, code)
        self._select_combo_data(self.email_tone_combo, self.cfg.get("email.tone", "business"))
        opts.addWidget(self.email_tone_combo)
        opts.addStretch(1)
        card_lay.addLayout(opts)

        self.email_hint = QLabel("")
        self.email_hint.setObjectName("Hint")
        self.email_hint.setWordWrap(True)
        card_lay.addWidget(self.email_hint)

        self.email_source = AutoGrowTextEdit(min_height=100)
        card_lay.addWidget(self.email_source)

        # 草稿清空时结果一起清掉（结果只读，用户手删不掉）
        self.email_source.textChanged.connect(self._on_email_source_changed)

        btn_row = QHBoxLayout()
        btn_row.addStretch(1)
        self.email_source_count = self._count_label()
        btn_row.addWidget(self.email_source_count)
        self.email_clear_btn = QPushButton("清空")
        self.email_clear_btn.setObjectName("Ghost")
        self.email_clear_btn.clicked.connect(self._clear_email)
        btn_row.addWidget(self.email_clear_btn)
        self.email_btn = QPushButton("生成")
        self.email_btn.setObjectName("Primary")
        self.email_btn.setMinimumWidth(130)
        self.email_btn.clicked.connect(self._on_email_clicked)
        btn_row.addWidget(self.email_btn)
        card_lay.addLayout(btn_row)

        result_card = _glass_card()
        res_lay = QVBoxLayout(result_card)
        res_lay.setContentsMargins(16, 12, 16, 13)
        res_lay.setSpacing(8)

        # 主题行（仅邮件场景显示）
        self.email_subject_row = QWidget()
        subj_row = QHBoxLayout(self.email_subject_row)
        subj_row.setContentsMargins(0, 0, 0, 0)
        subj_label = QLabel("主题")
        subj_label.setObjectName("CardTitle")
        subj_row.addWidget(subj_label)
        self.email_subject = QLineEdit()
        self.email_subject.setReadOnly(True)
        self.email_subject.setPlaceholderText("自动总结的邮件主题会出现在这里")
        subj_row.addWidget(self.email_subject, 1)
        copy_subj_btn = QPushButton("复制主题")
        copy_subj_btn.setObjectName("Ghost")
        copy_subj_btn.clicked.connect(lambda: self._copy_text(self.email_subject.text()))
        subj_row.addWidget(copy_subj_btn)
        res_lay.addWidget(self.email_subject_row)

        body_head = QHBoxLayout()
        self.email_body_label = QLabel("正文")
        self.email_body_label.setObjectName("CardTitle")
        body_head.addWidget(self.email_body_label)
        self.email_body_count = self._count_label()
        body_head.addWidget(self.email_body_count)
        body_head.addStretch(1)
        copy_body_btn = QPushButton("复制")
        copy_body_btn.setObjectName("Ghost")
        copy_body_btn.clicked.connect(lambda: self._copy_text(self.email_body.toPlainText()))
        body_head.addWidget(copy_body_btn)
        res_lay.addLayout(body_head)
        self.email_body = AutoGrowTextEdit(min_height=140)
        self.email_body.setReadOnly(True)
        self.email_body.setPlaceholderText("生成的地道外语会出现在这里")
        self.email_body.set_free()  # 正文跟着窗口长，底部不留死白
        res_lay.addWidget(self.email_body, 1)

        # 回译校对：把生成结果译回母语，确认意思没跑偏
        self.email_backtrans_label = QLabel("回译校对")
        self.email_backtrans_label.setObjectName("Hint")
        res_lay.addWidget(self.email_backtrans_label)
        self.email_backtrans = AutoGrowTextEdit(min_height=110)
        self.email_backtrans.setReadOnly(True)
        self.email_backtrans.setPlaceholderText("生成后自动把结果译回母语，供你确认含义")
        self.email_backtrans.setStyleSheet(f"color: {theme.TEXT_SECONDARY}; font-size: 13px;")
        res_lay.addWidget(self.email_backtrans)

        lay.addWidget(card)
        lay.addWidget(result_card, 1)
        # 写作页走的是大模型（免费引擎不会改写），不受免费引擎切段和划词上限影响，
        # 所以只计数不预警——在这里报那两条限制是误导
        self._bind_counter(self.email_source, self.email_source_count)
        self._bind_counter(self.email_body, self.email_body_count)
        self._on_scenario_changed()
        return _scrollable(page)

    def _on_scenario_changed(self) -> None:
        from ..translator import COMPOSE_SCENARIOS

        scen = self.email_scenario_combo.currentData()
        _name, _desc, want_subject = COMPOSE_SCENARIOS.get(scen, COMPOSE_SCENARIOS["general"])
        self.email_subject_row.setVisible(want_subject)
        hints = {
            "email": "用母语写要点，生成目标语言的地道邮件并自动拟主题",
            "message": "用母语写想说的，生成地道的外语聊天消息（Slack / 微信 / Teams）",
            "comment": "用母语写意见，生成简洁专业的外语评论 / PR 留言",
            "social": "用母语写想法，生成适合社媒的地道外语贴文",
            "general": "用母语写下要点，生成地道的目标语言文字",
        }
        placeholders = {
            "email": "例如：告诉客户发货推迟三天，物流拥堵导致，表达歉意并给 5% 折扣",
            "message": "例如：跟同事说接口改好了，让他有空一起联调下",
            "comment": "例如：这函数没处理空值，建议加判断；另外命名可以更清晰",
            "social": "例如：分享我做了个免费划词翻译小工具，欢迎试用",
            "general": "用母语写下你想表达的内容…",
        }
        self._scenario_hint = hints.get(scen, hints["general"])
        self.email_hint.setText(self._scenario_hint)
        self.email_source.setPlaceholderText(placeholders.get(scen, placeholders["general"]))
        self.email_body_label.setText("正文" if want_subject else "生成结果")
        self.cfg.set("email.scenario", scen)
        self.cfg.save()

    def _on_email_source_changed(self) -> None:
        if self.email_source.toPlainText().strip():
            return
        worker = getattr(self, "_email_worker", None)
        if worker is not None and worker.isRunning():
            return  # 生成进行中不打断流式回填
        self._reset_email_results()

    def _reset_email_results(self) -> None:
        self.email_subject.clear()
        self.email_body.setPlainText("")
        self.email_backtrans.setPlainText("")

    def _clear_email(self) -> None:
        for name in ("_email_worker", "_bt_worker"):
            worker = getattr(self, name, None)
            if worker is not None and worker.isRunning():
                self._detach_worker(worker)
        self.email_btn.setEnabled(True)
        self.email_btn.setText("生成")
        self.email_source.setPlainText("")
        self._reset_email_results()
        self.email_source.setFocus()

    def _copy_text(self, text: str) -> None:
        if text:
            from PySide6.QtGui import QGuiApplication
            from PySide6.QtWidgets import QApplication

            app = QApplication.instance()
            if app and hasattr(app, "mark_own_copy"):
                app.mark_own_copy(text)
            QGuiApplication.clipboard().setText(text)

    def _on_email_clicked(self) -> None:
        from ..translator import build_compose_messages

        text = self.email_source.toPlainText().strip()
        if not text:
            return
        if getattr(self, "_email_worker", None) is not None and self._email_worker.isRunning():
            self._email_worker.cancel()
        from ..free_engine import resolve_engine

        # 仅支持直译的引擎不能接收改写提示词。
        try:
            client = resolve_engine(self.cfg)
        except LLMError as e:
            self.email_body.setPlainText(str(e))
            return
        scen = self.email_scenario_combo.currentData()
        lang = self.email_lang_combo.currentData()
        tone = self.email_tone_combo.currentData()
        self.cfg.set("email.scenario", scen)
        self.cfg.set("email.target_language", lang)
        self.cfg.set("email.tone", tone)
        self.cfg.save()
        self._reset_email_results()
        self.email_btn.setEnabled(False)
        self.email_btn.setText("生成中…")
        self._email_direct_mode = is_direct_engine(client)
        if self._email_direct_mode:
            name = "免费翻译引擎" if getattr(client, "is_free", False) else "DeepL 官方 API"
            self.email_hint.setText(
                f"{name} 仅支持直译。如需改写和调整语气，请在设置中选择「我的大模型」。")
            self._email_worker = TranslateWorker(client, text, lang, "general", parent=self)
        else:
            self.email_hint.setText(self._scenario_hint)
            self._email_worker = TranslateWorker(
                client, text, lang, "general", parent=self,
                messages=build_compose_messages(text, lang, scen, tone),
            )
        self._email_worker.chunk.connect(self._append_email_chunk)
        self._email_worker.finished_ok.connect(lambda full, s=text, sc=scen: self._email_done(s, full, sc))
        self._email_worker.failed.connect(self._email_failed)
        self._email_worker.start()

    def _append_email_chunk(self, piece: str) -> None:
        self.email_body.moveCursor(self.email_body.textCursor().MoveOperation.End)
        self.email_body.insertPlainText(piece)

    def _email_done(self, source: str, full: str, scenario: str) -> None:
        from ..translator import parse_compose_output

        if getattr(self, "_email_direct_mode", False):
            subject, body = "", full.strip()   # 直译没有主题行
        else:
            subject, body = parse_compose_output(full, scenario)
        self.email_subject.setText(subject)
        self.email_body.setPlainText(body)
        self.email_btn.setEnabled(True)
        self.email_btn.setText("生成")
        self.add_history(source, (f"【主题】{subject}\n{body}" if subject else body),
                         self.email_lang_combo.currentData(), "compose")
        # 回译校对：把结果译回母语，确认意思没跑偏。主题也是生成物，一并回译
        # （作为第一段），不能只校正文
        if bool(self.cfg.get("email.backtranslate", True)):
            combined = f"{subject}\n\n{body}" if subject.strip() else body
            if combined.strip():
                self._run_backtranslation(combined)

    def _run_backtranslation(self, body: str) -> None:
        from ..free_engine import resolve_engine

        try:
            client = resolve_engine(self.cfg)   # 回译是纯翻译，免费引擎同样能做
        except LLMError:
            return
        primary = self.cfg.get("translate.primary_language", "zh-CN")
        self.email_backtrans.setPlainText("回译中…")
        self._bt_worker = TranslateWorker(client, body, primary, "general", parent=self)
        self._bt_worker.finished_ok.connect(lambda full: self.email_backtrans.setPlainText(full))
        self._bt_worker.failed.connect(lambda m: self.email_backtrans.setPlainText(""))
        self._bt_worker.start()

    def _email_failed(self, message: str) -> None:
        self.email_btn.setEnabled(True)
        self.email_btn.setText("优化并翻译")
        self.email_body.setPlainText(message)

    # ================= 历史页 =================

    def _build_history_tab(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 6, 0, 0)
        head = QHBoxLayout()
        tip = QLabel("最近翻译（双击回填到翻译页）")
        tip.setObjectName("Hint")
        head.addWidget(tip)
        head.addStretch(1)
        clear_btn = QPushButton("清空")
        clear_btn.setObjectName("Ghost")
        clear_btn.clicked.connect(self._clear_history)
        head.addWidget(clear_btn)
        lay.addLayout(head)
        self.history_list = QListWidget()
        self.history_list.setObjectName("HistList")
        self.history_list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)  # 不再有丑横条
        self.history_list.setSelectionMode(QListWidget.NoSelection)
        self.history_list.setSpacing(6)
        self.history_list.setFrameShape(QListWidget.NoFrame)
        self.history_list.setUniformItemSizes(False)
        lay.addWidget(self.history_list, 1)
        self._refresh_history_list()
        return page

    def _load_history(self) -> List[dict]:
        if self._history_path.exists():
            try:
                with open(self._history_path, "r", encoding="utf-8") as f:
                    data = json.load(f)
                if isinstance(data, list):
                    return data
            except (json.JSONDecodeError, OSError):
                pass
        return []

    def _save_history(self) -> None:
        try:
            self._history_path.parent.mkdir(parents=True, exist_ok=True)
            with open(self._history_path, "w", encoding="utf-8") as f:
                json.dump(self._history, f, ensure_ascii=False, indent=1)
        except OSError:
            pass

    def add_history(self, source: str, result: str, lang: str, style: str) -> None:
        from ..translation_guard import InvalidTranslation, validate_translation

        try:
            validate_translation(source, result)
        except InvalidTranslation:
            return
        limit = int(self.cfg.get("ui.history_limit", 100))
        self._history.insert(0, {
            "ts": time.strftime("%Y-%m-%d %H:%M"),
            "source": source,
            "result": result,
            "lang": lang,
            "style": style,
        })
        del self._history[limit:]
        self._save_history()
        self._refresh_history_list()

    def _refresh_history_list(self) -> None:
        if not hasattr(self, "history_list"):
            return
        from PySide6.QtCore import QSize

        self.history_list.clear()
        if not self._history:
            item = QListWidgetItem("还没有翻译记录")
            item.setFlags(Qt.NoItemFlags)
            item.setTextAlignment(Qt.AlignCenter)
            self.history_list.addItem(item)
            return
        lang_names = dict(LANGUAGES)
        for entry in self._history:
            src = entry["source"].replace("\n", " ").strip()
            res = entry["result"].replace("\n", " ").strip()
            code = entry.get("lang", "")
            lang_label = "自动" if code == "auto" else lang_names.get(code, code)
            meta = f"{entry['ts']}    {lang_label}" if lang_label else entry["ts"]
            row = _HistoryRow(meta, src, "→ " + res)
            row.activated.connect(lambda e=entry: self._activate_entry(e))
            item = QListWidgetItem()
            item.setSizeHint(QSize(0, row.sizeHint().height()))
            self.history_list.addItem(item)
            self.history_list.setItemWidget(item, row)

    def _activate_entry(self, entry: dict) -> None:
        self.source_edit.setPlainText(entry["source"])
        self.result_view.setPlainText(entry["result"])
        self.tabs.setCurrentIndex(0)

    def _clear_history(self) -> None:
        self._history = []
        self._save_history()
        self._refresh_history_list()

    # ================= 设置页 =================

    def _build_settings_tab(self) -> QWidget:
        # 外层滚动容器：窗口缩小/全屏拉伸时表单保持自然高度，不被压矮或抻高
        from .widgets import SmoothScrollArea

        scroll = SmoothScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.NoFrame)
        # 设置页只许纵向滚：任何一个长文案把内容撑宽都不该变成横向滚动条 +
        # 点保存后整页往右跑（焦点自动 ensureVisible 拽的）。宽度靠控件自己换行
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setStyleSheet("QScrollArea { background: transparent; } QScrollArea > QWidget > QWidget { background: transparent; }")
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 6, 6, 8)
        lay.setSpacing(10)
        scroll.setWidget(page)

        # 外观主题卡（放最上面：换肤是一眼能看见效果的设置，藏在底下没意义）
        lay.addWidget(self._build_theme_card())

        # 翻译引擎卡
        eng_card = _glass_card()
        ec = QVBoxLayout(eng_card)
        ec.setContentsMargins(16, 12, 16, 13)
        et = QLabel("翻译引擎")
        et.setObjectName("CardTitle")
        ec.addWidget(et)
        eng_form = QFormLayout()
        eng_form.setHorizontalSpacing(14)
        eng_form.setVerticalSpacing(8)
        eng_form.setLabelAlignment(Qt.AlignLeft | Qt.AlignTop)
        self.engine_combo = QComboBox()
        self.engine_combo.addItem("自动（未配置模型时用免费翻译）", "auto")
        self.engine_combo.addItem("免费翻译（无需配置，开箱即用）", "free")
        self.engine_combo.addItem("我的大模型", "llm")
        self.engine_combo.addItem("本地模型（离线，需先下载）", "local")
        self.engine_combo.addItem("DeepL 官方 API（需密钥）", "deepl")
        self._select_combo_data(self.engine_combo, self.cfg.get("translate.engine", "auto"))
        engine_field = _with_hint(self.engine_combo, "")
        self.engine_hint = engine_field.findChild(QLabel, "FieldHint")
        eng_form.addRow(_row_label("引擎"), engine_field)
        self.deepl_key_edit = QLineEdit(self.cfg.get("deepl.api_key", ""))
        self.deepl_key_edit.setEchoMode(QLineEdit.Password)
        self.deepl_key_edit.setPlaceholderText("输入 DeepL API Key")
        deepl_field = _with_hint(
            self.deepl_key_edit,
            "自动识别 Free 或 Pro。测试用的示例句也会计入用量。",
        )
        eng_form.addRow(_row_label("DeepL 密钥"), deepl_field)
        free_field = self._build_free_controls()
        eng_form.addRow(_row_label("免费引擎"), free_field)
        # 自动互译语言对（目标语言选"自动"时在这两者间智能切换）
        pair_row = QHBoxLayout()
        self.primary_lang_combo = QComboBox()
        self.secondary_lang_combo = QComboBox()
        for code, label in LANGUAGES:
            self.primary_lang_combo.addItem(label, code)
            self.secondary_lang_combo.addItem(label, code)
        self._select_combo_data(self.primary_lang_combo, self.cfg.get("translate.primary_language", "zh-CN"))
        self._select_combo_data(self.secondary_lang_combo, self.cfg.get("translate.secondary_language", "en"))
        pair_row.addWidget(self.primary_lang_combo, 1)
        arrow = QLabel("↔")
        pair_row.addWidget(arrow)
        pair_row.addWidget(self.secondary_lang_combo, 1)
        eng_form.addRow(_row_label("自动互译语言"), _with_hint(
            pair_row,
            "目标语言为「自动」时，左侧语言译为右侧，其余译为左侧。",
        ))
        ec.addLayout(eng_form)
        test_row = QHBoxLayout()
        self.test_result = QLabel()
        self.test_result.setObjectName("Hint")
        self.test_result.setTextFormat(Qt.PlainText)
        self.test_result.setWordWrap(True)
        self.test_result.setMinimumWidth(0)
        test_row.addWidget(self.test_result, 1)
        self.test_btn = QPushButton("测试连接")
        self.test_btn.clicked.connect(self._on_test_connection)
        test_row.addWidget(self.test_btn)
        ec.addLayout(test_row)

        def sync_engine_fields():
            mode = self.engine_combo.currentData()
            eng_form.setRowVisible(deepl_field, mode == "deepl")
            eng_form.setRowVisible(free_field, mode in ("auto", "free"))
            self.engine_hint.setText({
                "auto": "已配大模型密钥时使用大模型，否则用免费引擎。免费引擎均不可用时，尝试已安装的本地模型。",
                "free": "仅使用勾选的免费引擎。全部不可用时，尝试已安装的本地模型。",
                "deepl": "仅在此模式下调用 DeepL 官方 API。",
                "llm": "请在下方配置翻译模型，可用于翻译、改写及语气调整。",
                "local": "翻译内容仅在本机处理。首次使用请先下载下方的本地模型。",
            }[mode])

        self.engine_combo.currentIndexChanged.connect(sync_engine_fields)
        sync_engine_fields()
        lay.addWidget(eng_card)

        # 模型卡
        model_card = _glass_card()
        mc = QVBoxLayout(model_card)
        mc.setContentsMargins(16, 12, 16, 13)
        mt = QLabel("翻译模型（OpenAI 兼容接口）")
        mt.setObjectName("CardTitle")
        mc.addWidget(mt)
        form = QFormLayout()
        form.setHorizontalSpacing(14)
        form.setVerticalSpacing(8)
        form.setLabelAlignment(Qt.AlignLeft | Qt.AlignTop)

        self.preset_combo = QComboBox()
        for key, preset in PROVIDER_PRESETS.items():
            self.preset_combo.addItem(preset["label"], key)
        self._select_combo_data(self.preset_combo, self.cfg.get("provider.preset"))
        self.preset_combo.currentIndexChanged.connect(self._on_preset_changed)
        form.addRow(_row_label("服务商"), self.preset_combo)

        self.base_url_edit = QLineEdit(self.cfg.get("provider.base_url", ""))
        self.base_url_edit.setPlaceholderText("https://api.deepseek.com/v1")
        form.addRow(_row_label("接口地址"), self.base_url_edit)

        key_row = QHBoxLayout()
        self.api_key_edit = QLineEdit(self.cfg.get("provider.api_key", ""))
        self.api_key_edit.setEchoMode(QLineEdit.Password)
        self.api_key_edit.setPlaceholderText("sk-…")
        show_btn = QPushButton("显示")
        show_btn.setObjectName("Ghost")
        show_btn.setCheckable(True)
        show_btn.toggled.connect(
            lambda on: self.api_key_edit.setEchoMode(QLineEdit.Normal if on else QLineEdit.Password)
        )
        key_row.addWidget(self.api_key_edit, 1)
        key_row.addWidget(show_btn)
        form.addRow(_row_label("API Key"), key_row)

        self.model_edit = QLineEdit(self.cfg.get("provider.model", ""))
        self.model_edit.setPlaceholderText("deepseek-chat")
        form.addRow(_row_label("模型名"), self.model_edit)
        mc.addLayout(form)
        lay.addWidget(model_card)

        for field in (self.deepl_key_edit, self.model_edit, self.base_url_edit, self.api_key_edit):
            field.textChanged.connect(self._invalidate_test_result)
        self.engine_combo.currentIndexChanged.connect(self._invalidate_test_result)
        self.free_priority_combo.currentIndexChanged.connect(self._invalidate_test_result)

        lay.addWidget(self._build_local_model_card())

        # 快捷键 + 行为卡
        hk_card = _glass_card()
        hc = QVBoxLayout(hk_card)
        hc.setContentsMargins(16, 12, 16, 13)
        ht = QLabel("快捷键与行为")
        ht.setObjectName("CardTitle")
        hc.addWidget(ht)
        hk_form = QFormLayout()
        hk_form.setHorizontalSpacing(14)
        hk_form.setVerticalSpacing(8)
        hk_form.setLabelAlignment(Qt.AlignLeft | Qt.AlignTop)
        from ..platform_ui import double_copy_label

        self.dblcopy_check = QCheckBox(f"选中文字后按 {double_copy_label()} 即翻译")
        self.dblcopy_check.setChecked(bool(self.cfg.get("double_copy.enabled", True)))
        hk_form.addRow(_row_label("划词翻译", pad_top=1), self.dblcopy_check)
        self.hk_shot_edit = QLineEdit(self.cfg.get("hotkeys.screenshot_translate", ""))
        hk_form.addRow(_row_label("截图翻译快捷键"), _with_hint(
            self.hk_shot_edit, "框选后弹窗显示译文。格式如 <ctrl>+<alt>+s（尖括号包修饰键）"))
        self.hk_inplace_edit = QLineEdit(self.cfg.get("hotkeys.screenshot_inplace", ""))
        hk_form.addRow(_row_label("原位翻译快捷键"), _with_hint(
            self.hk_inplace_edit, "框选后译文直接盖在原文位置上；悬停某段可看回原文，Esc 关闭"))
        self.shot_lang_combo = QComboBox()
        self.shot_lang_combo.addItem("跟随全局目标语言", "")
        for code, label in LANGUAGES:
            self.shot_lang_combo.addItem(label, code)
        self._select_combo_data(self.shot_lang_combo, self.cfg.get("screenshot.target_language", ""))
        hk_form.addRow(_row_label("截图翻译目标语言"), self.shot_lang_combo)
        self.ocr_engine_combo = QComboBox()
        self.ocr_engine_combo.addItem("自动（系统 OCR 优先，快；不可用时用 RapidOCR）", "auto")
        self.ocr_engine_combo.addItem("Windows 系统 OCR（几百毫秒出结果）", "windows")
        self.ocr_engine_combo.addItem("RapidOCR（本地模型，小字更准，慢）", "rapid")
        self._select_combo_data(self.ocr_engine_combo, self.cfg.get("ocr.engine", "auto"))
        hk_form.addRow(_row_label("文字识别引擎"), _with_hint(
            self.ocr_engine_combo,
            "系统 OCR 是 Windows 自带的（微信截图识别同一量级的速度），零下载；"
            "识别小字或复杂排版不理想时切 RapidOCR。macOS/Linux 只有 RapidOCR。"))
        self.hotkey_status = QLabel("")
        self.hotkey_status.setObjectName("Hint")
        self.hotkey_status.setWordWrap(True)
        hk_form.addRow(_row_label("状态", pad_top=0), self.hotkey_status)
        hc.addLayout(hk_form)
        lay.addWidget(hk_card)

        # 关于与更新卡
        up_card = _glass_card()
        uc = QVBoxLayout(up_card)
        uc.setContentsMargins(16, 12, 16, 13)
        ut = QLabel("关于与更新")
        ut.setObjectName("CardTitle")
        uc.addWidget(ut)
        up_row = QHBoxLayout()
        from .. import __version__

        self.version_label = QLabel(f"Ivyea Translate v{__version__}")
        up_row.addWidget(self.version_label)
        self.update_status = QLabel("")
        self.update_status.setObjectName("Hint")
        up_row.addWidget(self.update_status, 1)
        self.update_btn = QPushButton("")
        self.update_btn.setObjectName("Primary")
        self.update_btn.setVisible(False)
        self.update_btn.clicked.connect(self._on_apply_update)
        up_row.addWidget(self.update_btn)
        self.check_update_btn = QPushButton("检查更新")
        self.check_update_btn.clicked.connect(self._on_check_update)
        up_row.addWidget(self.check_update_btn)
        uc.addLayout(up_row)
        lay.addWidget(up_card)

        save_row = QHBoxLayout()
        self.save_status = QLabel("")
        self.save_status.setObjectName("Hint")
        save_row.addWidget(self.save_status, 1)
        save_btn = QPushButton("保存设置")
        save_btn.setObjectName("Primary")
        save_btn.setMinimumWidth(140)
        save_btn.clicked.connect(self._on_save_settings)
        save_row.addWidget(save_btn)
        lay.addLayout(save_row)
        lay.addStretch(1)
        return scroll

    def _build_free_controls(self) -> QWidget:
        from ..free_engine import FREE_PROVIDERS

        field = QWidget()
        layout = QVBoxLayout(field)
        layout.setContentsMargins(0, 0, 0, 0)
        header = QHBoxLayout()
        self.free_manage_btn = QPushButton("管理免费引擎")
        self.free_manage_btn.setCheckable(True)
        self.free_summary = QLabel()
        self.free_summary.setObjectName("Hint")
        self.free_summary.setWordWrap(True)
        header.addWidget(self.free_manage_btn)
        header.addWidget(self.free_summary, 1)
        layout.addLayout(header)

        details = QWidget()
        grid = QGridLayout(details)
        grid.setContentsMargins(0, 4, 0, 4)
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(8)
        grid.setColumnStretch(1, 1)
        enabled = self.cfg.get("free_engine.enabled", list(FREE_PROVIDERS))
        self.free_checks, self.free_status = {}, {}
        for row, (name, title) in enumerate(FREE_PROVIDERS.items()):
            check = QCheckBox(title)
            check.setChecked(isinstance(enabled, list) and name in enabled)
            self.free_checks[name] = check
            status = QLabel()
            status.setObjectName("Hint")
            status.setWordWrap(True)
            status.setMinimumWidth(0)
            status.setTextFormat(Qt.PlainText)
            self.free_status[name] = status
            grid.addWidget(check, row, 0)
            grid.addWidget(status, row, 1)
            check.toggled.connect(self._sync_free_controls)

        self.free_priority_combo = QComboBox()
        self.free_priority_combo.setAccessibleName("首选免费引擎")
        self.free_priority_combo.currentIndexChanged.connect(self._update_free_summary)
        self.free_check_btn = QPushButton("检测已选")
        self.free_check_btn.clicked.connect(self._check_free_health)
        row = len(FREE_PROVIDERS)
        grid.addWidget(QLabel("首选引擎"), row, 0)
        line = QHBoxLayout()
        line.setSpacing(8)
        line.addWidget(self.free_priority_combo, 1)
        line.addWidget(self.free_check_btn)
        grid.addLayout(line, row, 1)
        hint = QLabel("响应慢时会将原文并行发给其他已勾选的引擎。检测只发送固定示例句。")
        hint.setWordWrap(True)
        hint.setObjectName("Hint")
        grid.addWidget(hint, row + 1, 0, 1, 2)
        layout.addWidget(details)
        details.hide()
        self.free_manage_btn.toggled.connect(details.setVisible)
        self.free_manage_btn.toggled.connect(
            lambda opened: self.free_manage_btn.setText("收起管理" if opened else "管理免费引擎"))
        self._sync_free_controls()
        self._select_combo_data(self.free_priority_combo, self.cfg.get("free_engine.priority", ""))
        return field

    def _enabled_free_names(self) -> list[str]:
        return [name for name, check in self.free_checks.items() if check.isChecked()]

    def _sync_free_controls(self) -> None:
        combo = self.free_priority_combo
        previous = combo.currentData()
        combo.clear()
        combo.addItem("自动择优", "")
        for name, check in self.free_checks.items():
            status = self.free_status[name]
            if check.isChecked():
                combo.addItem(check.text(), name)
                if status.text() in ("", "已关闭"):
                    status.setText("未检测")
            else:
                status.setStyleSheet("")
                status.setText("已关闭")
        self._select_combo_data(combo, previous)
        enabled = self._enabled_free_names()
        combo.setEnabled(bool(enabled))
        if not enabled:
            combo.setItemText(0, "未启用")
        self.free_check_btn.setEnabled(bool(enabled))
        self._update_free_summary()

    def _update_free_summary(self) -> None:
        enabled = self._enabled_free_names()
        if not enabled:
            text = "已全部关闭，免费翻译需要已安装的本地模型。"
        elif len(enabled) == 1:
            text = "仅 " + self.free_checks[enabled[0]].text()
        else:
            combo = self.free_priority_combo
            priority = "优先 " + combo.currentText() if combo.currentData() else "自动择优"
            text = f"启用 {len(enabled)} 项 · {priority}"
        self.free_summary.setText(text)

    def _check_free_health(self) -> None:
        from ..free_engine import free_engine

        names = self._enabled_free_names()
        if not names or not self.free_check_btn.isEnabled():
            return
        self.free_check_btn.setEnabled(False)
        self.free_check_btn.setText("检测中…")
        for name, check in self.free_checks.items():
            check.setEnabled(False)
            if name in names:
                self.free_status[name].setStyleSheet("")
                self.free_status[name].setText("检测中…")

        def run():
            try:
                results = free_engine.check_health(names)
            except Exception as exc:
                log.warning("免费引擎检测失败（%s）", type(exc).__name__)
                results = {}
            self._health_finished.emit(results)

        threading.Thread(target=run, daemon=True).start()

    def _show_free_health(self, results: dict) -> None:
        self.free_check_btn.setText("检测已选")
        self.free_check_btn.setEnabled(bool(self._enabled_free_names()))
        for name, check in self.free_checks.items():
            check.setEnabled(True)
            if check.isChecked():
                msg = results.get(name) or "检测失败，请重试"
                if msg == "检测中":
                    msg = "已有检测进行中，请稍后重试"
                label = self.free_status[name]
                label.setStyleSheet(f"color: {theme.OK if msg.startswith('正常') else theme.DANGER};")
                label.setText(msg)

    # ---------- 外观主题 ----------

    def _build_theme_card(self) -> QWidget:
        from PySide6.QtWidgets import QGridLayout

        card = _glass_card()
        v = QVBoxLayout(card)
        v.setContentsMargins(16, 12, 16, 13)
        v.setSpacing(9)
        t = QLabel("外观主题")
        t.setObjectName("CardTitle")
        v.addWidget(t)

        grid = QGridLayout()
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(8)
        self._theme_chips = {}
        active = theme.current()
        cols = 3               # 五套主题排成 3+2；排四列会剩最后一个孤零零地吊在第二行
        for i, key in enumerate(theme.theme_keys()):
            chip = _ThemeChip(key)
            chip.picked.connect(self._on_theme_picked)
            chip.set_selected(key == active)
            self._theme_chips[key] = chip
            grid.addWidget(chip, i // cols, i % cols)
        v.addLayout(grid)

        # 三个选项并排一行：两个开关 + 前景透明度
        opts = QHBoxLayout()
        opts.setSpacing(14)
        self.motion_check = QCheckBox("启用动效")
        self.motion_check.setToolTip("关掉后背景只保留静态实拍图，完全不占 CPU")
        self.motion_check.setChecked(bool(self.cfg.get("ui.theme_motion", True)))
        self.motion_check.toggled.connect(self._on_motion_toggled)
        opts.addWidget(self.motion_check)
        self.banner_check = QCheckBox("显示主题横幅")
        self.banner_check.setChecked(bool(self.cfg.get("ui.theme_banner", True)))
        self.banner_check.toggled.connect(self._on_banner_toggled)
        opts.addWidget(self.banner_check)

        opts.addSpacing(6)
        opacity_label = QLabel("前景透明度")
        opts.addWidget(opacity_label)
        from PySide6.QtWidgets import QSlider

        self.opacity_slider = QSlider(Qt.Horizontal)
        self.opacity_slider.setRange(55, 100)      # 低于 55% 卡片里的字就开始被背景干扰
        self.opacity_slider.setSingleStep(1)
        self.opacity_slider.setPageStep(5)
        self.opacity_slider.setFixedWidth(132)
        self.opacity_slider.setToolTip("卡片的不透明度：调低能看见背景照片，调高看字更省力")
        saved = self.cfg.get("ui.card_opacity", None)
        self.opacity_slider.setValue(int(round((saved if saved else theme.card_opacity()) * 100)))
        self.opacity_slider.valueChanged.connect(self._on_opacity_changed)
        opts.addWidget(self.opacity_slider)
        self.opacity_value = QLabel(f"{self.opacity_slider.value()}%")
        self.opacity_value.setObjectName("Hint")
        self.opacity_value.setFixedWidth(38)
        opts.addWidget(self.opacity_value)
        opts.addStretch(1)
        v.addLayout(opts)
        if sys.platform == "win32":
            # 单独一行：塞进上面那排会把整页最小宽度顶到视口之外（v0.35.3 的锅：
            # 设置页横向滚动已关，超宽不会出滚动条而是直接被裁掉右边）
            self.native_frame_check = QCheckBox("使用系统标题栏（重启后生效）")
            self.native_frame_check.setToolTip(
                "改用 Windows 原生标题栏和边框（少了圆角投影）。"
                "如果遇到「显示桌面后主窗自己冒出来」或「右上角按钮点不动」，勾上它可以绕开")
            self.native_frame_check.setChecked(bool(self.cfg.get("ui.native_frame", False)))
            self.native_frame_check.toggled.connect(self._on_native_frame_toggled)
            v.addWidget(self.native_frame_check)

        return card

    def _on_theme_picked(self, key: str) -> None:
        if key == theme.current():
            return
        theme.apply(key)
        self.cfg.set("ui.theme", key)
        self.cfg.save()
        from PySide6.QtWidgets import QApplication

        app = QApplication.instance()
        if app is not None:
            app.setStyleSheet(theme.app_qss())
        self.restyle()


    def _on_opacity_changed(self, value: int) -> None:
        """拖动时只重刷**当前这一页可见的几张卡片**，不碰全局 QSS。

        Qt 的样式表是"设在哪个控件上，就把那棵子树整个重新 polish 一遍"：
        往 QApplication 上设 = 全窗控件重算（实测 295ms/格），往 MainWindow 上设
        也还有 81ms/格，拖起来一顿一顿。只给可见的 GlassCard 各自设一条背景规则，
        重算范围就缩到那几张卡里，实测降到个位数毫秒；松手后再统一刷一次全局 QSS，
        把页签选中态、历史条目这些同样用卡片色的地方补齐。
        """
        self.opacity_value.setText(f"{value}%")   # 数字永远跟手，重画才限流
        now = time.monotonic()
        if now - getattr(self, "_opacity_last_paint", 0.0) < 0.06:
            # 60ms 内不重复重刷：鼠标每移动一像素就发一次 valueChanged，
            # 而重刷一次要 20ms 上下，来一次刷一次必然拖不动
            self._schedule_opacity_repaint()
            return
        self._opacity_last_paint = now
        self._paint_opacity(value)

    def _schedule_opacity_repaint(self) -> None:
        """限流期间丢掉的那次，用一个短定时器补上，保证最后停在哪就是哪。"""
        from PySide6.QtCore import QTimer

        timer = getattr(self, "_opacity_paint_timer", None)
        if timer is None:
            timer = self._opacity_paint_timer = QTimer(self)
            timer.setSingleShot(True)
            timer.timeout.connect(
                lambda: self._paint_opacity(self.opacity_slider.value()))
        if not timer.isActive():
            timer.start(60)

    def _paint_opacity(self, value: int) -> None:
        from PySide6.QtCore import QTimer

        self._opacity_last_paint = time.monotonic()
        theme.set_card_opacity(value / 100.0)
        rule = (f"QWidget#GlassCard {{ background: {theme.CARD_BG};"
                f" border: 1px solid {theme.CARD_BORDER};"
                f" border-radius: {theme.RADIUS}px; }}")
        for card in self.findChildren(QWidget, "GlassCard"):
            if card.isVisible():
                card.setStyleSheet(rule)
        timer = getattr(self, "_opacity_save_timer", None)
        if timer is None:
            timer = self._opacity_save_timer = QTimer(self)
            timer.setSingleShot(True)
            timer.timeout.connect(self._commit_opacity)
        timer.start(260)      # 停手 260ms：落盘 + 全局样式补齐

    def _commit_opacity(self) -> None:
        from PySide6.QtWidgets import QApplication

        for card in self.findChildren(QWidget, "GlassCard"):
            card.setStyleSheet("")        # 撤掉拖动期间的局部覆盖
        app = QApplication.instance()
        if app is not None:
            app.setStyleSheet(theme.app_qss())
        self.cfg.set("ui.card_opacity", self.opacity_slider.value() / 100.0)
        self.cfg.save()

    def _on_motion_toggled(self, on: bool) -> None:
        self.cfg.set("ui.theme_motion", bool(on))
        self.cfg.save()
        self.backdrop.set_motion(on)
        self.hero.set_motion(on)

    def _on_banner_toggled(self, on: bool) -> None:
        self.cfg.set("ui.theme_banner", bool(on))
        self.cfg.save()
        self.hero.setVisible(bool(on))
        self._sync_backdrop_band()

    def _sync_titlebar_ink(self) -> None:
        """标题栏压在背景照片上，字的深浅按实测明暗定（纯色主题跟随主题本身）。"""
        if not getattr(theme, "HAS_PHOTO", True):
            self.titlebar.set_ink(bool(theme.IS_DARK))
            return
        self.titlebar.set_ink(self.backdrop.top_luma() < 0.62)
        self.hero.set_ink(self.backdrop.band_luma() < 0.60)
        self._sync_tab_ink(self.backdrop.tabs_luma() < 0.58)

    def _sync_tab_ink(self, light: bool) -> None:
        """页签也压在照片上（它紧贴横幅下沿，那儿的纱才刚加厚到一半）。

        未选中的页签用的是弱色，压在叶丛、霓虹这种照片上基本看不见；
        和标题栏、横幅用同一套判定：底下暗就换浅色字，并给一点点投影。
        """
        if not getattr(theme, "HAS_PHOTO", True):
            self.tabs.setStyleSheet("")
            return
        if light:
            self.tabs.setStyleSheet(
                "QTabBar::tab { color: rgba(246, 249, 253, 0.86); }"
                "QTabBar::tab:hover { background: rgba(255,255,255,0.14);"
                " color: #FFFFFF; }"
                f"QTabBar::tab:selected {{ color: {theme.ACCENT}; }}")
        else:
            self.tabs.setStyleSheet(
                f"QTabBar::tab {{ color: {theme.TEXT_PRIMARY}; }}"
                f"QTabBar::tab:selected {{ color: {theme.ACCENT}; }}")

    def _sync_backdrop_band(self) -> None:
        """背景照片"留清晰"的那一段 = 标题栏 + 横幅（横幅收起时只剩标题栏）。"""
        from .hero import HERO_HEIGHT
        from .titlebar import TITLEBAR_HEIGHT

        band = TITLEBAR_HEIGHT + 6            # outer 布局给 Shell 顶部留的 6px
        # 用 isHidden() 而不是 isVisible()：窗口还没 show 出来时 isVisible() 恒为 False，
        # 构造阶段算出来的清晰段会少掉整条横幅（横幅于是被虚化，白写了）
        if not self.hero.isHidden():
            band += HERO_HEIGHT
        self.backdrop.set_band(band)

    def _collapse_hero(self) -> None:
        if hasattr(self, "banner_check"):
            self.banner_check.setChecked(False)   # 走同一条落盘路径
        else:
            self._on_banner_toggled(False)

    def restyle(self) -> None:
        """换肤后刷新那些不走全局 QSS 的地方（内联样式 + 自绘层）。"""
        self.backdrop.reload()
        self._sync_backdrop_band()
        self.hero.reload()
        self._sync_titlebar_ink()
        for key, chip in getattr(self, "_theme_chips", {}).items():
            chip.set_selected(key == theme.current())
        if hasattr(self, "email_backtrans"):
            self.email_backtrans.setStyleSheet(
                f"color: {theme.TEXT_SECONDARY}; font-size: 13px;")
        self._refresh_counters()  # 预警色是内联样式，换肤不会自己跟上
        self._sync_shell_state()
        self.update()

    # ---------- 更新 ----------

    def _on_check_update(self) -> None:
        from ..updater import UpdateChecker

        self.check_update_btn.setEnabled(False)
        self.update_status.setStyleSheet("")
        self.update_status.setText("检查中…")
        self._update_checker = UpdateChecker(
            self.cfg.get("update.feed_url") or "https://translate.ivyea.com/download/version.json",
            parent=self,
        )
        self._update_checker.update_available.connect(self.show_update_available)
        self._update_checker.no_update.connect(
            lambda: (self.check_update_btn.setEnabled(True), self.update_status.setText("已是最新版本"))
        )
        self._update_checker.failed.connect(
            lambda msg: (self.check_update_btn.setEnabled(True), self.update_status.setText(msg))
        )
        self._update_checker.start()

    def show_update_available(self, feed: dict) -> None:
        """手动检查或启动时静默检查发现新版后调用。"""
        self._update_feed = feed
        self.check_update_btn.setEnabled(True)
        self.update_status.setStyleSheet(f"color: {theme.ACCENT};")
        self.update_status.setText(f"发现新版本 v{feed['version']}")
        self.update_btn.setText(f"更新到 v{feed['version']}")
        self.update_btn.setVisible(True)

    def _on_apply_update(self) -> None:
        feed = getattr(self, "_update_feed", None)
        if not feed:
            return
        from PySide6.QtWidgets import QApplication

        app = QApplication.instance()
        if app is not None and hasattr(app, "_start_update"):
            app._start_update(feed)  # 统一走 app 的一键更新（进度条→静默安装→重启）

    # ================= 本地模型卡 =================

    def _build_local_model_card(self) -> QWidget:
        from PySide6.QtWidgets import QProgressBar

        from .. import local_model as lm

        card = _glass_card()
        lc = QVBoxLayout(card)
        lc.setContentsMargins(16, 12, 16, 13)
        title = QLabel("本地模型（离线翻译）")
        title.setObjectName("CardTitle")
        lc.addWidget(title)
        form = QFormLayout()
        form.setHorizontalSpacing(14)
        form.setVerticalSpacing(8)
        form.setLabelAlignment(Qt.AlignLeft | Qt.AlignTop)

        self.local_model_combo = QComboBox()
        for mid, meta in lm.MODELS.items():
            self.local_model_combo.addItem(meta["label"], mid)
        self._select_combo_data(self.local_model_combo, self.cfg.get("local_model.model", lm.DEFAULT_MODEL))
        form.addRow(_row_label("模型"), _with_hint(
            self.local_model_combo,
            "腾讯混元 Hy-MT2 翻译模型 + llama.cpp，33 种语言，全部在本机运行、不出网。"
            "有核显/独显自动用 GPU，没有就用 CPU。速度：短句接近秒出，长段落流式逐字出，"
            "不会比在线引擎更快——它的价值是断网可用、内容不出本机、不限流。",
        ))
        self.local_status = QLabel(lm.installed_summary())
        self.local_status.setObjectName("Hint")
        self.local_status.setWordWrap(True)
        form.addRow(_row_label("状态", pad_top=0), self.local_status)
        lc.addLayout(form)

        self.local_progress = QProgressBar()
        self.local_progress.setRange(0, 100)
        self.local_progress.setTextVisible(False)
        self.local_progress.setFixedHeight(6)
        self.local_progress.setVisible(False)
        lc.addWidget(self.local_progress)

        row = QHBoxLayout()
        self.local_progress_label = QLabel("")
        self.local_progress_label.setObjectName("Hint")
        self.local_progress_label.setWordWrap(True)        # 报错串很长：不换行会把整页撑宽
        self.local_progress_label.setTextFormat(Qt.PlainText)
        self.local_progress_label.setMinimumWidth(0)
        row.addWidget(self.local_progress_label, 1)
        self.local_remove_btn = QPushButton("删除")
        self.local_remove_btn.setObjectName("Ghost")
        self.local_remove_btn.clicked.connect(self._on_local_remove)
        row.addWidget(self.local_remove_btn)
        self.local_install_btn = QPushButton("下载并启用")
        self.local_install_btn.clicked.connect(self._on_local_install)
        row.addWidget(self.local_install_btn)
        lc.addLayout(row)
        self._local_installer = None
        self._sync_local_buttons()
        return card

    def _sync_local_buttons(self) -> None:
        from .. import local_model as lm

        installing = self._local_installer is not None and self._local_installer.isRunning()
        installed = lm.installed_model() is not None
        self.local_install_btn.setText("取消下载" if installing else ("重新下载" if installed else "下载并启用"))
        # 下载失败/中断也会留下运行时和半截模型，"删除"得能清掉它们，不只装好了才能删
        self.local_remove_btn.setEnabled(lm.has_local_files() and not installing)
        self.local_model_combo.setEnabled(not installing)
        self.local_status.setText(lm.installed_summary())

    def _on_local_install(self) -> None:
        from .. import local_model as lm

        if self._local_installer is not None and self._local_installer.isRunning():
            self._local_installer.cancel()
            self.local_install_btn.setEnabled(False)
            return
        mid = self.local_model_combo.currentData()
        self.cfg.set("local_model.model", mid)
        self.cfg.save()
        installer = lm._qt_installer_class()(mid, parent=self)
        installer.progress.connect(self._on_local_progress)
        installer.finished_ok.connect(self._on_local_installed)
        installer.failed.connect(self._on_local_failed)
        self._local_installer = installer
        self.local_progress.setVisible(True)
        self.local_progress.setRange(0, 0)
        self.local_progress_label.setText("准备下载…")
        installer.start()
        self._sync_local_buttons()

    def _on_local_progress(self, stage: str, pct: int) -> None:
        if pct < 0:
            self.local_progress.setRange(0, 0)
        else:
            self.local_progress.setRange(0, 100)
            self.local_progress.setValue(pct)
        self.local_progress_label.setText(stage)

    def _on_local_installed(self, model_id: str, backend: str) -> None:
        self.local_progress.setVisible(False)
        self.local_progress_label.setStyleSheet(f"color: {theme.OK};")
        # 不再自动把引擎切成"本地模型"：CPU 上它比在线引擎慢，v0.35.0 装完就切导致
        # 用户体感"变慢了"。默认留在原引擎——「自动」档断网时它自然兜底；要始终用它
        # 的人自己在引擎里选
        self.local_progress_label.setText(
            f"已安装（{backend or '运行中'}）。当前引擎不变：「自动」档断网时自动用它；"
            "要始终使用请把上方引擎改为「本地模型」并保存")
        self.local_install_btn.setEnabled(True)
        self._sync_local_buttons()

    def _on_local_failed(self, message: str) -> None:
        self.local_progress.setVisible(False)
        self.local_progress_label.setStyleSheet(f"color: {theme.ACCENT};")
        self.local_progress_label.setText(message)
        self.local_install_btn.setEnabled(True)
        self._sync_local_buttons()

    def _on_local_remove(self) -> None:
        from .. import local_model as lm

        lm.remove_all()
        if self.engine_combo.currentData() == "local":
            self._select_combo_data(self.engine_combo, "auto")
            self._on_save_settings()
        self.local_progress_label.setStyleSheet("")
        self.local_progress_label.setText("已删除本地模型与运行时")
        self._sync_local_buttons()

    def _on_native_frame_toggled(self, on: bool) -> None:
        self.cfg.set("ui.native_frame", bool(on))
        self.cfg.save()
        self.save_status.setText("重启 Ivyea Translate 后生效")

    def _on_preset_changed(self) -> None:
        key = self.preset_combo.currentData()
        preset = PROVIDER_PRESETS.get(key, {})
        if preset.get("base_url"):
            self.base_url_edit.setText(preset["base_url"])
        if preset.get("model"):
            self.model_edit.setText(preset["model"])

    def _on_test_connection(self) -> None:
        # 只测试面板上的草稿。尤其不能让一次 DeepL 测试将日常翻译切到计费接口。
        preview = self.cfg.snapshot()
        self._flush_provider_fields(preview)
        self._test_obsolete = False
        self.test_btn.setEnabled(False)
        self.test_result.setStyleSheet("")
        self.test_result.setText("测试中…")

        from ..free_engine import resolve_engine

        def run():
            try:
                engine = resolve_engine(preview, for_test=True)
                reply = engine.test_connection()
                if is_direct_engine(engine) or getattr(engine, "is_local", False):
                    msg, ok = reply, True
                else:
                    msg, ok = f"连通正常（模型回复：{reply[:30]}）", True
            except LLMError as e:
                msg, ok = str(e), False
            except Exception as exc:
                log.warning("连接测试失败（%s）", type(exc).__name__)
                msg, ok = "测试失败，请检查设置和网络后重试。", False
            self._test_finished.emit(msg, ok)

        threading.Thread(target=run, daemon=True).start()

    def _invalidate_test_result(self) -> None:
        self._test_obsolete = True
        self.test_result.clear()

    def _show_test_result(self, msg: str, ok: bool) -> None:
        self.test_btn.setEnabled(True)
        if self._test_obsolete:
            return
        color = theme.OK if ok else theme.DANGER
        self.test_result.setStyleSheet(f"color: {color};")
        self.test_result.setText(msg)

    def _flush_provider_fields(self, config: Config) -> None:
        config.set("translate.engine", self.engine_combo.currentData())
        config.set("free_engine.enabled", self._enabled_free_names())
        config.set("free_engine.priority", self.free_priority_combo.currentData())
        config.set("deepl.api_key", self.deepl_key_edit.text().strip())
        config.set("provider.preset", self.preset_combo.currentData())
        config.set("provider.base_url", self.base_url_edit.text().strip())
        config.set("provider.api_key", self.api_key_edit.text().strip())
        config.set("provider.model", self.model_edit.text().strip())

    def _on_save_settings(self) -> None:
        self._flush_provider_fields(self.cfg)
        self.cfg.set("hotkeys.screenshot_translate", self.hk_shot_edit.text().strip())
        self.cfg.set("hotkeys.screenshot_inplace", self.hk_inplace_edit.text().strip())
        self.cfg.set("double_copy.enabled", self.dblcopy_check.isChecked())
        self.cfg.set("screenshot.target_language", self.shot_lang_combo.currentData())
        self.cfg.set("ocr.engine", self.ocr_engine_combo.currentData())
        self.cfg.set("translate.primary_language", self.primary_lang_combo.currentData())
        self.cfg.set("translate.secondary_language", self.secondary_lang_combo.currentData())
        self.cfg.save()
        # 主/次语言改动后刷新翻译页"自动"项的显示文案
        if hasattr(self, "lang_combo"):
            idx = self.lang_combo.findData("auto")
            if idx >= 0:
                self.lang_combo.setItemText(idx, self._auto_label())
        # 引擎/Key/划词上限都可能刚被改过，长文本提示要按新配置重算
        self._refresh_counters()
        self.save_status.setText("已保存 ✓")
        from PySide6.QtCore import QTimer

        QTimer.singleShot(2000, lambda: self.save_status.setText(""))
        self.settings_saved.emit()

    def set_hotkey_status(self, error: Optional[str]) -> None:
        """app 注册热键后回填状态；error=None 表示全部生效。"""
        if not hasattr(self, "hotkey_status"):
            return
        if error:
            self.hotkey_status.setStyleSheet(f"color: {theme.ACCENT};")
            self.hotkey_status.setText(f"⚠ {error}")
        else:
            self.hotkey_status.setStyleSheet(f"color: {theme.OK};")
            self.hotkey_status.setText("全局快捷键已生效")

    def showEvent(self, event):
        super().showEvent(event)
        self._sync_shell_state()  # 最大化状态下显示时收掉投影留白与圆角
        self._sync_titlebar_ink()  # 底图这时才按真实尺寸烘焙出来，明暗要重新量
        if not getattr(self, "_style_logged", False):
            self._style_logged = True
            from . import winshell

            winshell.log_style(int(self.winId()), "首次显示")

    def nativeEvent(self, event_type, message):
        """Windows：记录显示/尺寸/系统命令消息，并修"系统显示了、Qt 还当最小化"的错位
        （症状=显示桌面后主窗自己冒出来且点不动）。详见 ui/winshell.py。"""
        if self._frameless and sys.platform == "win32":
            try:
                from . import winshell

                # hwnd 取自消息本身，别调 winId()（建窗期间会无限递归，见 read_msg）
                hwnd, msg, wparam, lparam = winshell.read_msg(message)
                if self._native_chrome and hwnd:
                    # Qt 会在改透明度/flags 时把 WS_EX_LAYERED 加回来，生效前摘掉
                    if winshell.strip_layered_on_stylechanging(msg, wparam, lparam):
                        return False, 0
                    if msg == winshell.WM_NCCALCSIZE:
                        return True, winshell.handle_nccalcsize(hwnd, wparam, lparam)
                    if msg in winshell.SUPPRESSED_NC_PAINT:
                        return True, 0   # 别让系统往窗口上画老式标题栏/边框（见 winshell）
                    if msg in winshell.REDRAW_LOCKED:
                        return True, winshell.def_window_proc_without_redraw(hwnd, msg, wparam, lparam)
                    if msg == winshell.WM_NCHITTEST:
                        # 边缘抓边带报边框命中码，缩放整个交给系统（见 winshell.hit_test_edges）
                        return True, winshell.nc_hit_test(hwnd, lparam, RESIZE_BAND)
                    if msg == winshell.WM_NCACTIVATE:
                        # lParam=-1：激活切换时别让系统重画（不存在的）非客户区，避免闪一下边框
                        return True, winshell.def_window_proc(hwnd, msg, wparam, -1)
                text = winshell.describe_event(msg, wparam, lparam)
                if msg == winshell.WM_SIZE:
                    # 拖拽缩放时 RESTORED 每十几毫秒来一次，只记状态变化
                    if wparam == getattr(self, "_last_size_kind", None):
                        text = ""
                    self._last_size_kind = wparam
                if text:
                    qt_min = bool(self.windowState() & Qt.WindowMinimized)
                    iconic = winshell.is_iconic(hwnd)
                    log.info("窗口事件：%s | Qt最小化=%s 原生图标态=%s 可见=%s 激活=%s",
                             text, qt_min, iconic, self.isVisible(), self.isActiveWindow())
                    if winshell.should_resync(msg, wparam, qt_min, iconic):
                        log.warning("窗口状态错位：系统已显示但 Qt 仍认为最小化，掰回正常态")
                        from PySide6.QtCore import QTimer

                        QTimer.singleShot(0, self._resync_from_shell_show)
            except Exception as e:  # 诊断不能把窗口搞崩
                log.debug("nativeEvent 诊断失败：%s", e)
        return super().nativeEvent(event_type, message)

    def _resync_from_shell_show(self) -> None:
        self.setWindowState(self.windowState() & ~Qt.WindowMinimized)
        self.update()
        self.repaint()

    # 关窗只是隐藏（常驻托盘）；退出流程中必须放行
    def closeEvent(self, event):
        if self.really_quit:
            super().closeEvent(event)
            return
        event.ignore()
        self.hide()
