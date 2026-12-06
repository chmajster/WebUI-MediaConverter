from __future__ import annotations

import shutil
import struct
import subprocess
from pathlib import Path

import pytest


@pytest.fixture(scope='session')
def binaries():
    ffmpeg, ffprobe = shutil.which('ffmpeg'), shutil.which('ffprobe')
    if not ffmpeg or not ffprobe:
        pytest.skip('Test wymaga FFmpeg i FFprobe w PATH.')
    return ffmpeg, ffprobe


@pytest.fixture(scope='session')
def sample(tmp_path_factory, binaries):
    root = tmp_path_factory.mktemp('materiały z polskimi znakami')
    movie = root / 'próbka wideo.mp4'
    command = [binaries[0], '-hide_banner', '-loglevel', 'error', '-y',
               '-f', 'lavfi', '-i', 'testsrc2=size=160x90:rate=15',
               '-f', 'lavfi', '-i', 'sine=frequency=440:sample_rate=44100',
               '-t', '2', '-c:v', 'libx264', '-pix_fmt', 'yuv420p', '-c:a', 'aac', str(movie)]
    subprocess.run(command, check=True, capture_output=True, timeout=60)
    return movie


@pytest.fixture(scope='session')
def subtitled_movie(tmp_path_factory, binaries, sample):
    root = tmp_path_factory.mktemp('film z napisami')
    first, second = root / 'polski.srt', root / 'angielski.srt'
    first.write_text('1\n00:00:00,100 --> 00:00:01,200\nZażółć gęślą jaźń\n', encoding='utf-8')
    second.write_text('1\n00:00:00,200 --> 00:00:01,400\nHello world\n', encoding='utf-8')
    movie = root / 'film z napisami.mkv'
    command = [binaries[0], '-hide_banner', '-loglevel', 'error', '-y', '-i', str(sample),
               '-i', str(first), '-i', str(second), '-map', '0:v:0', '-map', '0:a:0',
               '-map', '1:s:0', '-map', '2:s:0', '-c:v', 'copy', '-c:a', 'copy',
               '-c:s:0', 'srt', '-c:s:1', 'ass', '-metadata:s:s:0', 'language=pol',
               '-metadata:s:s:1', 'language=eng', str(movie)]
    subprocess.run(command, check=True, capture_output=True, timeout=60)
    return movie


@pytest.fixture(scope='session')
def bitmap_subtitled_movie(tmp_path_factory, binaries, sample):
    root = tmp_path_factory.mktemp('film z napisami obrazkowymi')
    sup = root / 'grafika.sup'

    def segment(kind, payload, timestamp):
        return b'PG' + struct.pack('>IIBH', timestamp, timestamp, kind, len(payload)) + payload

    # A small, valid PGS display set followed by a clear-screen display set.
    pcs = struct.pack('>HHBHBBBB', 1920, 1080, 0x10, 0, 0x80, 0, 0, 1)
    pcs += struct.pack('>HBBHH', 0, 0, 0, 0, 0)
    window = struct.pack('>BBHHHH', 1, 0, 0, 0, 2, 2)
    palette = bytes([0, 0, 0, 16, 128, 128, 0, 1, 235, 128, 128, 255])
    rle = bytes([1, 1, 0, 0, 1, 1, 0, 0])
    image = struct.pack('>HBB', 0, 0, 0xc0) + (len(rle) + 4).to_bytes(3, 'big') + struct.pack('>HH', 2, 2) + rle
    clear = struct.pack('>HHBHBBBB', 1920, 1080, 0x10, 1, 0, 0, 0, 0)
    sup.write_bytes(b''.join(segment(kind, payload, 9000) for kind, payload in
                             [(0x16, pcs), (0x17, window), (0x14, palette), (0x15, image), (0x80, b'')])
                    + segment(0x16, clear, 108000) + segment(0x80, b'', 108000))
    movie = root / 'film PGS.mkv'
    command = [binaries[0], '-hide_banner', '-loglevel', 'error', '-y', '-i', str(sample), '-i', str(sup),
               '-map', '0:v:0', '-map', '0:a:0', '-map', '1:s:0', '-c', 'copy',
               '-metadata:s:s:0', 'language=jpn', str(movie)]
    subprocess.run(command, check=True, capture_output=True, timeout=60)
    return movie
