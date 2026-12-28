"""Finds what the added columns of Files show, in a process of its own: a slow file does not block Files.

Reads one {"path", "type"} per line, and writes one {"path", "dimensions", "duration", "git"} per line.
"""

import json
import os
import subprocess
import sys

from git_state import find_repository, run
from PIL import Image

# Only the header is read: a huge image is no danger.
Image.MAX_IMAGE_PIXELS = None
ORIENTATION, SIDEWAYS = 0x0112, (5, 6, 7, 8)
HEIC = ('image/heic', 'image/heif')
known = {}


def written(width, height):
    # Files sorts text: the spaces put 800 before 1920.
    return f'{width:>6} × {height}'


def heic_dimensions(path):
    """Pillow does not read these photos. ImageMagick does, with its package for HEIC, and gives the size as shown."""
    try:
        with open(path, 'rb') as photo:
            found = subprocess.run(['magick', 'identify', '-ping', '-format', '%w %h ', 'heic:-[0]'], stdin=photo,
                                   capture_output=True, check=True, timeout=10).stdout
        return written(*map(int, found.split()[:2]))
    except (OSError, ValueError, TypeError, subprocess.SubprocessError):
        return ''


def dimensions(path, kind):
    if kind in HEIC:
        return heic_dimensions(path)
    try:
        with Image.open(path) as image:
            width, height = image.size
            # As it is shown: a photo may be stored on its side.
            if image.format in ('JPEG', 'WEBP', 'TIFF') and image.getexif().get(ORIENTATION) in SIDEWAYS:
                width, height = height, width
    except Exception:  # Pillow has many ways to refuse a damaged file.
        return ''
    return written(width, height)


def duration(path):
    try:
        found = run('ffprobe', '-v', 'error', '-protocol_whitelist', 'file', '-show_entries', 'format=duration',
                    '-of', 'csv=p=0', '-i', f'file:{path}')
        seconds = round(float(found))
    except (OSError, ValueError, subprocess.SubprocessError):
        return ''
    minutes, seconds = divmod(seconds, 60)
    hours, minutes = divmod(minutes, 60)
    text = f'{hours}:{minutes:02}:{seconds:02}' if hours else f'{minutes}:{seconds:02}'
    return f'{text:>10}'


def media(path, kind):
    """The dimensions and the duration, kept as long as the file does not change."""
    if not kind.startswith(('image/', 'video/')):
        return '', ''
    state = os.stat(path)
    key = (path, state.st_mtime_ns, state.st_size)
    if key not in known:
        if len(known) > 20000:
            known.clear()
        known[key] = (dimensions(path, kind), '') if kind.startswith('image/') else ('', duration(path))
    return known[key]


def main():
    os.nice(10)
    for line in sys.stdin:
        order = json.loads(line)
        answer = {'path': order['path'], 'dimensions': '', 'duration': '', 'git': ''}
        try:
            answer['dimensions'], answer['duration'] = media(order['path'], order['type'])
            repository = find_repository(order['path'])
            answer['git'] = repository.describe(order['path']) if repository else ''
        except (OSError, subprocess.SubprocessError):  # Gone since then, or git is not installed.
            pass
        print(json.dumps(answer), flush=True)


if __name__ == '__main__':
    main()
