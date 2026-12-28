"""Does the image actions of Files, in a process of its own: a long one does not block Files.

Reads {"action", "value", "files": [[path, format], …]} on its input, and writes {"done": number, "failed": [[name, why], …]}.
"""

import json
import locale
import os
import shutil
import subprocess
import sys
import tempfile

from gi.repository import Gio, GLib

EXTENSIONS = {'jpeg': '.jpg', 'png': '.png', 'webp': '.webp'}
# These hold one image: the first one of an animation.
SINGLE = ('jpeg', 'png')
ANIMATED = ('gif', 'webp')
# For the others, ImageMagick keeps the quality of the original, or loses nothing.
QUALITY = {'webp': '90', 'heic': '80'}


def magick(source, *arguments, output=subprocess.PIPE):
    """Runs ImageMagick on a file. It is given the content and not the name, where it reads [1], %d or * as orders."""
    with open(source, 'rb') as content:
        return subprocess.run(['magick', *arguments], stdin=content, stdout=output, stderr=subprocess.PIPE, check=True).stdout


def write(source, kind, target, orders, folder):
    """The changed image, in a temporary file of the folder."""
    handle, path = tempfile.mkstemp(prefix='.nautilus-plus-', dir=folder)
    try:
        with open(handle, 'wb') as output:
            frame = '[0]' if target in SINGLE else ''
            whole = ['-coalesce'] if kind in ANIMATED and not frame else []
            # Without the metadata, or in another format, nothing else tells which way up a photo is.
            magick(source, f'{kind}:-{frame}', *whole, '-auto-orient', *orders,
                   *(['-quality', QUALITY[target]] if target in QUALITY else []), f'{target}:-', output=output)
        shutil.copymode(source, path)
    except BaseException:
        os.unlink(path)
        raise
    return path


def place(path, folder, stem, extension):
    """Gives the temporary file its name, or the first free one: « photo (2).jpg ». Never overwrites."""
    number = 1
    while True:
        name = os.path.join(folder, stem + (f' ({number})' if number > 1 else '') + extension)
        try:
            open(name, 'x').close()
        except FileExistsError:
            number += 1
            continue
        os.replace(path, name)
        return


def convert(source, kind, target):
    folder, name = os.path.split(source)
    # On white, as JPEG has no transparency.
    orders = ['-background', 'white', '-alpha', 'remove', '-alpha', 'off'] if target == 'jpeg' else []
    place(write(source, kind, target, orders, folder), folder, os.path.splitext(name)[0], EXTENSIONS[target])


def reduce(source, kind, size):
    width, height = map(int, magick(source, 'identify', '-ping', '-format', '%w %h', f'{kind}:-[0]').split())
    if max(width, height) <= size:
        raise ValueError(f'déjà plus petite ({width} × {height})')
    folder, name = os.path.split(source)
    stem, extension = os.path.splitext(name)
    path = write(source, kind, kind, ['-resize', f'{size}x{size}>'], folder)
    place(path, folder, f'{stem} ({size} px)', extension)


def rotate(source, kind, angle):
    folder, name = os.path.split(source)
    path = write(source, kind, kind, ['-rotate', str(angle), '+repage'], folder)
    try:
        # It is still the same image: it keeps its color tags.
        for attribute in os.listxattr(source):
            if attribute.startswith('user.'):
                os.setxattr(path, attribute, os.getxattr(source, attribute))
        # The original stays in the trash.
        Gio.File.new_for_path(source).trash(None)
    except (OSError, GLib.Error):
        os.unlink(path)
        raise
    place(path, folder, *os.path.splitext(name))


def clean(source, kind, _value):
    folder, name = os.path.split(source)
    stem, extension = os.path.splitext(name)
    with tempfile.NamedTemporaryFile(suffix='.icc') as colors:
        # The color profile says nothing of the author, and the colors would change without it.
        try:
            colors.write(magick(source, f'{kind}:-[0]', 'icc:-'))
            colors.flush()
            keep = ['-profile', f'icc:{colors.name}']
        except subprocess.CalledProcessError:  # No profile.
            keep = []
        path = write(source, kind, kind, ['-strip', *keep], folder)
    place(path, folder, f'{stem} (sans métadonnées)', extension)


def reason(error):
    if isinstance(error, subprocess.CalledProcessError):
        # The words of ImageMagick are for the journal.
        print(error.stderr.decode(errors='replace').strip(), file=sys.stderr)
        if b'no decode delegate' in error.stderr and b'HEIC' in error.stderr.upper():
            return 'installer le paquet ImageMagick-heic pour lire les photos HEIC'
        return 'image illisible'
    return getattr(error, 'message', None) or getattr(error, 'strerror', None) or str(error)


def main():
    # The reasons that come from the system, in the language of the user.
    locale.setlocale(locale.LC_ALL, '')
    work = json.load(sys.stdin)
    action = {'convert': convert, 'reduce': reduce, 'rotate': rotate, 'clean': clean}[work['action']]
    done, failed = 0, []
    for source, kind in work['files']:
        try:
            action(source, kind, work['value'])
            done += 1
        except (OSError, ValueError, GLib.Error, subprocess.CalledProcessError) as error:
            failed.append([os.path.basename(source), reason(error)])
    json.dump({'done': done, 'failed': failed}, sys.stdout)


if __name__ == '__main__':
    main()
