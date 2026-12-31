[![Ivyea Translate](docs/brand/cover.webp)](https://translate.ivyea.com/)

**中文** · [English](README_EN.md)　 [下载 Windows](https://translate.ivyea.com/download/IvyeaTranslate-Setup.exe) · [Mac 测试版](https://translate.ivyea.com/download/IvyeaTranslate-mac-arm64.dmg) · [界面演示](https://translate.ivyea.com/#preview) · [v0.37.4](https://github.com/Hector-xue/ivyea-translate/releases/tag/v0.37.4)

# Ivyea Translate

**选中文字，连按两次复制，在光标旁看译文。** 读外文资料时，图片里的字也能框选识别。回邮件时，用母语写要点，再对照回译检查日期、数字和语气。

[MIT 开源](LICENSE) · Windows x64 · macOS Apple Silicon 未签名 Beta · [在线、模型与本地翻译](#选择翻译引擎)

<img src="docs/demo/translate-popup.webp" alt="划词弹窗将 piece of cake 译为小菜一碟，展开词义和用法" width="520" />

<sub>官网弹窗示例。「详解」需要单独配置大模型。</sub>

## 下载安装

- **Windows x64**　[运行 EXE](https://translate.ivyea.com/download/IvyeaTranslate-Setup.exe)，按向导安装到当前用户目录。
- **Mac Apple Silicon**　[打开 DMG](https://translate.ivyea.com/download/IvyeaTranslate-mac-arm64.dmg)，拖入「应用程序」。测试版未经签名和公证，系统可能阻止打开。请先核实来源，遵循系统的安全提示。

[GitHub Releases](https://github.com/Hector-xue/ivyea-translate/releases/latest) 同步提供这两种安装包。目前没有 Intel Mac、Linux 或手机安装包。

## 从读到写

**能选中文字。** 先拿公开短句 `It's a piece of cake.` 试用。Windows 按住 <kbd>Ctrl</kbd> 连按两次 <kbd>C</kbd>，Mac 用 <kbd>⌘</kbd>。在原窗口旁查看、拖动、缩放或钉住译文，按 `Esc` 关闭。默认未填 API Key 时会把文字发给在线翻译服务。处理敏感文本前，先检查[引擎选择](#选择翻译引擎)。

**只有图片或扫描件。** Windows 按 `Ctrl+Alt+S`，框选一段文字。应用在本机做 OCR，再分段翻译。先核对识别出的型号和数字。想直接在原位置看译文，可用 `Ctrl+Alt+D` 临时覆盖，也能切回对照弹窗。Mac 两个快捷键默认为 `⌃⌥S` 和 `⌃⌥D`，权限与热键表现仍待真机确认。

**遇到长邮件。** 在主窗口对照原文和译文，确认对方问的是发货日期、追踪链接，还是两者都要。双击历史记录可调回原文。

<details>
<summary>主窗口对照示例</summary>

![官网主窗口示例，发货日期与追踪链接询问](docs/demo/translate-main.webp)

</details>

### 回复供应商时，先核对承诺

样品照片中看不清杯盖内侧。打开「写作」，选邮件、目标语言和语气，写下「能否再拍一张盖子内侧的细节？如果下周二前不方便，请告诉我预计时间。」

![写作页输入关于样品照片的要点，尚未点击生成](docs/demo/translate-write.webp)

<sub>v0.37.3 实际 Qt 窗口，虚构草稿。未调用模型。</sub>

配置合适的大模型后，可生成外语主题和正文。默认会把生成结果再译回母语。对照回译，确认「希望下周二前收到照片」没有变成硬性期限，再复制到邮件客户端。免费引擎仅直译，仍可做回译校对。

写作也适用于消息、评论、社交平台和通用文本。翻译默认在简体中文与英语之间自动切换，也能固定目标语、调整语言对或另设截图目标语。大模型可按正式、口语、学术等风格翻译，英语还可选美式或英式。

## 选择翻译引擎

- **自动 `auto`**　已配置大模型密钥时调用大模型。否则优先使用免费在线服务。若这些服务失败且已安装本地模型，再尝试本地翻译。
- **免费 `free`**　在 Google、腾讯 TranSmart 和必应之间自动切换。可用性受网络和服务限制。全部不可用时会尝试已安装的本地模型。
- **DeepL 官方 API `deepl`**　需主动选择并提供自己的 [DeepL API 密钥](https://developers.deepl.com/docs/getting-started/auth)。按密钥自动选择 Free 或 Pro。翻译、回译和测试连接可能计入用量。调用失败时不会将原文转交其他服务。升级前的匿名 DeepL 已移除，旧首选和自动模式都不会启用官方 API。
- **我的大模型 `llm`**　调用配置的 OpenAI 兼容接口。可用范围及费用由服务商决定。
- **本地模型 `local`**　用已下载的 Hy-MT2 和 llama.cpp 在本机翻译。首次下载需要联网，速度取决于设备。

**管理免费来源。** 进入「设置 → 翻译引擎 → 管理免费引擎」，勾选允许使用的服务，选好首选并保存。默认优先使用上次成功的来源。响应慢时可能并行发送同一段原文，若只允许一家接收，请只勾选这一家。「检测已选」使用固定英文例句检查中译结果。「测试连接」按页面当前选项测试，不会保存设置。

**遇到升级通知或验证页。** 应用会跳过识别出的异常回复，换来源重译该段，暂停异常来源 20 秒至 10 分钟，下次使用前用例句复查。也可点击「检测已选」主动重测。历史记录保留，请重新翻译旧记录中受影响的原文。译文检查无法保证内容准确。

<details>
<summary>查看设置页与模型安装步骤</summary>

![v0.37.3 设置窗口中的主题和引擎选择](docs/demo/translate-settings.webp)

**配置自己的接口。** 打开「设置 → 翻译模型」，选择 DeepSeek、OpenAI、OpenRouter、硅基流动或自定义，核对接口地址、模型名和 API Key。选择相应引擎，测试连接并保存。

**配置离线翻译。** 在「本地模型」卡片点「下载并启用」，按需下载 [Hy-MT2 1.8B](https://huggingface.co/tencent/Hy-MT2-1.8B-GGUF) Q4 模型文件（约 1.1 GB）和独立运行时。完成后**切换翻译引擎为「本地模型」并保存**。文件位于 `~/.ivyea-translate/local/`。

</details>

> **本地翻译和网络访问。** 下载模型后仍需手动选「本地模型」并保存。OCR 识别结果和回译文本交给所选引擎。「详解」会另行请求配置的大模型。应用还可能预连接在线服务、检查更新。可从托盘暂停双击复制监听，或在设置中关闭它。

## 常见问题

<details>
<summary>双击复制、截图快捷键或识别结果不正常</summary>

- 划词默认要求在 700 毫秒内复制两次相同的非空文本，超过 3,000 个字符请直接使用主窗口。先确认托盘没有暂停监听。
- 在「设置 → 快捷键与行为」查看注册状态，有冲突时换组合键并保存。Windows 使用系统全局热键，权限更高的目标窗口可能限制操作。
- Windows 的 OCR 自动模式优先尝试系统识别，失败时回退到 RapidOCR。小字或复杂排版可手动选择 RapidOCR，先检查识别原文是否完整。
- macOS 需在「系统设置 → 隐私与安全性」中检查辅助功能、屏幕录制权限。DMG 未签名和公证，系统可能阻止首次打开。请先确认下载来源并遵循系统的安全提示。

</details>

<details>
<summary>在哪里调整主题、查看设置和更新版本</summary>

「外观主题」可选常春藤、星海、樱花三种动态主题，或清绿、墨夜两种纯色主题。可关闭动效与横幅，调整卡片透明度。[背景照片来源](assets/themes/CREDITS.md)

默认目录为 `~/.ivyea-translate/`，可用环境变量 `IVYEA_TRANSLATE_HOME` 指定独立目录。`config.json` 包含服务配置和可能保存的密钥，`history.json` 保存翻译历史，打包版用 `app.log` 记录运行日志。请勿在反馈中上传原始配置、历史或未脱敏日志。

常用配置键见 [config.py](ivyea_translate/config.py)。`translate.engine` 选择引擎，`ocr.engine` 支持 `auto`、`windows` 和 `rapid`。`double_copy.enabled` 控制双击复制，`update.auto_check` 控制启动检查。

Windows 安装版可在「关于与更新」里检查新版，确认后下载安装并重启。macOS 和源码运行时按提示到官网下载。版本信息由[官网更新源](https://translate.ivyea.com/download/version.json)提供。

</details>

## 源码运行

在 Windows 上可使用与 [CI](.github/workflows/build.yml) 一致的 Python 3.12。以下命令适用于已安装 Git 和 Python 启动器的命令提示符。

```bat
git clone https://github.com/Hector-xue/ivyea-translate.git
cd ivyea-translate
py -3.12 -m venv .venv
call .venv\Scripts\activate.bat
python -m pip install -r requirements.txt
python -m ivyea_translate
```

[app.py](ivyea_translate/app.py) 连接 PySide6 主窗口、托盘和全局快捷键。[clipboard_watch.py](ivyea_translate/clipboard_watch.py) 处理双击复制，[screenshot_flow.py](ivyea_translate/screenshot_flow.py) 协调截图检测、逐段识别和结果显示。两个入口共享[引擎选择](ivyea_translate/free_engine.py)与[翻译任务](ivyea_translate/translator.py)。在线模型和本机运行时分别由 [llm.py](ivyea_translate/llm.py) 与 [local_model.py](ivyea_translate/local_model.py) 接入。

<details>
<summary>测试、打包与人工验证清单</summary>

已安装依赖的虚拟环境中，可运行 `python -m pip install pytest` 和 `python -m pytest tests -q`。Linux 无显示环境下，先按 [CI 的 test 任务](.github/workflows/build.yml)安装 Qt 系统库、中文字体和 Python 依赖，再执行以下命令。

```bash
QT_QPA_PLATFORM=offscreen python -m pytest tests/ -q
```

- **Windows 打包**。从仓库根目录运行 [build.bat](build.bat)，程序位于 `dist\IvyeaTranslate\IvyeaTranslate.exe`。安装 [Inno Setup 6](https://jrsoftware.org/isinfo.php) 并将编译器加入命令路径后，运行 `iscc installer.iss` 生成 `dist\IvyeaTranslate-Setup.exe`。
- **macOS 打包**。在 Apple Silicon Mac 上安装项目依赖及 PyInstaller，运行 `pyinstaller ivyea-translate-mac.spec` 生成 `dist/IvyeaTranslate.app`。DMG 步骤见工作流。
- **Windows 手测**。检查托盘与单实例、无 Key 首译、截图弹窗定位、原位翻译、弹窗钉住与缩放、150% 显示缩放，另测自配模型下的流式译文、风格和邮件主题。检查免费来源检测、勾选项和首选在保存后重启是否保留。
- **macOS 手测**。检查 DMG 挂载、启动、菜单栏和权限提示，再核对双击复制、框选 OCR、Retina 坐标、四个页签、清空操作与回译布局。CI 的离屏启动检查无法覆盖这些交互。

[发布同步脚本](deploy/sync-release.sh)负责把正式安装包与版本信息同步到门户下载目录。日常测试只需本地构建或查看工作流产物。

</details>

## 参与改进

请在 [Issues](https://github.com/Hector-xue/ivyea-translate/issues) 说明系统版本、软件版本、所选引擎与复现步骤。遇到 OCR 或语种识别问题时，优先附上能复现问题的虚构样例。欢迎提交带测试的修复。

[Ivyea Note 整理资料](https://note.ivyea.com/) · [日日说 英语练习](https://sayday.ivyea.com/) · [Ivyea 全系列](https://ivyea.com/) · [MIT](LICENSE) © 2026 Ivyea

<details>
<summary>微信交流与支持作者</summary>

群二维码过期时，可通过公众号获取新的入群方式。也可以通过 GitHub 提交问题、改进建议和补丁。

<img src="docs/assets/wechat-group-qr.png" alt="Ivyea 的精神股东们微信群二维码" width="194" />
<img src="docs/assets/wechat-official-account-qr.jpg" alt="Ivyea 微信公众号二维码" width="165" />

愿意请作者喝杯咖啡，也可使用以下收款码。

<img src="docs/assets/wechat-pay-qr.png" alt="微信收款码，支持作者" width="175" />

</details>
