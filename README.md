# Coding Control Room (CCR)

## Overview

**Coding Control Room (CCR)** is an intelligent, native right-to-left (RTL) desktop application built for Persian-speaking developers. More than a simple AI chat wrapper, CCR is an integrated workspace for **programming project ideation, specialized coding mentorship, 5-level skill assessment, 4-layer web search (RAG), and developer knowledge management** in a fast, extensible desktop app.

If you want a coding assistant that lets you switch between multiple Large Language Models (LLMs), remembers your preferences across conversations with long-term memory, supports Python plugins, and exports polished PDF and Markdown documents, CCR is built for that workflow.

## Requirements & Prerequisites

To run CCR locally, you need:

- **Operating System:** **Windows 10 or 11 only** (this release is built specifically for Windows and does not currently support Linux or macOS)
- **Python:** Version `3.10` or higher (with `pip`)
- **API Keys (at least one primary key):**
  - Primary OpenAI-compatible API key (configured by default for **GapGPT**)
  - **Groq** API key *(optional)*: for fast models and automatic fallback
  - Lightweight/cheap model API key *(optional)*: for background tasks such as automatic chat title generation and topic color detection
  - **Tavily** and **Serper** API keys *(optional)*: for layers 1 and 2 of the web search pipeline (layers 3 and 4, DuckDuckGo and SearxNG, work without API keys)

> **Note:** All core settings, base URLs, models, and API keys are organized in `core/config.py` with detailed inline comments. In addition, an interactive **Onboarding Wizard** launches on first run so you can configure your theme, accent color, and API keys directly in the UI (and update them later in the Settings panel).

## Installation & Usage

### 1. Clone the Repository

```bash
git clone https://github.com/moeinebrahimzade89/coding_control_room.git
cd coding_control_room
```

### 2. Create and Activate a Virtual Environment (Recommended)

**PowerShell:**

```powershell
python -m venv venv
.\venv\Scripts\Activate.ps1
```

**Command Prompt (CMD):**

```cmd
python -m venv venv
venv\Scripts\activate.bat
```

### 3. Install Dependencies

All required packages are listed in `requirements.txt`. Install them with:

```bash
pip install -r requirements.txt
```

### 4. Configuration & API Keys (`core/config.py`)

Project configuration is managed in `core/config.py`, which includes detailed comments explaining every section. If you want to customize default endpoints (`BASE_URL`), available models (`AVAILABLE_MODELS`), or API keys before launching, open `core/config.py` and configure the relevant entries:

```python
# Primary API server settings (OpenAI Compatible - GapGPT)
BASE_URL = "https://api.gapgpt.app/v1"
API_KEY = os.environ.get("OPENAI_API_KEY", "")

# Cheap / fast client settings (chat titles & topic color detection)
CHEAP_API_KEY = os.environ.get("CHEAP_API_KEY", "")

# Groq server settings (fast fallback client)
GROQ_API_KEY = os.environ.get("GROQ_API_KEY", "")

# Web search tools (Layers 1 & 2)
TAVILY_API_KEY = os.environ.get("TAVILY_API_KEY", "")
SERPER_API_KEY = os.environ.get("SERPER_API_KEY", "")
```

> If you prefer not to edit `core/config.py` manually, simply launch the app and enter your API keys through the **Onboarding Wizard** or the **Settings** panel.

### 5. Run the Application

```bash
python main.py
```

On first launch, bundled Persian fonts are loaded automatically, a Windows desktop shortcut is created, and the **Onboarding Wizard** walks you through theme and API key setup.

## Key Features

