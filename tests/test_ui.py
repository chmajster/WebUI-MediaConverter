from __future__ import annotations

import asyncio
import html
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
import uuid
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
import httpx
import socketio
from websockets.exceptions import InvalidStatus
from websockets.asyncio.client import connect as ws_connect


ROOT = Path(__file__).resolve().parent.parent


@contextmanager
def running_server(tmp_path, chosen_files=None):
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0))
        port = sock.getsockname()[1]
    env = os.environ.copy()
    env['MEDIACONVERTER_DATA_DIR'] = str(tmp_path / 'app-data')
    log = (tmp_path / 'server.log').open('w+', encoding='utf-8')
    if chosen_files is None:
        command = [sys.executable, str(ROOT / 'main.py')]
    else:
        env['MEDIACONVERTER_TEST_CHOICES'] = json.dumps([str(path) for path in chosen_files])
        launcher = ("import json, os; import app.ui as app_ui; "
                    "app_ui.choose_local_files = lambda: json.loads(os.environ['MEDIACONVERTER_TEST_CHOICES']); "
                    "import main; main.main()")
        command = [sys.executable, '-c', launcher]
    proc = subprocess.Popen([*command, '--no-browser', '--port', str(port)],
                            cwd=ROOT, env=env, stdout=log, stderr=log,
                            creationflags=subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0)
    url = f'http://127.0.0.1:{port}'
    try:
        for _ in range(100):
            if proc.poll() is not None:
                log.seek(0)
                pytest.fail(f'Serwer zakończył pracę: {log.read()}')
            try:
                urllib.request.urlopen(url, timeout=.3).close()
                break
            except (OSError, urllib.error.URLError):
                time.sleep(.1)
        else:
            pytest.fail('Serwer nie uruchomił się.')
        yield url
    finally:
        proc.terminate()
        try: proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill(); proc.wait(timeout=5)
        log.close()


@pytest.fixture
def server(tmp_path):
    with running_server(tmp_path) as url:
        yield url


@pytest.fixture
def picker_server(tmp_path, sample):
    second = tmp_path / 'drugi plik żółw.mp4'
    shutil.copyfile(sample, second)
    choices = [sample, second]
    with running_server(tmp_path, choices) as url:
        yield url, choices


def read_page(url):
    with urllib.request.urlopen(url, timeout=10) as response:
        return response.read().decode('utf-8'), response.headers


def elements_from_page(page):
    content = re.search(r'parseElements\(String.raw`(.*?)`\)', page, re.S)
    assert content
    return json.loads(html.unescape(content.group(1)))


def find_element(elements, label, event=None):
    for key, element in elements.items():
        if not isinstance(element, dict): continue
        if element.get('props', {}).get('label') != label: continue
        handlers = element.get('events', [])
        if event is None: return int(key), element
        for handler in handlers:
            if handler['type'] == event:
                return int(key), handler
    raise AssertionError(f'Nie znaleziono kontrolki: {label}, {event}')


def test_all_views_and_origin_protection(server):
    for page in ('dashboard', 'video', 'audio', 'extract', 'subtitles', 'tools', 'batch', 'queue', 'history', 'settings'):
        content, headers = read_page(f'{server}/?page={page}')
        assert 'MediaConverter' in content and 'Server error' not in content
        assert headers['X-Frame-Options'] == 'DENY'
        if page in ('video', 'audio', 'extract', 'subtitles', 'tools', 'batch'):
            assert any(isinstance(element, dict) and element.get('text') == 'Zapisz w folderze pliku wejściowego'
                       for element in elements_from_page(content).values())
    request = urllib.request.Request(server, headers={'Origin': 'https://example.org'})
    with pytest.raises(urllib.error.HTTPError) as error:
        urllib.request.urlopen(request)
    assert error.value.code == 403


@pytest.mark.skipif(os.name != 'nt', reason='Skrypt startowy jest przeznaczony dla Windows.')
def test_start_script_help(tmp_path):
    env = os.environ.copy()
    env['MEDIACONVERTER_DATA_DIR'] = str(tmp_path / 'app-data')
    result = subprocess.run(['cmd.exe', '/c', 'start.bat', '--help'], cwd=ROOT, env=env,
                            capture_output=True, text=True, timeout=30)
    assert result.returncode == 0
    assert '--no-browser' in result.stdout and '--port' in result.stdout


