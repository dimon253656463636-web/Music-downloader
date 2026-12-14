"""Защита от второго экземпляра: два процесса с одним токеном мешают друг другу получать обновления."""

from __future__ import annotations

import os
from pathlib import Path
from typing import IO


class SingleInstance:
    """Блокировка файла, которую может держать только один процесс."""

    def __init__(self, path: Path) -> None:
        """Запоминает путь к файлу блокировки; сама блокировка берётся в acquire()."""
        self._path = path
        self._fh: IO[str] | None = None

    def acquire(self) -> bool:
        """Берёт блокировку; False — её уже держит другой процесс.

        Блокировка снимается сама при завершении процесса, даже аварийном.
        """
        self._path.parent.mkdir(parents=True, exist_ok=True)
        fh = self._path.open("a+")
        try:
            if os.name == "nt":
                import msvcrt

                fh.seek(0)
                msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            fh.close()
            return False
        self._fh = fh
        return True

    def release(self) -> None:
        """Снимает блокировку."""
        if self._fh is not None:
            self._fh.close()
            self._fh = None
