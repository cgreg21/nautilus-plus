"""The state of the Git repositories, for the « Git » column and the status bar.

Given a folder, writes {"summary", "root", "commit"} for its repository, or {} without one.
"""

import json
import os
import subprocess
import sys
import time

# The state of a repository is asked again after this, in seconds, or later when git is slow.
LIFE = 2
# A folder that is only looked at must run nothing of its own: no hook, no monitor, no download.
GIT = ['git', '--no-optional-locks', '-c', 'core.fsmonitor=false', '-c', 'core.hooksPath=/dev/null']
GIT_ENVIRONMENT = {**os.environ, 'GIT_NO_LAZY_FETCH': '1', 'GIT_TERMINAL_PROMPT': '0'}
STATES = {'??': 'nouveau', '!!': 'ignoré', 'A': 'ajouté', 'U': 'conflit'}

repositories = {}


def run(*command, **options):
    return subprocess.run(command, stdin=subprocess.DEVNULL, capture_output=True, check=True, timeout=10, **options).stdout


def is_real_folder(path):
    return os.path.isdir(path) and not os.path.islink(path)


class Repository:
    def __init__(self, root):
        self.root = root
        begun = time.monotonic()
        try:
            self.branch = self.git('symbolic-ref', '--short', 'HEAD').strip()
        except subprocess.SubprocessError:
            try:
                self.branch = self.git('rev-parse', '--short', 'HEAD').strip()
            except subprocess.SubprocessError:
                self.branch = ''
        try:
            self.changes = self.read_changes() if self.is_safe() else None
        except subprocess.SubprocessError:
            self.changes = None
        try:
            behind, ahead = self.git('rev-list', '--left-right', '--count', '@{upstream}...HEAD').split()
            self.distance = ' '.join(sign + number for sign, number in (('↑', ahead), ('↓', behind)) if number != '0')
        except subprocess.SubprocessError:  # Nothing to compare with.
            self.distance = ''
        now = time.monotonic()
        self.end = now + max(LIFE, 5 * (now - begun))

    def git(self, *arguments):
        return run(*GIT, '-C', self.root, *arguments, env=GIT_ENVIRONMENT).decode(errors='surrogateescape')

    def is_safe(self):
        """A filter set in the repository itself is a command that git status would run."""
        parts = self.git('config', '--list', '--show-scope', '--name-only', '-z').split('\0')
        return not any(scope in ('local', 'worktree') and name.lower().startswith('filter.')
                       for scope, name in zip(parts[::2], parts[1::2]))

    def read_changes(self):
        lines = self.git('status', '--porcelain', '-z', '--no-renames', '--untracked-files=normal', '--ignored',
                         '--ignore-submodules=all').split('\0')
        return {line[3:]: self.state(line[:2]) for line in lines if line}

    @staticmethod
    def state(code):
        if code in ('AA', 'DD'):
            return STATES['U']
        return STATES.get(code) or next((STATES[one] for one in 'UA' if one in code), 'modifié')

    def count(self, prefix=''):
        number = sum(state != STATES['!!'] and name.startswith(prefix) for name, state in self.changes.items())
        return 'à jour' if not number else '1 changement' if number == 1 else f'{number} changements'

    def summary(self):
        return ' · '.join(filter(None, (self.branch, self.count() if self.changes is not None else '', self.distance)))

    def last_commit(self):
        try:
            # A signature is checked by a command that the repository may choose.
            return self.git('log', '-1', '--no-show-signature', '--format=%s%n%an, %cr').strip()
        except subprocess.SubprocessError:  # No commit yet.
            return ''

    def describe(self, path):
        if path == self.root:
            return self.summary()
        is_folder = is_real_folder(path)
        name = os.path.relpath(path, self.root)
        if self.changes is None or name.split(os.sep)[0] == '.git':
            return ''
        if name in self.changes:
            return self.changes[name]
        # Git names a folder that is new or ignored, and not what it contains.
        parts = name.split(os.sep)
        for depth in range(1, len(parts) + is_folder):
            state = self.changes.get(os.sep.join(parts[:depth]) + os.sep)
            if state:
                return state
        return self.count(name + os.sep) if is_folder else 'à jour'


def find_repository(path):
    """The repository that is at this path or around it."""
    root = path if is_real_folder(path) else os.path.dirname(path)
    while not os.path.lexists(os.path.join(root, '.git')):
        if root == os.path.dirname(root):
            return None
        root = os.path.dirname(root)
    repository = repositories.get(root)
    if not repository or time.monotonic() > repository.end:
        repository = repositories[root] = Repository(root)
    return repository


def main():
    repository = find_repository(os.path.realpath(sys.argv[1]))
    print(json.dumps({'summary': repository.summary(), 'root': repository.root, 'commit': repository.last_commit()}
                     if repository else {}))


if __name__ == '__main__':
    main()