@pytest.mark.asyncio
async def test_websocket_origin_and_actual_ui_conversion(server, sample, tmp_path):
    websocket = server.replace('http://', 'ws://') + '/_nicegui_ws/socket.io/?EIO=4&transport=websocket'
    with pytest.raises(InvalidStatus) as error:
        async with ws_connect(websocket, origin='https://example.org'):
            pass
    assert error.value.response.status_code == 403
    page, _ = await asyncio.to_thread(read_page, server + '/?page=video')
    elements = elements_from_page(page)
    client_id = re.search(r"'client_id': '([^']+)'", page).group(1)
    sio = socketio.AsyncClient(reconnection=False)
    updates = []
    @sio.on('update')
    async def on_update(data):
        updates.append(data)
        for key, value in data.items():
            if key == '_id': continue
            if value is None: elements.pop(str(key), None)
            else: elements[str(key)] = value
    await sio.connect(server + '?client_id=' + client_id, socketio_path='/_nicegui_ws/socket.io',
                      transports=['websocket'], headers={'Origin': server})
    try:
        ok = await sio.call('handshake', {'client_id': client_id, 'document_id': uuid.uuid4().hex,
                                        'tab_id': uuid.uuid4().hex, 'next_message_id': 0}, timeout=10)
        assert ok
        async def event(label, kind, value=None):
            element_id, handler = find_element(elements, label, kind)
            args = [] if kind == 'click' else [json.dumps(value)]
            await sio.emit('event', {'client_id': client_id, 'id': element_id,
                                     'listener_id': handler['listener_id'], 'args': args})
        async def wait_until(predicate, timeout=30):
            async with asyncio.timeout(timeout):
                while not predicate(): await asyncio.sleep(.05)
        await event('Kodek wideo', 'update:modelValue', {'value': 1, 'label': 'Kopiuj bez rekompresji'})
        await wait_until(lambda: find_element(elements, 'Szerokość (opcjonalnie)')[1].get('props', {}).get('disable') is True)
        await event('Kodek wideo', 'update:modelValue', {'value': 0, 'label': 'Automatycznie'})
        await wait_until(lambda: find_element(elements, 'Szerokość (opcjonalnie)')[1].get('props', {}).get('disable') is False)
        await event('Pełne ścieżki — każda w osobnym wierszu', 'update:value', f'\n  "{sample}"  \n\n')
        await event('Dodaj ścieżki', 'click')
        await wait_until(lambda: any(isinstance(v, dict) and v.get('text') == sample.name for v in elements.values()))
        upload_url = next(v['props']['url'] for v in elements.values() if isinstance(v, dict) and '/upload/' in v.get('props', {}).get('url', ''))
        async with httpx.AsyncClient() as client:
            with sample.open('rb') as source:
                response = await client.post(server + upload_url, files={'file': (sample.name, source, 'video/mp4')}, headers={'Origin': server})
        assert response.status_code == 200
        await wait_until(lambda: sum(isinstance(v, dict) and v.get('text') == sample.name for v in elements.values()) == 2)
        await event('Folder wynikowy', 'update:value', str(tmp_path))
        await event('Podgląd komendy', 'click')
        await wait_until(lambda: any(isinstance(v, dict) and v.get('text') == 'Podgląd polecenia FFmpeg' for v in elements.values()))
        await event('Zamknij', 'click')
        before_detail = set(elements)
        info_id, info_button = next((int(k), v) for k, v in elements.items()
                                    if isinstance(v, dict) and v.get('props', {}).get('icon') == 'info')
        info_handler = next(e for e in info_button['events'] if e['type'] == 'click')
        await sio.emit('event', {'client_id': client_id, 'id': info_id,
                                 'listener_id': info_handler['listener_id'], 'args': []})
        await wait_until(lambda: any(isinstance(v, dict) and v.get('props', {}).get('poster', '').startswith('/thumbnail/') for v in elements.values()))
        poster = next(v['props']['poster'] for v in elements.values()
                      if isinstance(v, dict) and v.get('props', {}).get('poster', '').startswith('/thumbnail/'))
        async with httpx.AsyncClient() as client:
            thumbnail = await client.get(server + poster)
        assert thumbnail.status_code == 200 and thumbnail.content.startswith(b'\xff\xd8')
        close_id, close_button = next((int(k), v) for k, v in elements.items() if k not in before_detail
                                      and isinstance(v, dict) and v.get('props', {}).get('icon') == 'close')
        close_handler = next(e for e in close_button['events'] if e['type'] == 'click')
        await sio.emit('event', {'client_id': client_id, 'id': close_id,
                                 'listener_id': close_handler['listener_id'], 'args': []})
        await event('Konwertuj', 'click')
        await wait_until(lambda: sum(isinstance(v, dict) and v.get('text') == 'Zakończono' for v in elements.values()) == 2)
        assert len(list(tmp_path.glob('*_konwersja*.mp4'))) == 2

        before_job_dialog = set(elements)
        await event('Szczegóły i log', 'click')
        await wait_until(lambda: any(k not in before_job_dialog and isinstance(v, dict) and v.get('text') == 'Szczegóły zadania'
                                     for k, v in elements.items()), timeout=5)
        job_dialog_id, job_dialog = next((k, v) for k, v in elements.items() if k not in before_job_dialog
                                         and isinstance(v, dict) and v.get('tag') == 'nicegui-dialog')
        assert job_dialog['props']['model-value'] is True
        await asyncio.sleep(2.2)
        assert job_dialog_id in elements and elements[job_dialog_id]['props']['model-value'] is True

        # A dismiss event models closing the dialog by Escape or clicking outside it.
        change = next(e for e in job_dialog['events'] if e['type'] == 'update:modelValue')
        await sio.emit('event', {'client_id': client_id, 'id': int(job_dialog_id),
                                 'listener_id': change['listener_id'], 'args': [json.dumps(False)]})
        await wait_until(lambda: job_dialog_id not in elements, timeout=5)

        before_clear_dialog = set(elements)
        await event('Wyczyść zakończone', 'click')
        await wait_until(lambda: any(k not in before_clear_dialog and isinstance(v, dict)
                                     and v.get('text') == 'Wyczyścić zakończone zadania?'
                                     for k, v in elements.items()), timeout=5)
        clear_dialog_id, clear_dialog = next((k, v) for k, v in elements.items() if k not in before_clear_dialog
                                             and isinstance(v, dict) and v.get('tag') == 'nicegui-dialog')
        assert clear_dialog['props']['model-value'] is True
        old_job_button_ids = {k for k, v in elements.items() if isinstance(v, dict)
                              and v.get('props', {}).get('label') == 'Szczegóły i log'}
        await event('Anuluj', 'click')
        await wait_until(lambda: elements[clear_dialog_id]['props']['model-value'] is False, timeout=5)
        await wait_until(lambda: any(k not in old_job_button_ids and isinstance(v, dict)
                                     and v.get('props', {}).get('label') == 'Szczegóły i log'
                                     for k, v in elements.items()), timeout=5)

        await event('Wyczyść zakończone', 'click')
        await wait_until(lambda: sum(isinstance(v, dict) and v.get('tag') == 'nicegui-dialog'
                                     and v.get('props', {}).get('model-value') is True
                                     for v in elements.values()) == 1, timeout=5)
        await event('Wyczyść', 'click')
        await wait_until(lambda: any(isinstance(v, dict) and v.get('text') == 'Brak zadań do wyświetlenia.'
                                     for v in elements.values()), timeout=5)
        assert len(list(tmp_path.glob('*_konwersja*.mp4'))) == 2
    finally:
        await sio.disconnect()


