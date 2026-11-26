"""Standalone cooperative test isolation; never imports application/settings.

Not an OS sandbox for hostile/native code. Install in each interpreter before
test imports. No child launch is allowed: audit hooks do not cross exec/spawn.
"""
import os
from pathlib import Path


class IsolationViolation(RuntimeError):
    pass


class OfflineSQLiteGuard:
    def __init__(self, workspace):
        self.workspace = Path(workspace).resolve(strict=True)
        if not self.workspace.is_dir():
            raise IsolationViolation('ISOLATION_WORKSPACE_REQUIRED')

    def allowed_path(self, raw):
        if not isinstance(raw, (str, bytes, os.PathLike)):
            raise IsolationViolation('ISOLATION_PATH_REQUIRED')
        raw = os.fsdecode(raw)
        # Reject URI parsing ambiguity (file:, query, encoding, NTFS streams).
        path = Path(raw)
        if (not raw or raw.lower().startswith('file:') or any(c in raw for c in ('?', '#', '%', '\x00'))
                or ':' in raw.removeprefix(path.drive) or '..' in path.parts):
            raise IsolationViolation('ISOLATION_PATH_AMBIGUOUS')
        resolved = path.resolve()
        if resolved == self.workspace or not resolved.is_relative_to(self.workspace):
            raise IsolationViolation('ISOLATION_OUTSIDE_WORKSPACE')
        # Hard links can keep a lexical inside-workspace path pointing at an
        # existing outside file. Reject shared inode identities where exposed.
        if resolved.exists() and resolved.is_file() and resolved.stat().st_nlink > 1:
            raise IsolationViolation('ISOLATION_HARDLINK_FORBIDDEN')
        return resolved

    def audit(self, event, args):
        if event == 'sqlite3.connect':
            if args[0] == ':memory:':
                return
            self.allowed_path(args[0])
        elif event in {'subprocess.Popen', 'os.system', 'os.exec', 'os.posix_spawn',
                       'os.fork', 'os.forkpty', 'os.startfile'}:
            raise IsolationViolation('ISOLATION_CHILD_PROCESS_FORBIDDEN')
        elif event.startswith('socket.'):
            raise IsolationViolation('ISOLATION_NETWORK_FORBIDDEN')
        elif event == 'open':
            if not isinstance(args[0], (str, bytes, os.PathLike)):
                return  # Existing file descriptors are a documented limitation.
            raw = os.fsdecode(args[0])
            mode, flags = args[1], args[2]
            writing = (isinstance(mode, str) and any(c in mode for c in 'wax+')) or bool(flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC))
            if writing:
                self.allowed_path(raw)
        elif event in {'os.mkdir', 'os.remove', 'os.rmdir', 'os.rename', 'os.link', 'os.symlink',
                       'os.chmod', 'os.chown', 'os.truncate'}:
            for raw in args[:2] if event in {'os.rename', 'os.link', 'os.symlink'} else args[:1]:
                self.allowed_path(raw)
