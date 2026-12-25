"""Exclude project-local settings from trial snapshots and copies."""

from pathlib import Path
import shutil


def trial_ignore(*patterns):
    ignore = shutil.ignore_patterns(*patterns)

    def excluded(directory, names):
        skipped = ignore(directory, names)
        parent = Path(directory)
        for name in names:
            if name in skipped:
                continue
            path = parent / name
            if parent.name.casefold() == ".wanwan" and name.casefold() == "local":
                skipped.add(name)
            elif path.is_symlink() or getattr(path, "is_junction", lambda: False)():
                parts = [part.casefold() for part in path.resolve().parts]
                if (".wanwan", "local") in zip(parts, parts[1:]):
                    skipped.add(name)
        return skipped

    return excluded