@pytest.mark.asyncio
async def test_subtitle_extraction_ui(server, subtitled_movie, bitmap_subtitled_movie, sample, tmp_path):
    page, _ = await asyncio.to_thread(read_page, server + '/?page=subtitles')
    elements = elements_from_page(page)
    client_id = re.search(r"'client_id': '([^']+)'", page).group(1)
    sio = socketio.AsyncClient(reconnection=False)

    @sio.on('update')
    async def on_update(data):
        for key, value in data.items():
            if key == '_id': continue
            if value is None: elements.pop(str(key), None)
            else: elements[str(key)] = value

    await sio.connect(server + '?client_id=' + client_id, socketio_path='/_nicegui_ws/socket.io',
                      transports=['websocket'], headers={'Origin': server})
    try:
        assert await sio.call('handshake', {'client_id': client_id, 'document_id': uuid.uuid4().hex,
                                            'tab_id': uuid.uuid4().hex, 'next_message_id': 0}, timeout=10)

        async def event(label, kind, value=None):
            if label.startswith('#'):
                element_id, checkbox = track_element(label)
                handler = next(e for e in checkbox['events'] if e['type'] == kind)
            else:
                element_id, handler = find_element(elements, label, kind)
            args = [] if kind == 'click' else [json.dumps(value)]
            await sio.emit('event', {'client_id': client_id, 'id': element_id,
                                     'listener_id': handler['listener_id'], 'args': args})

        def track_element(label):
            return next((int(k), v) for k, v in elements.items() if isinstance(v, dict)
                        and v.get('tag') == 'q-checkbox' and v.get('text') == label)

        async def wait_until(predicate):
            async with asyncio.timeout(30):
                while not predicate(): await asyncio.sleep(.05)

        await event('Pełne ścieżki — każda w osobnym wierszu', 'update:value', str(subtitled_movie))
        await event('Dodaj ścieżki', 'click')
        await wait_until(lambda: any(isinstance(v, dict) and v.get('text') == subtitled_movie.name for v in elements.values()))
        await wait_until(lambda: any(isinstance(v, dict) and v.get('text') == '#2 · pol · subrip'
                                     for v in elements.values()))
        assert track_element('#2 · pol · subrip')[1]['props']['model-value'] is True
        assert track_element('#3 · eng · ass')[1]['props']['model-value'] is True
        await event('#2 · pol · subrip', 'update:modelValue', False)
        await wait_until(lambda: track_element('#2 · pol · subrip')[1]['props']['model-value'] is False)

        # Refreshing the file list keeps the selected tracks and reports files without subtitles.
        await event('Pełne ścieżki — każda w osobnym wierszu', 'update:value', f'{sample}\n{bitmap_subtitled_movie}')
        await event('Dodaj ścieżki', 'click')
        await wait_until(lambda: any(isinstance(v, dict) and v.get('text') == 'Brak osadzonych napisów — plik zostanie pominięty.'
                                     for v in elements.values()))
        await wait_until(lambda: any(isinstance(v, dict) and v.get('text') == '#2 · jpn · hdmv_pgs_subtitle'
                                     for v in elements.values()))
        assert track_element('#2 · pol · subrip')[1]['props']['model-value'] is False
        assert track_element('#3 · eng · ass')[1]['props']['model-value'] is True
        assert track_element('#2 · jpn · hdmv_pgs_subtitle')[1]['props']['model-value'] is True
        await event('Folder wynikowy', 'update:value', str(tmp_path))
        await event('Wyodrębnij zaznaczone', 'click')
        await wait_until(lambda: sum(isinstance(v, dict) and v.get('text') == 'Zakończono' for v in elements.values()) == 2)
        outputs = list(tmp_path.glob('*_napisy_*.srt'))
        assert len(outputs) == 1 and '_napisy_3' in outputs[0].name
        assert 'Hello world' in outputs[0].read_text(encoding='utf-8-sig')
        assert len(list(tmp_path.glob('*_napisy_2.mks'))) == 1
    finally:
        await sio.disconnect()


