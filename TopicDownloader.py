import os
import re
import sys
import time
import json
import asyncio
from datetime import datetime, timezone
import python_socks
from telethon import TelegramClient
import ctypes
import shutil
import ctypes

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
CONFIG_PATH = os.path.join(BASE_DIR, 'config.json')
SESSION_PATH = os.path.join(BASE_DIR, 'TopicDownloader')
DEFAULT_CONFIG = {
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

if not os.path.exists(CONFIG_PATH):
    with open(CONFIG_PATH, 'w', encoding='utf-8') as f:
        json.dump(DEFAULT_CONFIG, f, ensure_ascii=False, indent=4)
    print(f'Создан шаблон конфигурации: {CONFIG_PATH}')
    print('Проверьте настройки в config.json и запустите скрипт повторно.')
    sys.exit(0)

with open(CONFIG_PATH, 'r', encoding='utf-8') as f:
    config = json.load(f)

API_ID = int(config['api_id'])
API_HASH = str(config['api_hash'])
WORKERS = int(config['workers'])

proxy_cfg = config.get('proxy')
proxy_arg = None

NEED_FILES_PATH = os.path.join(BASE_DIR, 'need_files.txt')
CATALOG_PATH = os.path.join(BASE_DIR, 'scanned_files.txt')
DOWNLOAD_DIR = str(config['download_dir'])

def get_filesystem_name(path: str) -> str:
    """Возвращает имя файловой системы раздела в Windows (например, 'NTFS', 'exFAT', 'FAT32')."""
    if os.name != 'nt':
        return ''
    drive, _ = os.path.splitdrive(os.path.abspath(path))
    if not drive:
        return ''
    fs_name_buf = ctypes.create_unicode_buffer(261)
    ok = ctypes.windll.kernel32.GetVolumeInformationW(
        ctypes.c_wchar_p(drive + '\\'),
        None,
        0,
        None,
        None,
        None,
        fs_name_buf,
        ctypes.sizeof(fs_name_buf)
    )
    return fs_name_buf.value.upper() if ok else ''

FS_NAME = get_filesystem_name(DOWNLOAD_DIR)
TEMP_DIR = os.path.join(BASE_DIR, '_temp_downloads')
USE_TEMP_DIR = FS_NAME in ('EXFAT', 'FAT32', 'FAT')

if USE_TEMP_DIR:
    os.makedirs(TEMP_DIR, exist_ok=True)
    print(f'Диск назначения имеет ФС {FS_NAME} ({DOWNLOAD_DIR}). Временная закачка в: {TEMP_DIR}')
    
raw_chat = config['chat']
if isinstance(raw_chat, str) and raw_chat.lstrip('-').isdigit():
    CHAT = int(raw_chat)
else:
    CHAT = raw_chat

cyrillic_pattern = re.compile(r'[а-яА-ЯёЁ]')
duplicate_suffix_pattern = re.compile(r'\s*\(\d{1,2}\)(?=\.[^.]+$)')
os.makedirs(DOWNLOAD_DIR, exist_ok=True)

proxy_cfg = config.get('proxy')
proxy_arg = None
if proxy_cfg:
    proxy_type = (
        python_socks.ProxyType.SOCKS5 if proxy_cfg.get('type', '').lower() == 'socks5' else python_socks.ProxyType.HTTP
    )
    proxy_arg = (proxy_type, proxy_cfg['host'], int(proxy_cfg['port']))

client = TelegramClient(
    SESSION_PATH,
    API_ID,
    API_HASH,
    proxy=proxy_arg
)

def get_base_key(filename: str) -> str:
    """Приводит 'Book (1).zip' и 'Book.zip' к единому ключу 'book.zip', сохраняя год (2019)."""
    return duplicate_suffix_pattern.sub('', filename).strip().lower()

def format_size_mb(size_bytes: int | None) -> str:
    """Форматирует размер файла в МБ."""
    if not size_bytes:
        return ''
    mb = size_bytes / (1024 * 1024)
    return f'{mb:.1f}'

def load_needed_files(path: str) -> list[str]:
    needed: list[str] = []
    seen: set[str] = set()
    if not os.path.exists(path):
        return needed
    with open(path, 'r', encoding='utf-8') as f:
        for line in f:
            line = line.strip()
            if line and not line.startswith('***'):
                filename = line.split('\t', 1)[0].strip()
                if filename and filename not in seen:
                    seen.add(filename)
                    needed.append(filename)
    return needed

def clean_caption(text: str | None) -> str:
    if not text:
        return ''
    return re.sub(r'\s+', ' ', text).strip()

def make_progress_callback(filename: str, initial_offset: int = 0):
    """Создаёт callback для отрисовки прогресс-бара, скорости и ETA в одной строке консоли."""
    start_time = time.time()
    last_update = 0.0

    def callback(current: int, total: int):
        nonlocal last_update
        now = time.time()
        # Отрисовываем сразу при старте (last_update == 0.0), на 100% и не чаще 5 раз в секунду
        if last_update > 0.0 and current < total and (now - last_update) < 0.2:
            return
        last_update = now

        elapsed = max(now - start_time, 0.001)
        session_bytes = max(0, current - initial_offset)
        speed_mb = (session_bytes / (1024 * 1024)) / elapsed
        cur_mb = current / (1024 * 1024)

        if total > 0:
            tot_mb = total / (1024 * 1024)
            pct = current * 100 / total
            filled = int(30 * current // total)
            bar = '█' * filled + '░' * (30 - filled)
            bytes_per_sec = session_bytes / elapsed
            if bytes_per_sec > 0:
                eta_sec = int((total - current) / bytes_per_sec)
                mins, secs = divmod(eta_sec, 60)
                eta_str = f'{mins:02d}:{secs:02d}'
            else:
                eta_str = '--:--'
            line = f'\r[{bar}] {pct:5.1f}% | {cur_mb:.1f}/{tot_mb:.1f} МБ | {speed_mb:.2f} МБ/с | ETA {eta_str}'
        else:
            line = f'\rСкачано: {cur_mb:.1f} МБ | {speed_mb:.2f} МБ/с'

        sys.stdout.write(line)
        sys.stdout.flush()

    return callback

async def download_needed(needed_files: list[str]) -> int:
    """Находит и скачивает файлы из need_files.txt через поиск по каналу."""
    downloaded = 0
    i = 0
    count = len(needed_files)
    work_dir = TEMP_DIR if USE_TEMP_DIR else DOWNLOAD_DIR

    for target_name in needed_files:
        i += 1
        filepath = os.path.join(DOWNLOAD_DIR, target_name)
        if os.path.exists(filepath):
            print(f'{i}/{count} [Пропуск, уже скачан] {target_name}')
            continue

        query = os.path.splitext(target_name)[0]
        found_msg = None
        async for msg in client.iter_messages(CHAT, search=query, limit=20):
            if msg.document and msg.file and msg.file.name == target_name:
                found_msg = msg
                break

        if found_msg:
            temp_path = os.path.join(work_dir, target_name + '.part')
            action = '[Докачка]' if os.path.exists(temp_path + '.json') else '[Скачивание]'
            print(f'{i}/{count} {action} {target_name}')

            await fast_download(
                client,
                found_msg,
                temp_path,
                workers=WORKERS
            )
            sys.stdout.write('\n')

            if USE_TEMP_DIR:
                print(f'Копирование на съёмный диск -> {filepath}...')
                shutil.move(temp_path, filepath)
            else:
                os.replace(temp_path, filepath)

            downloaded += 1
        else:
            print(f'{i}/{count} [Не найден документ для скачивания] {target_name}')

    return downloaded

async def fast_download(
    client: TelegramClient,
    message,
    filepath: str,
    workers: int = 8
):
    """Скачивает документ в несколько параллельных потоков с поддержкой докачки .part."""
    doc = message.document
    total_size = doc.size
    chunk_size = 512 * 1024  # 512 КБ — максимальный размер блока в Telegram API
    state_path = filepath + '.json'

    part_size = (total_size + workers - 1) // workers
    part_size = ((part_size + chunk_size - 1) // chunk_size) * chunk_size

    # Инициализируем диапазоны [start, end) для каждого воркера
    ranges: list[list[int]] = []
    for i in range(workers):
        start = i * part_size
        end = min(start + part_size, total_size)
        ranges.append([start, end])

    resumed = False
    if os.path.exists(filepath) and os.path.exists(state_path) and os.path.getsize(filepath) == total_size:
        try:
            with open(state_path, 'r', encoding='utf-8') as sf:
                saved = json.load(sf)
            if (
                saved.get('total_size') == total_size
                and len(saved.get('offsets', [])) == workers
            ):
                for i, saved_offset in enumerate(saved['offsets']):
                    if ranges[i][0] <= saved_offset <= ranges[i][1]:
                        ranges[i][0] = saved_offset
                resumed = True
        except Exception:
            resumed = False

    if not resumed:
        with open(filepath, 'wb') as f:
            if total_size > 0:
                f.truncate(total_size)

    # Считаем уже скачанный объём для корректного старта прогресс-бара
    downloaded_bytes = 0
    for i in range(workers):
        orig_start = i * part_size
        cur_start, end = ranges[i]
        if orig_start < total_size:
            downloaded_bytes += max(0, cur_start - orig_start)

    progress_cb = make_progress_callback(os.path.basename(filepath), initial_offset=downloaded_bytes)
    progress_cb(downloaded_bytes, total_size)

    lock = asyncio.Lock()
    last_state_save = 0.0

    def save_state():
        tmp_state = state_path + '.tmp'
        with open(tmp_state, 'w', encoding='utf-8') as sf:
            json.dump(
                {
                    'total_size': total_size,
                    'offsets': [r[0] for r in ranges]
                },
                sf
            )
        os.replace(tmp_state, state_path)

    if not resumed:
        save_state()

    async def worker(worker_idx: int):
        nonlocal downloaded_bytes, last_state_save
        cur_offset, end_offset = ranges[worker_idx]
        if cur_offset >= end_offset:
            return

        with open(filepath, 'r+b') as f:
            f.seek(cur_offset)
            bytes_left = end_offset - cur_offset

            async for chunk in client.iter_download(doc, offset=cur_offset, request_size=chunk_size):
                if bytes_left <= 0:
                    break
                if len(chunk) > bytes_left:
                    chunk = chunk[:bytes_left]

                f.write(chunk)
                written = len(chunk)
                bytes_left -= written

                async with lock:
                    ranges[worker_idx][0] += written
                    downloaded_bytes += written
                    progress_cb(downloaded_bytes, total_size)
                    # Сохраняем чекпоинт докачки на диск раз в 1 секунду
                    now = asyncio.get_running_loop().time()
                    if (now - last_state_save) >= 1.0:
                        f.flush()
                        save_state()
                        last_state_save = now

    await asyncio.gather(*(worker(i) for i in range(workers)))

    if os.path.exists(state_path):
        os.remove(state_path)

async def main():
    await client.get_dialogs()

    # 1. Сначала скачиваем всё, что указано в need_files.txt
    needed_files = load_needed_files(NEED_FILES_PATH)
    print(f'Загружено файлов для скачивания из need_files.txt: {len(needed_files)}')
    downloaded = await download_needed(needed_files) if needed_files else 0

    # 2. Проверяем дату последнего сканирования по файлу scanned_files.txt
    catalog_exists = os.path.exists(CATALOG_PATH)
    since_dt: datetime | None = None

    if catalog_exists:
        mtime = os.path.getmtime(CATALOG_PATH)
        since_dt = datetime.fromtimestamp(mtime, tz=timezone.utc)
        print(f'Файл каталога найден. Ищем сообщения новее: {since_dt.astimezone().strftime("%d.%m.%Y %H:%M:%S")}')
    else:
        print('Файл каталога не найден. Сканируем всю историю канала...')

    # Элементы: (date_dt, filename, size_str, description)
    new_records: list[tuple[datetime, str, str, str]] = []
    latest_msg_ts: float | None = None

    async for message in client.iter_messages(CHAT):
        if message.date:
            msg_ts = message.date.timestamp()
            if latest_msg_ts is None or msg_ts > latest_msg_ts:
                latest_msg_ts = msg_ts

            if since_dt is not None and message.date <= since_dt:
                break
        # Отсекаем пересланные посты (мемы)
        if message.forward:
            continue
        filename = None
        size_str = ''
        if message.document and message.file and message.file.name:
            filename = message.file.name
            size_str = format_size_mb(message.file.size)
        elif message.web_preview and message.web_preview.title:
            filename = message.web_preview.title.strip()

        if not filename or not cyrillic_pattern.search(filename):
            continue

        description = clean_caption(message.message)
        new_records.append((message.date, filename, size_str, description))

    if not new_records:
        print('\nНовых файлов с кириллицей не найдено. Старый файл оставлен без изменений.')
        print(f'Скачано новых файлов по списку need_files.txt: {downloaded}.')
        return

    # Оставляем только последние версии дубликатов (например, '(1).zip')
    dedup_new: dict[str, tuple[datetime, str, str, str]] = {}
    for msg_date, filename, size_str, description in reversed(new_records):
        dedup_new[get_base_key(filename)] = (msg_date, filename, size_str, description)

    if catalog_exists:
        os.remove(CATALOG_PATH)

    first_msg_date = new_records[0][0].astimezone().strftime('%d.%m.%Y %H:%M:%S')
    with open(CATALOG_PATH, 'w', encoding='utf-8') as f:
        f.write(f'************ {first_msg_date} ********************\n')
        for msg_date, filename, size_str, description in reversed(list(dedup_new.values())):
            post_dt = msg_date.astimezone().strftime('%d.%m.%Y %H:%M:%S')
            f.write(f'{filename}\t{size_str}\t{post_dt}\t{description}\n')

    if latest_msg_ts is not None:
        os.utime(CATALOG_PATH, (latest_msg_ts, latest_msg_ts))

    print(f'\nГотово!')
    print(f'Создан новый {os.path.basename(CATALOG_PATH)} (старый удалён). Записей: {len(dedup_new)}.')
    print(f'Скачано новых файлов по списку need_files.txt: {downloaded}.')

with client:
    client.loop.run_until_complete(main())
