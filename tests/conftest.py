from __future__ import annotations

import shutil
import socket
import subprocess
from pathlib import Path

import pytest
from aiohttp.abc import AbstractResolver

from musicbot.urlcheck import is_public_ip

HAS_FFMPEG = shutil.which("ffmpeg") is not None and shutil.which("ffprobe") is not None
needs_ffmpeg = pytest.mark.skipif(not HAS_FFMPEG, reason="ffmpeg/ffprobe не найдены")


class FakeResolver(AbstractResolver):
    """Резолвер с фиксированными ответами: имя → IP."""

    def __init__(self, mapping: dict[str, str]) -> None:
        self.mapping = mapping

    async def resolve(self, host, port=0, family=socket.AF_INET):
        if host not in self.mapping:
            raise OSError(f"unknown host {host}")
        return [
            {"hostname": host, "host": self.mapping[host], "port": port, "family": socket.AF_INET, "proto": 0, "flags": socket.AI_NUMERICHOST}
        ]

    async def close(self) -> None:
        pass


def allow_loopback(ip: str) -> bool:
    """В тестах локальный сервер играет роль «внешнего» источника."""
    return ip == "127.0.0.1" or is_public_ip(ip)


def make_audio(path: Path, seconds: float = 2.0, codec_args: tuple[str, ...] = ()) -> Path:
    subprocess.run(
        ["ffmpeg", "-nostdin", "-loglevel", "error", "-y", "-f", "lavfi", "-i", f"sine=frequency=440:duration={seconds}", *codec_args, str(path)],
        check=True,
    )
    return path


def make_image(path: Path, size: str = "800x600") -> Path:
    subprocess.run(
        ["ffmpeg", "-nostdin", "-loglevel", "error", "-y", "-f", "lavfi", "-i", f"color=c=red:s={size}", "-frames:v", "1", str(path)],
        check=True,
    )
    return path