@pytest.mark.asyncio
async def test_subtitles_can_be_saved_next_to_each_original(server, subtitled_movie, tmp_path):
    first_dir, second_dir = tmp_path / 'pierwszy folder', tmp_path / 'drugi folder'
    first_dir.mkdir()
    second_dir.mkdir()
    first, second = first_dir / 'pierwszy.mkv', second_dir / 'drugi.mkv'
    shutil.copyfile(subtitled_movie, first)
    shutil.copyfile(subtitled_movie, second)

    page, _ = await asyncio.to_thread(read_page, server + '/?page=subtitles')
    elements = elements_from_page(page)
    client_id = re.search(r"'client_id': '([^']+)'", page).group(1)
    sio = socketio.AsyncClient(reconnection=False)
    notifications = []

    @sio.on('update')
    async def on_update(data):
        for key, value in data.items():
            if key == '_id': continue
            if value is None: elements.pop(str(key), None)
            else: elements[str(key)] = value

    @sio.on('notify')
    async def on_notify(data):
        notifications.append(data)

    await sio.connect(server + '?client_id=' + client_id, socketio_path='/_nicegui_ws/socket.io',
                      transports=['websocket'], headers={'Origin': server})
    try:
        assert await sio.call('handshake', {'client_id': client_id, 'document_id': uuid.uuid4().hex,
                                            'tab_id': uuid.uuid4().hex, 'next_message_id': 0}, timeout=10)

        async def event(label, kind, value=None):
            if label == 'Zapisz w folderze pliku wejściowego':
                element_id, element = next((int(k), v) for k, v in elements.items() if isinstance(v, dict)
                                           and v.get('tag') == 'q-checkbox' and v.get('text') == label)
                handler = next(e for e in element['events'] if e['type'] == kind)
            else:
                element_id, handler = find_element(elements, label, kind)
            args = [] if kind == 'click' else [json.dumps(value)]
            await sio.emit('event', {'client_id': client_id, 'id': element_id,
                                     'listener_id': handler['listener_id'], 'args': args})

        async def wait_until(predicate):
            async with asyncio.timeout(30):
                while not predicate(): await asyncio.sleep(.05)

        def displayed(text):
            return any(isinstance(value, dict) and value.get('text') == text for value in elements.values())

        await event('Folder wynikowy', 'update:value', str(tmp_path))
        await event('Zapisz w folderze pliku wejściowego', 'update:modelValue', True)
        await wait_until(lambda: find_element(elements, 'Folder wynikowy')[1]['props'].get('disable') is True)
        await event('Zapisz w folderze pliku wejściowego', 'update:modelValue', False)
        await wait_until(lambda: find_element(elements, 'Folder wynikowy')[1]['props'].get('disable') is False)
        assert find_element(elements, 'Folder wynikowy')[1]['props']['value'] == str(tmp_path)
        await event('Zapisz w folderze pliku wejściowego', 'update:modelValue', True)
        await wait_until(lambda: find_element(elements, 'Folder wynikowy')[1]['props'].get('disable') is True)

        await event('Pełne ścieżki — każda w osobnym wierszu', 'update:value', f'{first}\n{second}')
        await event('Dodaj ścieżki', 'click')
        await wait_until(lambda: displayed(first.name) and displayed(second.name))

        # A browser upload has no original path and must not write results into the cleaned upload directory.
        upload_url = next(v['props']['url'] for v in elements.values()
                          if isinstance(v, dict) and '/upload/' in v.get('props', {}).get('url', ''))
        async with httpx.AsyncClient() as client:
            with first.open('rb') as source:
                response = await client.post(server + upload_url, files={'file': ('przeslany.mkv', source, 'video/x-matroska')},
                                             headers={'Origin': server})
        assert response.status_code == 200
        await wait_until(lambda: displayed('przeslany.mkv'))
        await event('Wyodrębnij zaznaczone', 'click')
        await wait_until(lambda: any('Nie można ustalić oryginalnego folderu' in n.get('message', '') for n in notifications))
        assert not list(first_dir.glob('*.srt')) and not list(second_dir.glob('*.srt'))

        await event('Wyczyść', 'click')
        await wait_until(lambda: not displayed('przeslany.mkv') and not displayed(first.name))
        await event('Dodaj ścieżki', 'click')
        await wait_until(lambda: displayed(first.name) and displayed(second.name))
        await event('Podgląd komendy', 'click')
        await wait_until(lambda: displayed('Podgląd polecenia FFmpeg'))
        assert any(str(first_dir / 'podglad.srt') in v.get('text', '') for v in elements.values() if isinstance(v, dict))
        await event('Zamknij', 'click')
        await event('Wyodrębnij zaznaczone', 'click')
        await wait_until(lambda: sum(isinstance(v, dict) and v.get('text') == 'Zakończono' for v in elements.values()) == 4)

        for directory, stem in ((first_dir, 'pierwszy'), (second_dir, 'drugi')):
            assert 'Zażółć gęślą jaźń' in (directory / f'{stem}_napisy_2.srt').read_text(encoding='utf-8-sig')
            assert 'Hello world' in (directory / f'{stem}_napisy_3.srt').read_text(encoding='utf-8-sig')
        assert not list(tmp_path.glob('*_napisy_*.srt'))
    finally:
        await sio.disconnect()


