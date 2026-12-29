<div align="center">

# ✨ AURA Launcher — `v0.9.4 Beta`

**Next-generation frosted-glass desktop overlay for Windows 11**  
*Instant app & game launcher · Custom PC modes · 133-language OCR & live translator · AI screen assistant · Smart clipboard · Snipaste-style screenshot pinning*

![Version](https://img.shields.io/badge/Version-0.9.4_Beta-818cf8?style=for-the-badge)
![Platform](https://img.shields.io/badge/Windows_11-64--bit-38bdf8?style=for-the-badge&logo=windows11&logoColor=white)
![FPS](https://img.shields.io/badge/UI_Animations-144_FPS-a855f7?style=for-the-badge)
![Languages](https://img.shields.io/badge/Translator-133_Languages-22c55e?style=for-the-badge)
![License](https://img.shields.io/badge/License-GPL--3.0-f43f5e?style=for-the-badge)

<br/>

[![Download Latest Release](https://img.shields.io/badge/%E2%AC%87_Download_Installer_(v0.9.4)-6366f1?style=for-the-badge)](https://github.com/ihnipisi-jpg/AuraLauncher/releases/latest)

<br/>

<img width="800" alt="AURA Launcher Demo" src="https://raw.githubusercontent.com/ihnipisi-jpg/AuraLauncher/5f2b8302e876570ae48a370a82551ca2d3a99cbe/aura-trailer.gif" />

</div>

---

> [!IMPORTANT]
> **Public Beta (`v0.9.4`)** — adds a beginner-friendly **Custom PC Modes Editor** (create, edit, and delete your own modes with one-click process presets, a running-apps picker, a launcher-apps picker, custom colors/icons, and Windows power plans), **one-click copying of recognized original text & translations** in both Screen (`Alt+Shift+T`) and Live (`Alt+T`) translators, and **smart multi-language Windows OCR** (clean RU / EN / mixed text recognition). Includes the custom **AURA Glass Installer** (`AuraLauncher_Setup_0.9.4.exe`).

---

### 🚀 Key Features

- **⚡ Instant Frameless Overlay** — Native Windows 11 Acrylic Blur with silky 144 FPS animations, adaptive ambient card glow, and zero taskbar clutter.
- **🔎 Smart Live Search** — Finds games, apps, and files even with typos, wrong keyboard layout, or aliases (`Steam`, `Epic Games`, `Discord`, Desktop & Start Menu auto-discovered on first launch).
- **🌐 Screen / Photo Translator + Text Copy (133 Languages)** — Freeze the screen, drag any area, recognize text locally via **smart multi-language Windows OCR** (RU / EN / mixed), and translate into **any of the 133 Google Translate languages** with one-click **`📋 Text` (`Ctrl+Shift+C`)** to copy the recognized original text, **Copy (`Ctrl+C`)** for the translation, reply translator, and history drawer.
- **🎯 Auto Live Subtitle / Chat Translator** — Select a subtitle or chat zone once; AURA automatically detects any source language and translates it in real time into the language selected in the window (with **click-through** mode for games and one-click **`📋` / `T`** copy buttons in the hover toolbar).
- **🤖 Built-in AI Screen Assistant (Google Gemini)** — Click **✨ AI** next to any selected screen area to analyze screenshots, explain errors, or pick from 4 auto-generated quick questions *(uses your own free Gemini API key stored 100% locally)*.
- **📋 Smart Clipboard History** — Saves text & images, supports live search, pinning, one-click pin-to-screen for images, and instant paste via click, <kbd>Enter</kbd>, or <kbd>1</kbd>–<kbd>9</kbd>.
- **📌 Auto Screenshot Pinning (Snipaste-style)** — After taking a screenshot (`Print Screen` / `Win+Shift+S`), AURA shows a non-activating top-right toast to pin it always-on-top with drag, mouse-wheel zoom (`20–300%`), `Ctrl + Wheel` opacity (`20–100%`), inner zoom (`Shift + Wheel`, `100–800%`), free-form resize, and a 6-color brush (`✎`). Also available from clipboard history cards.
- **🎮 Custom PC Modes & Tray Controller** — Create, edit, and delete your own profiles (with custom colors, icons, power plans, apps to close via presets or running-apps picker, and apps to launch from your launcher or disk) and switch them in one click from the tray corner popup.
- **🎨 10 Glass Themes + Instant `EN / RU` Toggle** — Violet, Black, White, Ocean, Emerald, Ruby, Sunset, Sakura, Cyberpunk, and Gold + adjustable glass opacity.

---

### ⌨️ Global Hotkeys

| Shortcut | Feature |
| :--- | :--- |
| <kbd>Alt</kbd> + <kbd>Space</kbd> | Open / hide **AURA Launcher** overlay |
| <kbd>Alt</kbd> + <kbd>Shift</kbd> + <kbd>T</kbd> | Freeze screen — **Photo Translator (133 languages), OCR Text Copy & AI Assistant** |
| <kbd>Alt</kbd> + <kbd>T</kbd> | **Live Auto-Translator** for subtitles & game chats |
| <kbd>Alt</kbd> + <kbd>V</kbd> | Open **Smart Clipboard History** |
| <kbd>Print Screen</kbd> / <kbd>Win</kbd>+<kbd>Shift</kbd>+<kbd>S</kbd> | Trigger **Pin Screenshot** toast in the top-right corner |

---

### 📥 Installation

1. Download **`AuraLauncher_Setup_0.9.4.exe`** from **[Releases](https://github.com/ihnipisi-jpg/AuraLauncher/releases/latest)**.
2. Run the installer — no admin privileges required (installs cleanly to `%LOCALAPPDATA%\Programs\AURA Launcher` and preserves your existing settings/data on upgrade).
3. Press <kbd>Alt</kbd> + <kbd>Space</kbd> anywhere to launch AURA!

> [!NOTE]
> Because this beta `.exe` is not yet code-signed, Windows SmartScreen may show a warning on first run. Click **More info → Run anyway**. All source code is open in this repository.

> [!TIP]
> Want to use the **AI Assistant**? Open **⚙ Settings → AI Assistant** and paste a free API key from [Google AI Studio](https://aistudio.google.com/apikey). Your key never leaves your PC.

---

### 🛠 Run from Source

```powershell
python -m venv .venv
.\.venv\Scripts\pip install -r requirements.txt
.\.venv\Scripts\python.exe main.py --show
```

---

<details>
<summary>🇷🇺 <b>Описание на русском языке (нажмите, чтобы раскрыть)</b></summary>

### ✨ AURA Launcher `v0.9.4 Beta`

Современный безрамочный оверлей для **Windows 11** в стиле матового стекла (Acrylic Blur + 144 FPS анимации):

- **Мгновенный лаунчер (<kbd>Alt</kbd> + <kbd>Space</kbd>)** — автопоиск игр Steam (с обложками), Epic Games, Discord и ярлыков, умный поиск с исправлением раскладки, контроль запущенных окон, часы и питание ПК.
- **Переводчик по фото + копирование текста (<kbd>Alt</kbd> + <kbd>Shift</kbd> + <kbd>T</kbd>)** — заморозка экрана, **умный мультиязычный Windows OCR** (корректно читает русский, английский и смешанный RU/EN текст), выбор из **всех 133 языков Google Переводчика**, копирование как перевода (`Ctrl+C`), так и **распознанного текста с экрана** (`📋 Текст` / `Ctrl+Shift+C`), встроенный переводчик ответов и история.
- **Автоматический живой перевод (<kbd>Alt</kbd> + <kbd>T</kbd>)** — сам определяет любой язык в выделенной области (субтитры, чат в играх), переводит на выбранный в окне язык в реальном времени и позволяет в один клик скопировать перевод (`📋`) или оригинал (`T`).
- **ИИ-помощник (Google Gemini)** — анализ скриншотов и 4 быстрых вопроса по картинке (ваш бесплатный API-ключ хранится только локально).
- **Умный буфер обмена (<kbd>Alt</kbd> + <kbd>V</kbd>)** — текст и изображения, поиск, закрепление и быстрая вставка по `1–9`.
- **Автозакрепление скриншотов (аналог Snipaste)** — после снимка экрана (`Print Screen` / `Win+Shift+S`) появляется уведомление без перехвата фокуса с предложением закрепить картинку поверх всех окон: перетаскивание, масштаб колёсиком (`20–300%`), прозрачность `Ctrl + колёсико` (`20–100%`), лупа внутри рамки (`Shift + колёсико`, `100–800%`), свободное изменение рамки и кисть (`✎`). Доступно и из истории буфера.
- **Настраиваемые режимы ПК** — создавайте, редактируйте и удаляйте собственные режимы в удобном окне (из меню трея, угловой панели `⚙` или настроек `⚙ → Режимы ПК…`): готовые пресеты (*Браузеры*, *Мессенджеры*, *Торренты*), выбор из запущенных программ, запуск игр и приложений прямо из лаунчера, выбор цвета, значка и схемы питания.
- **10 тем оформления + кнопка `EN / RU`** — мгновенное переключение языка интерфейса прямо в лаунчере.

**Установка:** скачайте `AuraLauncher_Setup_0.9.4.exe` в разделе **[Releases](https://github.com/ihnipisi-jpg/AuraLauncher/releases/latest)** и запустите (права администратора не требуются, настройки при обновлении сохраняются).

</details>
