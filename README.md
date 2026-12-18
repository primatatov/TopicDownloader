[Read in English](README.md) | [Читать на русском](README.ru.md)

# Telegram Topic Cyrillic File Downloader

A Python tool built on `telethon` to catalog files with Cyrillic characters in their filenames from a Telegram channel/group and download selected items in parallel with resume support.

## Features
- **Incremental Cataloging (`scanned_files.txt`):** Scans the full history on the first run and only fetches newer posts on subsequent runs based on the catalog file's modification timestamp. Replaces the previous catalog file when new entries are found, prepending a `************ DD.MM.YYYY HH:MM:SS ********************` header.
- **Smart Filtering & Deduplication:**
  - Filters strictly by **filename** containing Cyrillic characters.
  - Excludes videos, GIFs, audio/voice messages, and forwarded posts.
  - Keeps only the latest version of duplicate uploads (e.g., `(1)`, `(2)`) while preserving multi-volume archives and release years like `(2019)`.
- **High-Speed Multi-Threaded Downloads (`need_files.txt`):**
  - Uses independent MTProto connections (`_create_exported_sender` + `GetFileRequest`) and `cryptg` C-acceleration for Telegram Desktop-level download speeds.
  - Preserves exact line order from `need_files.txt`.
  - **Interval-Based Resume (`.part` + `.part.json`):** Tracks completed byte ranges so interrupted downloads resume seamlessly even if the worker count (`workers`) is changed between runs.
- **External Configuration (`config.json`):** Auto-generates a template on first launch.

## Requirements
- Python 3.10 or higher
- `telethon`
- `python-socks[asyncio]` (for HTTP/SOCKS5 proxy support)
- `cryptg` (recommended for hardware-accelerated MTProto decryption)

## Installation

1. Create a project folder and place `TopicDownloader.py` inside it.
2. Install dependencies:
   ```bash
   pip install telethon "python-socks[asyncio]" cryptg
   ```

## Configuration

Run the script once to auto-generate **`config.json`**:
```bash
python TopicDownloader.py
```

Edit `config.json` with your settings:
```json
{
    "api_id": 1234567,
    "api_hash": "00ff00ff00ff00ff00ff00ff00ff00ff",
    "chat": 0,
    "session_path": "TopicDownloader",
    "download_dir": "C:\\Downloads\\TopicDownloader",
    "workers": 6,
    "proxy": {
        "type": "http",
        "host": "127.0.0.1",
        "port": 12345
    }
}
```
- **`api_id` & `api_hash`:** Get your credentials from [my.telegram.org](https://telegram.org) (or use the default Telegram Desktop public keys).
- **`chat`:** Private channel/supergroup numeric ID with `-100` prefix (e.g., `-1001234567890`) or public `@username`.
- **`workers`:** Number of parallel download connections (recommended: `4`–`6`).
- **`proxy`:** Set to `null` if connecting directly without a proxy.

## Usage

1. **Build the catalog:** Run `python TopicDownloader.py`. It will generate **`scanned_files.txt`** formatted as:
   ```text
   ************ 18.12.2026 03:00:00 ********************
   Filename.zip	377.2 08.03.2023 21:00:00	Post description
   ```
2. **Queue downloads:** Copy the desired lines from `scanned_files.txt` into **`need_files.txt`** (full lines or filenames only).
3. **Download files:** Run `python TopicDownloader.py` again. Files are downloaded in order into `download_dir` with a live progress bar, speed, and ETA.

> **Security Note:** Never share your `.session` file, `config.json`, or `api_hash` publicly, as they grant access to your Telegram account.
