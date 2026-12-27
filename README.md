[![Ivyea Translate · 桌面翻译与外语写作](docs/brand/cover.png)](https://translate.ivyea.com/)

# Ivyea Translate

**选中原文，连按两次复制。看完译文，留在刚才的窗口继续读。**

网页里的短语、截图里的菜单、准备发出的外语邮件，都可以在桌面上处理。文字能选就复制，选不了就框选。要回复时，把要点写成母语草稿，生成外语版本，再用回译核对意思。

[官网](https://translate.ivyea.com/) · [下载安装](#下载安装) · [选择翻译引擎](#选择翻译引擎) · [源码运行](#源码运行) · [更新记录](https://github.com/Hector-xue/ivyea-translate/releases) · [MIT](LICENSE)

<img src="site/assets/app-popup.png" alt="划词弹窗示例，将 piece of cake 译为小菜一碟并展开讲解" width="530" />

<sub>产品界面示例。「详解」需要单独配置大模型。</sub>

## 下载安装

| 平台 | 安装方式 |
| --- | --- |
| Windows x64 | [下载 EXE](https://translate.ivyea.com/download/IvyeaTranslate-Setup.exe)，按向导安装到当前用户目录。 |
| macOS Apple Silicon | [下载 DMG](https://translate.ivyea.com/download/IvyeaTranslate-mac-arm64.dmg)，拖入「应用程序」。未签名 Beta，见下方说明。 |

本文对应 [v0.37.3](https://github.com/Hector-xue/ivyea-translate/releases/tag/v0.37.3)。也可以从 [GitHub Releases](https://github.com/Hector-xue/ivyea-translate/releases/latest) 获取安装包。目前没有 Intel Mac、Linux 或移动端安装包。

### 试译第一句话

安装后先使用一段公开文本，例如选中 `It's a piece of cake.`。Windows 按住 <kbd>Ctrl</kbd> 连按两下 <kbd>C</kbd>。不填 API Key 时，默认通过在线翻译服务获取译文。若要处理不便外发的文本，请先[切到本地模型](#选择翻译引擎)。

| 场景 | Windows 默认操作 | 结果 |
| --- | --- | --- |
| 读网页、文档 | `Ctrl+C+C` | 光标附近弹出译文。可拖动、缩放或钉住，按 `Esc` 关闭。 |
| 读图片、扫描件 | `Ctrl+Alt+S` | 框选后在本机识别文字，分段翻译，可对照识别原文。 |
| 读界面上的控件 | `Ctrl+Alt+D` | 译文临时覆盖在原文位置，可切换为对照弹窗。 |
| 翻长段、写回复 | 打开主窗口 | 使用「翻译」「写作」页，双击历史记录可回填。 |

Mac 的复制键换成 <kbd>⌘</kbd>，两种截图快捷键默认为 `⌃⌥S` 和 `⌃⌥D`。系统权限和全局热键的真机表现仍待逐项确认。

## 写一封可以自己核对的邮件

收到一封询问发货时间的邮件，在主窗口确认对方要的是新日期还是追踪链接。切到「写作」，选邮件场景，写下已确认的要点。接入兼容大模型后，可以按语气生成主题和正文。检查回译里的日期、数字和承诺，再把定稿复制回邮件客户端。

![主窗口演示如何对照一段虚构的发货询问和译文](site/assets/app-main.png)

- **写作场景**涵盖邮件、聊天消息、评论、社交平台和通用文本。免费引擎只做直译，无法生成邮件主题或调整语气。
- **翻译方向**默认在简体中文与英语之间自动切换，也可以固定目标语言、调整互译语言对，或单独设置截图目标语言。
- **模型辅助**可选正式、口语、学术、简洁等风格，英语还可选美式或英式。弹窗的「详解」可请求词义、语法和表达建议。

## 选择翻译引擎

在「设置」里选择引擎并保存。**下载安装本地模型后，原来的引擎选择仍会保留。**

| 选项 | 实际路径 |
| --- | --- |
| 自动 `auto` | 有 API Key 时使用已配置的大模型。无 Key 时先走免费在线引擎，若在线请求失败且已装本地模型，再尝试本地翻译。 |
| 免费 `free` | 使用内置在线服务。可能向 DeepL、Google、腾讯 TranSmart、必应中的多个服务发送同一段原文，受网络和服务限制。 |
| 我的大模型 `llm` | 调用自己配置的 OpenAI 兼容接口。模型可用性和费用由所选服务决定。 |
| 本地模型 `local` | 用已下载的 Hy-MT2 和 llama.cpp 在本机翻译。首次下载需要联网，速度取决于设备。 |

**配置自己的接口。** 打开「设置 → 翻译模型」，选择 DeepSeek、OpenAI、OpenRouter、硅基流动或自定义，核对接口地址、模型名和 API Key。选择相应引擎，测试连接并保存。

**配置离线翻译。** 在「本地模型」卡片点「下载并启用」，按需下载 [Hy-MT2 1.8B](https://huggingface.co/tencent/Hy-MT2-1.8B-GGUF) Q4 模型文件（约 1.1 GB）和独立运行时。完成后**切换翻译引擎为「本地模型」并保存**。文件位于 `~/.ivyea-translate/local/`。

> **注意发送范围。** 截图 OCR 在本机运行，识别出的文字交给所选引擎。「详解」单独调用配置的大模型，即使当前翻译走本地也是如此。应用还会检查版本更新。如不希望双击复制触发翻译，可从托盘临时暂停监听，或在设置里关闭。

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
- **Windows 手测**。检查托盘与单实例、无 Key 首译、截图弹窗定位、原位翻译、弹窗钉住与缩放、150% 显示缩放，另测自配模型下的流式译文、风格和邮件主题。
- **macOS 手测**。检查 DMG 挂载、启动、菜单栏和权限提示，再核对双击复制、框选 OCR、Retina 坐标、四个页签、清空操作与回译布局。CI 的离屏启动检查无法覆盖这些交互。

[发布同步脚本](deploy/sync-release.sh)负责把正式安装包与版本信息同步到门户下载目录。日常测试只需本地构建或查看工作流产物。

</details>

## 参与改进

请在 [Issues](https://github.com/Hector-xue/ivyea-translate/issues) 说明系统版本、软件版本、所选引擎与复现步骤。遇到 OCR 或语种识别问题时，优先附上能复现问题的虚构样例。欢迎提交带测试的修复。

[Ivyea 产品目录](https://ivyea.com/) · [Ivyea Note](https://note.ivyea.com/) · [许可协议](LICENSE)

<details>
<summary>微信交流与支持作者</summary>

群二维码过期时，可通过公众号获取新的入群方式。也可以通过 GitHub 提交问题、改进建议和补丁。

<img src="docs/assets/wechat-group-qr.png" alt="Ivyea 的精神股东们微信群二维码" width="194" />
<img src="docs/assets/wechat-official-account-qr.jpg" alt="Ivyea 微信公众号二维码" width="165" />

愿意请作者喝杯咖啡，也可使用以下收款码。

<img src="docs/assets/wechat-pay-qr.png" alt="微信收款码，支持作者" width="175" />

</details>