- **Multi-Model AI Support:** Switch seamlessly between `DeepSeek`, `GPT`, `Claude`, `Gemini`, `Gemma`, `Qwen`, `Grok`, and `GPT OSS 120`, with automatic Groq fallback for auxiliary tasks.
- **Specialized Coding Mentorship & Project Ideation:** Engineered system prompts tailored for **Python, C, C++, JavaScript, Java, HTML/CSS, Rust**, and **Multi-language (`multi`)** workflows, with interactive Generative UI support.
- **5-Level Smart Skill Assessment & Profile:** Evaluate your level across 10 domains (**Python, C, C++, JavaScript, Java, Rust, HTML/CSS, Git, GitHub, Docker**) with weighted scoring, AI evaluation, and interactive visual scorecards with charts.
- **Cross-Chat Long-Term Memory:** Automatically summarizes your context and preferences in the background (stripping fenced code blocks and Base64 images) with per-chat memory toggles.
- **4-Layer Resilient Web Search (RAG):** Powered by a decision subagent and a researcher subagent that automatically fetch up-to-date documentation using a 4-layer fallback chain: **Tavily → Serper.dev → DuckDuckGo → SearxNG**.
- **Python Plugin Architecture:** Isolated, safe plugin system with `.zip` installation (including Drag & Drop). Ships with three built-in plugins:
  - `prompt_modes`: Select mentor personas and expand slash commands (e.g. `/review`, `/debug`)
  - `snippet_vault`: Store, search, and one-click insert reusable prompts and code snippets
  - `time_coach`: Track coding sessions, timers, and daily/weekly productivity reports
- **Multimodal File Attachments:** Attach code and text files, images and screenshots (from disk or directly from the clipboard), and PDF documents with automatic text extraction.
- **Advanced Conversation Management:** Chat branching, message editing and regeneration, automatic chat titles and topic color tagging, pinning, and Persian/Arabic-normalized full-text search.
- **Professional PDF & Markdown Export:** Export AI responses to print-ready PDF (rendered via Headless Chromium with embedded Persian fonts) or enriched Markdown with `YAML Frontmatter`.
- **Rich UI Customization:** Dark/light themes, adjustable UI and chat font sizes, bundled Persian font suite (Vazir, Sahel, Shabnam, Samim, Estedad, Lalezar, Mikhak, B-Koodak, Tanha, etc.), and native Windows notifications.
- **Safe Offline Updater:** Update via `.zip` packages using a staged, detached updater with automatic Rollback support and strict protection for user databases, settings, API keys, and plugins.

## Tech Stack & Architecture Mapping

CCR is built using a **Layered Architecture**, where each technology serves a clear role:

| Layer / Subsystem | Technologies & Libraries | Usage in Project |
| :--- | :--- | :--- |
| **Desktop UI (`ui/`)** | `PySide6` (`QtWidgets`, `QtCore`, `QtGui`) | Main window, custom title bar, sidebar, settings panel, plugins panel, onboarding wizard, splash screen, animations, and keyboard shortcuts |
| **Embedded Chat & Assessment Renderer (`ui/web_engine.py`, `resources/templates/`)** | `PySide6 QtWebEngine` (Chromium), `QWebChannel` (`qwebchannel.js`), HTML5, CSS3, JavaScript | Modern chat rendering, interactive UI components, assessment scorecards, and two-way JS ↔ Python communication bridge |
| **Markdown, Code Highlighting & Charts (`resources/assets/`)** | `marked.min.js`, `highlight.min.js`, `atom-one-dark.min.css`, `Chart.js` (`chart.umd.min.js`), `Markdown` (Python) | Markdown-to-HTML rendering, code syntax highlighting, and interactive charts in skill assessment reports |
| **AI Clients & Subagents (`core/api/`)** | `openai` SDK, `groq` SDK, `requests` | OpenAI-compatible API requests (e.g. GapGPT), response streaming, tool execution (`tool_calls`), Groq fallback client, and subagent routing |
| **4-Layer Web Search Engine (`utils/search_tool.py`)** | `requests`, `ddgs`, `curl_cffi`, `BeautifulSoup4` (`bs4`) | Tavily and Serper API integration, DuckDuckGo and SearxNG fallback search, and clean web page content extraction |
| **Database & Persistence (`data/repositories/`)** | `sqlite3` (Python standard library) | Local storage for chats, messages, settings, assessment reports, long-term memory, and plugin state using the Repository pattern and non-destructive schema migrations |
| **Attachments & Exporters (`utils/`)** | `PyMuPDF` (`fitz`), `pypdf` / `PyPDF2`, `QWebEnginePage` (Headless) | PDF text extraction, input image optimization, headless Chromium PDF export, and enriched Markdown export |
| **Windows Integration (`main.py`, `utils/shortcut.py`, `utils/icon_converter.py`)** | `ctypes`, `pywin32` (`win32com`), `PySide6` (`QImage`/`QPainter`) | Windows taskbar `AppUserModelID` registration, desktop shortcut creation, and multi-size `.png` to `.ico` conversion |
| **Plugin System & Offline Updater (`core/plugin_manager.py`, `core/updater.py`)** | Python standard library (`zipfile`, `importlib`, `subprocess`, `json`, `pathlib`) | Isolated plugin loading, `.zip` package validation, and detached offline updates with Rollback support |