@pytest.mark.asyncio
async def test_batch_conversion_saves_each_file_next_to_original(server, sample, tmp_path):
    first_dir, second_dir = tmp_path / 'pierwszy folder', tmp_path / 'drugi folder'
    first_dir.mkdir()
    second_dir.mkdir()
    first, second = first_dir / 'pierwszy.mp4', second_dir / 'drugi.mp4'
    shutil.copyfile(sample, first)
    shutil.copyfile(sample, second)

    page, _ = await asyncio.to_thread(read_page, server + '/?page=batch')
    elements = elements_from_page(page)
    client_id = re.search(r"'client_id': '([^']+)'", page).group(1)
    sio = socketio.AsyncClient(reconnection=False)

    @sio.on('update')
    async def on_update(data):
        for key, value in data.items():
            if key == '_id': continue
            if value is None: elements.pop(str(key), None)
            else: elements[str(key)] = value

    await sio.connect(server + '?client_id=' + client_id, socketio_path='/_nicegui_ws/socket.io',
                      transports=['websocket'], headers={'Origin': server})
    try:
        assert await sio.call('handshake', {'client_id': client_id, 'document_id': uuid.uuid4().hex,
                                            'tab_id': uuid.uuid4().hex, 'next_message_id': 0}, timeout=10)

        async def event(label, kind, value=None):
            if label == 'Zapisz w folderze pliku wejściowego':
                element_id, element = next((int(k), v) for k, v in elements.items() if isinstance(v, dict)
                                           and v.get('tag') == 'q-checkbox' and v.get('text') == label)
                handler = next(e for e in element['events'] if e['type'] == kind)
            else:
                element_id, handler = find_element(elements, label, kind)
            args = [] if kind == 'click' else [json.dumps(value)]
            await sio.emit('event', {'client_id': client_id, 'id': element_id,
                                     'listener_id': handler['listener_id'], 'args': args})

        async def wait_until(predicate):
            async with asyncio.timeout(30):
                while not predicate(): await asyncio.sleep(.05)

        def displayed(text):
            return any(isinstance(value, dict) and value.get('text') == text for value in elements.values())

        await event('Kodek wideo', 'update:modelValue', {'value': 1, 'label': 'Kopiuj bez rekompresji'})
        await wait_until(lambda: find_element(elements, 'Szerokość (opcjonalnie)')[1]['props'].get('disable') is True)
        await event('Kodek audio', 'update:modelValue', {'value': 1, 'label': 'Kopiuj bez rekompresji'})
        await event('Pełne ścieżki — każda w osobnym wierszu', 'update:value', f'{first}\n{second}')
        await event('Dodaj ścieżki', 'click')
        await wait_until(lambda: displayed(first.name) and displayed(second.name))
        await event('Folder wynikowy', 'update:value', str(tmp_path))
        await event('Zapisz w folderze pliku wejściowego', 'update:modelValue', True)
        await wait_until(lambda: find_element(elements, 'Folder wynikowy')[1]['props'].get('disable') is True)
        await event('Podgląd komendy', 'click')
        await wait_until(lambda: displayed('Podgląd polecenia FFmpeg'))
        assert any(str(first_dir / 'podglad.mp4') in v.get('text', '') for v in elements.values() if isinstance(v, dict))
        await event('Zamknij', 'click')
        await event('Konwertuj', 'click')
        await wait_until(lambda: sum(isinstance(v, dict) and v.get('text') == 'Zakończono' for v in elements.values()) == 2)
        assert (first_dir / 'pierwszy_konwersja.mp4').stat().st_size > 0
        assert (second_dir / 'drugi_konwersja.mp4').stat().st_size > 0
        assert first.is_file() and second.is_file()
        assert not list(tmp_path.glob('*_konwersja.mp4'))
    finally:
        await sio.disconnect()


