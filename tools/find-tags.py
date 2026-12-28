"""Finds the files that have tags in a folder and below, in a process of its own.

Writes one {"path", "tags", "is_folder"} per line, as it finds them.
"""

import json
import os
import sys
from collections import deque

ATTRIBUTE = 'user.xdg.tags'


def main():
    os.nice(10)
    root = sys.argv[1]
    device = os.stat(root).st_dev
    # The nearest folders first: this is where most of what is looked for is.
    folders = deque([root])
    while folders:
        try:
            entries = os.scandir(folders.popleft())
        except OSError:  # Not allowed, or gone since then.
            continue
        with entries:
            for entry in entries:
                # Like the search of Files, not in what is hidden. A link has the tags of what it leads to.
                if entry.name.startswith('.') or entry.is_symlink():
                    continue
                try:
                    is_folder = entry.is_dir(follow_symlinks=False)
                    # Not into other disks or servers that are mounted there.
                    if is_folder and entry.stat(follow_symlinks=False).st_dev == device:
                        folders.append(entry.path)
                    text = os.getxattr(entry.path, ATTRIBUTE).decode(errors='replace')
                    entry.path.encode()
                except (OSError, UnicodeEncodeError):  # Nearly always: no tag.
                    continue
                tags = [tag.strip() for tag in text.split(',') if tag.strip()]
                if tags:
                    print(json.dumps({'path': entry.path, 'tags': tags, 'is_folder': is_folder}), flush=True)


if __name__ == '__main__':
    main()
