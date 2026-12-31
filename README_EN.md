[![Ivyea Translate](docs/brand/cover.webp)](https://translate.ivyea.com/?lang=en)

[中文](README.md) · **English**　 [Windows](https://translate.ivyea.com/download/IvyeaTranslate-Setup.exe) · [Mac beta](https://translate.ivyea.com/download/IvyeaTranslate-mac-arm64.dmg) · [Tour](https://translate.ivyea.com/?lang=en#preview) · [v0.37.4](https://github.com/Hector-xue/ivyea-translate/releases/tag/v0.37.4)

# Ivyea Translate

**Select text and copy twice to see a translation by your cursor.** Capture text from images as you read. When it’s time to reply, draft in your own language and check dates, numbers and tone with a back-translation.

[MIT](LICENSE) · Windows x64 · Unsigned macOS beta for Apple Silicon · [Online and local engines](#choose-an-engine)

<img src="docs/demo/translate-popup.webp" width="520" alt="The popup translates piece of cake into Chinese and explains the idiom" />

<sub>Official popup example. Detailed explanations require a separately configured language model.</sub>

## Install

- **Windows x64**　[Run the installer](https://translate.ivyea.com/download/IvyeaTranslate-Setup.exe) and follow the prompts to install for your user account.
- **Mac with Apple Silicon**　[Open the disk image](https://translate.ivyea.com/download/IvyeaTranslate-mac-arm64.dmg) and drag the app to Applications. This beta is unsigned and has not been notarized. macOS may block it. Verify the source and follow the operating system’s security prompts.

Both packages are also available on [GitHub Releases](https://github.com/Hector-xue/ivyea-translate/releases/latest). There are no builds for Intel Macs, Linux or mobile devices.

## From reading to writing

**Selectable text.** Start with a public phrase such as `It's a piece of cake.` Hold <kbd>Ctrl</kbd> and press <kbd>C</kbd> twice on Windows. Use <kbd>⌘</kbd> on Mac. Move, resize or pin the popup, or press `Esc` to dismiss it. With default settings and no API key, text goes to an online service. [Check your engine](#choose-an-engine) before translating sensitive text.

**Images and scanned pages.** Press `Ctrl+Alt+S` on Windows to select an area. OCR runs locally, then the app translates each paragraph. Check recognized model numbers and quantities. Use `Ctrl+Alt+D` for a temporary overlay, or switch back to the popup. Mac defaults are `⌃⌥S` and `⌃⌥D`. Permissions and shortcut behavior still need device testing.

**Long messages.** Use the main window to compare the source and translation. Is the customer asking for a revised shipping date, a tracking link or both? Double-click a history entry to load it again.

<details>
<summary>See a side-by-side example</summary>

![Official example showing a question about a shipping date and tracking link](docs/demo/translate-main.webp)

</details>

### Check what you're asking a supplier to do

A photograph of a sample doesn’t show the inside of the lid. Open Writing (写作), select email, choose a language and tone, then enter your request. “Could you send a close-up of the inside of the lid? If next Tuesday is too soon, please let me know when you can send it.”

![The writing tab with a sample Chinese draft ready to generate](docs/demo/translate-write.webp)

<sub>Actual v0.37.3 Qt window with a fictional draft, captured before generation. No model was called.</sub>

With a compatible language model, generate a subject line and body. The app translates the result back by default. Check that next Tuesday is still a preference, not a deadline, then copy the message into your email client. The free engine translates directly and supports back-translation without rewriting or tone control.

Writing also supports messages, comments, social posts and general text. Translation defaults to automatic switching between Simplified Chinese and English. Change the language pair, set a fixed target or select a separate target for screenshots. Model-assisted translation offers styles including formal, conversational and academic, plus US and UK English.

## Choose an engine

- **Automatic `auto`** uses the configured language model when its API key is present. Otherwise it tries free online providers first. If those fail, it can fall back to an installed local model.
- **Free `free`** switches between Google, Tencent TranSmart and Bing. Availability varies by network and service. If all enabled providers fail, it tries an installed local model.
- **DeepL API `deepl`** requires explicit selection and your own [DeepL API key](https://developers.deepl.com/docs/getting-started/auth). The key determines the Free or Pro endpoint. Translation, back-translation and connection tests may count toward usage. Requests that fail stay with DeepL. The old anonymous provider has been removed. Neither automatic mode nor a saved preference for that provider enables the official API.
- **Your model `llm`** uses the OpenAI-compatible endpoint you configure. Pricing and access depend on the provider.
- **Local `local`** translates on your machine using Hy-MT2 and llama.cpp. The initial download needs internet access. Speed depends on your hardware.

**Manage free providers.** In Settings → Translation engine → Manage free engines, enable the services you want, choose a preferred provider and save. The default favors the last successful service. Slow responses can trigger parallel requests with the same text. Enable just one provider to restrict sharing. Check selected uses a fixed English sentence and tests translation to Simplified Chinese. Test connection uses the current form without saving it.

**If you see an upgrade notice or a verification page.** When a response is flagged, the app retries that segment with another provider and pauses the affected service for 20 seconds to 10 minutes. It checks the service with a sample before using it again. You can also retest it manually. History is preserved, so translate affected entries again. These checks cannot guarantee translation quality.

<details>
<summary>Engine settings and model installation</summary>

![v0.37.3 settings window showing themes and engine selection](docs/demo/translate-settings.webp)

In Settings → Translation model, choose DeepSeek, OpenAI, OpenRouter, SiliconFlow or a custom endpoint. Check the URL, model and API key. Select the engine, test the connection and save.

In the Local model card, download the [Hy-MT2 1.8B](https://huggingface.co/tencent/Hy-MT2-1.8B-GGUF) Q4 file (about 1.1 GB) and its runtime as needed. Files are stored under `~/.ivyea-translate/local/`. Explicitly choose the Local engine and save.

</details>

> **Local translation and network access.** Downloading a model leaves your existing engine selected. OCR text and back-translation requests go to the selected engine. Detailed explanations use the configured language model separately. The app can also open connections to online providers and check for updates. Pause clipboard monitoring from the tray or disable it in Settings.

## Troubleshooting

<details>
<summary>Shortcuts and OCR</summary>

- Copy identical nonempty text twice within 700 ms by default. Use the main window for text longer than 3,000 characters. Check whether tray monitoring is paused.
- Check shortcut registration in Settings and remap conflicts. Windows uses system hotkeys and elevated applications can limit interaction.
- On Windows, automatic OCR tries the system recognizer before RapidOCR. Try RapidOCR manually for small type or complex layouts and check the recognized text.
- On macOS, check Accessibility and Screen Recording permissions under Privacy & Security.

</details>

<details>
<summary>Themes, data and updates</summary>

Choose from three animated and two solid themes. You can turn off animations and banners or adjust card opacity. [Photo credits](assets/themes/CREDITS.md)

The default profile is `~/.ivyea-translate/`. Override it with `IVYEA_TRANSLATE_HOME`. The `config.json` file can contain credentials, `history.json` holds prior translations and packaged builds write `app.log`. Never attach raw profiles, history or unredacted logs to bug reports.

See [config.py](ivyea_translate/config.py) for `translate.engine`, `ocr.engine` (`auto`, `windows` or `rapid`), `double_copy.enabled` and `update.auto_check`. Installed Windows builds can check, download and restart with your confirmation. On macOS and source builds, follow the download instructions. [Update feed](https://translate.ivyea.com/download/version.json)

</details>

## Run from source

Use Python 3.12 as in [CI](.github/workflows/build.yml). In Windows Command Prompt with Git and the Python launcher installed, run the following.

```bat
git clone https://github.com/Hector-xue/ivyea-translate.git
cd ivyea-translate
py -3.12 -m venv .venv
call .venv\Scripts\activate.bat
python -m pip install -r requirements.txt
python -m ivyea_translate
```

[app.py](ivyea_translate/app.py) connects the PySide6 window, tray and hotkeys. [Clipboard monitoring](ivyea_translate/clipboard_watch.py) and the [screenshot workflow](ivyea_translate/screenshot_flow.py) share [engine selection](ivyea_translate/free_engine.py) and [translation workers](ivyea_translate/translator.py). See [model calls](ivyea_translate/llm.py) and the [local runtime](ivyea_translate/local_model.py).

<details>
<summary>Tests, packaging and manual checks</summary>

In your virtual environment, run `python -m pip install pytest` and `python -m pytest tests -q`. For headless Linux, install the Qt libraries, Chinese fonts and Python dependencies listed in [CI](.github/workflows/build.yml), then run the following.

```bash
QT_QPA_PLATFORM=offscreen python -m pytest tests/ -q
```

- **Windows.** Run [build.bat](build.bat) at the repository root for `dist\IvyeaTranslate\IvyeaTranslate.exe`. Install Inno Setup 6, add its compiler to your command path and run `iscc installer.iss` for `dist\IvyeaTranslate-Setup.exe`.
- **Mac.** Install project dependencies and PyInstaller on Apple Silicon. Run `pyinstaller ivyea-translate-mac.spec` to build `dist/IvyeaTranslate.app`. See CI for the disk image.
- **Check on Windows.** Test tray behavior, single instance, keyless translation, screenshot placement, overlays, pinning, resizing and 150% scaling. Check provider tests and confirm your free provider settings survive a restart. Test streaming, tone and email subjects with a model.
- **Check on Mac.** Verify the disk image, startup, menu bar, permissions, copy detection, OCR selection, Retina coordinates, all four tabs, clearing and back-translation layout. Offscreen tests cannot verify these interactions.

The [release sync script](deploy/sync-release.sh) copies official packages and version metadata to the download directory. It is separate from development builds.

</details>

Include your OS, version, engine and reproduction steps in [issues](https://github.com/Hector-xue/ivyea-translate/issues). Use fictional text or images for OCR and language detection bugs. Contributions with tests are welcome.

[Ivyea Note](https://note.ivyea.com/?lang=en) · [Sayday English practice](https://sayday.ivyea.com/?lang=en) · [Ivyea suite](https://ivyea.com/?lang=en) · [MIT](LICENSE) © 2026 Ivyea

<details>
<summary>WeChat community and optional support</summary>

Join the Ivyea community (Ivyea 的精神股东们) on WeChat. If the invitation expires, check the official account for a new code.

<img src="docs/assets/wechat-group-qr.png" width="194" alt="WeChat group invitation" />
<img src="docs/assets/wechat-official-account-qr.jpg" width="165" alt="Official Ivyea WeChat account" />

Buy the author a coffee via WeChat Pay.

<img src="docs/assets/wechat-pay-qr.png" width="175" alt="Optional contribution via WeChat Pay" />

</details>