@pytest.mark.parametrize(('page', 'operation', 'output_format'), [
    ('video', 'video', 'mp4'), ('audio', 'audio', 'mp3'), ('extract', 'extract', 'mp3'),
    ('batch', 'video', 'mp4'), ('batch', 'audio', 'mp3'), ('batch', 'extract', 'mp3'),
    ('tools', 'gif', 'mp4'), ('tools', 'frames', 'mp4'), ('tools', 'thumbnail', 'mp4'),
])
def test_same_directory_specs_for_converters(page, operation, output_format, tmp_path):
    from app.ui import Interface

    interface = Interface.__new__(Interface)
    interface.page = page
    interface.operation = interface.batch_operation = operation
    interface.upload_dir = tmp_path / 'data' / 'uploads'
    paths = [tmp_path / 'jeden' / 'pierwszy.mp4', tmp_path / 'dwa' / 'drugi.mp4']
    interface.files = [{'path': str(path)} for path in paths]
    interface.controls = {'format': SimpleNamespace(value=output_format),
                          'output_same_as_source': SimpleNamespace(value=True),
                          'output_dir': SimpleNamespace(value=str(tmp_path), enabled=False)}

    specs = interface.specs()
    assert [spec.output_dir for spec in specs] == [str(path.parent) for path in paths]
    assert [spec.sources for spec in specs] == [[str(path)] for path in paths]

    interface.controls['output_same_as_source'].value = False
    interface.controls['output_dir'].enabled = True
    assert [spec.output_dir for spec in interface.specs()] == [str(tmp_path), str(tmp_path)]