## Project Structure

```text
coding_control_room/
├── main.py                  # Application entry point (bootstrap, fonts, splash, onboarding)
├── requirements.txt         # Python dependencies
├── LICENSE                  # Project license (PRSL v1.0)
├── core/                    # Core business logic layer
│   ├── config.py            # Base settings, API keys, model registry, protected update paths
│   ├── api/                 # API client, streaming, tool executor, memory & assessment evaluator
│   ├── prompt_library/      # Language-specific prompts, modes, and memory prompts
│   ├── plugin_manager.py    # Plugin lifecycle, sandboxing, and hook dispatcher
│   ├── updater.py           # Offline .zip updater with staging and rollback
│   └── workers.py           # Background threads to keep the UI responsive
├── data/                    # Data access & storage layer
│   ├── storage.py           # Unified data facade
│   ├── question_bank.py     # Assessment question bank manager
│   ├── repositories/        # SQLite repositories (chats, messages, memory, search, plugins, etc.)
│   └── plugins/             # Built-in plugins (prompt_modes, snippet_vault, time_coach)
├── ui/                      # Presentation layer (PySide6)
│   ├── main_window/         # Main window and controllers (chat, sidebar, export, integrations)
│   ├── chat/                # Chat panel, input bar, and attachment handling
│   ├── assessment/          # 5-level assessment engine, quiz view, and results view
│   ├── web_engine.py        # QWebEnginePage management and JS ↔ Python bridge
│   ├── onboarding.py        # First-run onboarding wizard
│   ├── settings_panel.py    # Application settings panel
│   ├── plugins_panel.py     # Plugin manager & .zip installer panel
│   └── update_panel.py      # Offline update panel
├── utils/                   # Utilities (web search, PDF/MD export, files, shortcuts, fonts, notifications)
├── resources/               # HTML/CSS/JS templates, JSON question banks, Persian fonts, and icons
└── scripts/                 # Helper scripts for building offline update packages
```

## Keyboard Shortcuts

| Shortcut | Action |
| :--- | :--- |
| `Enter` | Send message |
| `Shift + Enter` | Insert a new line in the message box |
| `Ctrl + Alt + C` | Copy the last AI response |
| `Ctrl + Alt + R` | Regenerate the last AI response |
| `Ctrl + Alt + P` | Export the last AI response to PDF |
| `Ctrl + Alt + B` | Create a new branch from the last message |
| `Ctrl + Alt + S` | Toggle Settings panel |
| `Ctrl + Alt + H` | Show/hide sidebar |
| `Ctrl + Alt + T` | Toggle Dark / Light theme |
| `Ctrl + Alt + D` / `Ctrl + Alt + L` | Switch directly to Dark / Light theme |
| `Ctrl + Alt + =` / `Ctrl + Alt + -` | Increase / decrease UI font size |
| `Ctrl + Alt + ]` / `Ctrl + Alt + [` | Increase / decrease chat font size |

## Plugin Development

CCR's plugin system lets you extend the app using Python. Each plugin is a folder (or `.zip` archive) containing at least two files:

- `manifest.json`: Plugin metadata (`id`, `name`, `version`, `author`, `description`, `entry`, `capabilities`)
- `plugin.py`: Entry point supporting chat hooks (`chat_hook`), sidebar panels (`sidebar_panel`), custom AI tools (`ai_tool`), and settings widgets (`settings_widget`)

Refer to the three built-in plugins in `data/plugins/` as reference implementations.

## Contributing & Bug Reports

If you encounter a bug or have a feature suggestion, please open an issue in the repository's **Issues** tab. Before submitting a Pull Request, please review the contributions section in the `LICENSE` file.

## License

This project is licensed under the **Project Restricted Source License (PRSL) Version 1.0**. Personal, non-commercial use is permitted in accordance with the license terms; commercial use and redistribution without explicit written permission are prohibited. See the `LICENSE` file for full details.

Built for the Persian developer community | Repository: [moeinebrahimzade89/coding\_control\_room](https://www.google.com/search?q=https%3A%2F%2Fgithub.com%2Fmoeinebrahimzade89%2Fcoding_control_room)