@pytest.mark.parametrize(('operation', 'output_format'), [('merge_video', 'mp4'), ('merge_audio', 'mp3')])
def test_merge_destination_uses_first_source(operation, output_format, tmp_path):
    from app.ui import Interface

    interface = Interface.__new__(Interface)
    interface.page, interface.operation = 'tools', operation
    interface.upload_dir = tmp_path / 'data' / 'uploads'
    first = tmp_path / 'jeden' / 'pierwszy.mp4'
    uploaded = interface.upload_dir / 'id' / 'drugi.mp4'
    interface.files = [{'path': str(first)}, {'path': str(uploaded)}]
    interface.controls = {'format': SimpleNamespace(value=output_format),
                          'output_same_as_source': SimpleNamespace(value=True),
                          'output_dir': SimpleNamespace(value=str(tmp_path), enabled=False)}

    spec, = interface.specs()
    assert spec.sources == [str(first), str(uploaded)] and spec.output_dir == str(first.parent)
    interface.files.reverse()
    with pytest.raises(ValueError, match='Nie można ustalić oryginalnego folderu'):
        interface.specs()


def test_batch_same_directory_rejects_browser_upload_before_creating_jobs(tmp_path):
    from app.ui import Interface

    interface = Interface.__new__(Interface)
    interface.page, interface.batch_operation = 'batch', 'video'
    interface.upload_dir = tmp_path / 'data' / 'uploads'
    interface.files = [{'path': str(tmp_path / 'oryginał.mp4')},
                       {'path': str(interface.upload_dir / 'id' / 'przesłany.mp4')}]
    interface.controls = {'format': SimpleNamespace(value='mp4'),
                          'output_same_as_source': SimpleNamespace(value=True),
                          'output_dir': SimpleNamespace(value=str(tmp_path), enabled=False)}
    with pytest.raises(ValueError, match='Nie można ustalić oryginalnego folderu'):
        interface.specs()


@pytest.mark.asyncio
async def test_empty_path_button_selects_original_files(picker_server, tmp_path):
    server_url, choices = picker_server
    page, _ = await asyncio.to_thread(read_page, server_url + '/?page=video')
    elements = elements_from_page(page)
    client_id = re.search(r"'client_id': '([^']+)'", page).group(1)
    sio = socketio.AsyncClient(reconnection=False)
    notifications = []

    @sio.on('update')
    async def on_update(data):
        for key, value in data.items():
            if key == '_id': continue
            if value is None: elements.pop(str(key), None)
            else: elements[str(key)] = value

    @sio.on('notify')
    async def on_notify(data):
        notifications.append(data)

    await sio.connect(server_url + '?client_id=' + client_id, socketio_path='/_nicegui_ws/socket.io',
                      transports=['websocket'], headers={'Origin': server_url})
    try:
        ok = await sio.call('handshake', {'client_id': client_id, 'document_id': uuid.uuid4().hex,
                                        'tab_id': uuid.uuid4().hex, 'next_message_id': 0}, timeout=10)
        assert ok

        async def click_paths():
            element_id, handler = find_element(elements, 'Dodaj ścieżki', 'click')
            await sio.emit('event', {'client_id': client_id, 'id': element_id,
                                     'listener_id': handler['listener_id'], 'args': []})

        async def wait_until(predicate):
            async with asyncio.timeout(15):
                while not predicate(): await asyncio.sleep(.05)

        await click_paths()
        await wait_until(lambda: all(any(isinstance(v, dict) and v.get('text') == path.name
                                             for v in elements.values()) for path in choices))
        await wait_until(lambda: not find_element(elements, 'Dodaj ścieżki')[1].get('props', {}).get('disable'))
        assert not list((tmp_path / 'app-data' / 'uploads').iterdir())

        await click_paths()
        await wait_until(lambda: any('Pominięto pliki' in notification.get('message', '')
                                     for notification in notifications))
        for path in choices:
            assert sum(isinstance(v, dict) and v.get('text') == path.name for v in elements.values()) == 1
    finally:
        await sio.disconnect()


@pytest.mark.asyncio
async def test_picker_cancel_and_error_are_handled(monkeypatch):
    import app.ui as app_ui

    interface = app_ui.Interface.__new__(app_ui.Interface)
    interface.path_picker_open = False
    interface.add_paths = AsyncMock()
    notifications = []
    monkeypatch.setattr(app_ui.ui, 'notify', lambda message, **kwargs: notifications.append((message, kwargs)))
    monkeypatch.setattr(app_ui, 'choose_local_files', lambda: [])
    await interface.add_local_paths('')
    interface.add_paths.assert_not_awaited()
    assert not notifications and not interface.path_picker_open

    def fail_picker():
        raise RuntimeError('brak okna')
    monkeypatch.setattr(app_ui, 'choose_local_files', fail_picker)
    await interface.add_local_paths('  \n')
    assert 'Nie można otworzyć okna wyboru plików' in notifications[-1][0]
    assert notifications[-1][1]['type'] == 'negative' and not interface.path_picker_open


@pytest.mark.asyncio
async def test_same_path_is_not_added_twice_during_probe(tmp_path, monkeypatch):
    import app.ui as app_ui

    source = tmp_path / 'plik.mp4'
    source.touch()
    started, release = threading.Event(), threading.Event()

    def slow_probe(path, ffprobe):
        started.set()
        if not release.wait(timeout=10): raise TimeoutError('Odczyt pliku nie został zwolniony.')
        return {'streams': [], 'size': 0}

    monkeypatch.setattr(app_ui, 'probe', slow_probe)
    monkeypatch.setattr(app_ui.ui, 'notify', lambda *args, **kwargs: None)
    interface = app_ui.Interface.__new__(app_ui.Interface)
    interface.files = []
    interface.pending_paths = set()
    interface.manager = SimpleNamespace(ffprobe='ffprobe', ffmpeg=None)
    interface.page = 'dashboard'
    first = asyncio.create_task(interface.add_paths([str(source)]))
    try:
        assert await asyncio.to_thread(started.wait, 5)
        second = asyncio.create_task(interface.add_paths([str(source)]))
        await asyncio.sleep(0)
        release.set()
        await asyncio.gather(first, second)
        assert [item['path'] for item in interface.files] == [str(source.resolve())]
    finally:
        release.set()
        await asyncio.gather(first, return_exceptions=True)
        for item in interface.files:
            app_ui.PREVIEWS.pop(item['token'], None)
