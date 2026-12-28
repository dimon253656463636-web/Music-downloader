"""Общие помощники тестов и понятный отчёт о результатах."""

from __future__ import annotations

import shutil
import socket
import subprocess
from pathlib import Path

import pytest
from aiohttp.abc import AbstractResolver

from musicbot.urlcheck import is_public_ip

HAS_FFMPEG = shutil.which("ffmpeg") is not None and shutil.which("ffprobe") is not None
needs_ffmpeg = pytest.mark.skipif(not HAS_FFMPEG, reason="Для теста нужны FFmpeg и ffprobe. Проверьте, что обе программы доступны в PATH.")


def pytest_itemcollected(item):
    """Каждая проверка входит ровно в один из двух независимых прогонов."""
    groups = {mark.name for mark in item.iter_markers()} & {"unit", "integration"}
    if len(groups) != 1:
        raise pytest.UsageError(f"{item.nodeid} needs exactly one mark, unit or integration")


def pytest_configure(config):
    """Добавляет русские результаты, сохраняя штатные идентификаторы и коды выхода pytest."""
    from tests.reporting import Results

    config.pluginmanager.register(Results(config), "musicbot-results")


class FakeResolver(AbstractResolver):
    """Подменяет DNS: возвращает заранее заданный IP для каждого имени."""

    def __init__(self, mapping: dict[str, str]) -> None:
        """Запоминает таблицу «имя → IP»."""
        self.mapping = mapping

    async def resolve(self, host, port=0, family=socket.AF_INET):
        """Возвращает IP из таблицы. Вызывает OSError, если имени в ней нет."""
        if host not in self.mapping:
            raise OSError(f"unknown host {host}")
        return [
            {"hostname": host, "host": self.mapping[host], "port": port, "family": socket.AF_INET, "proto": 0, "flags": socket.AI_NUMERICHOST}
        ]

    async def close(self) -> None:
        """Ничего не делает: закрывать нечего."""


def allow_loopback(ip: str) -> bool:
    """Разрешает 127.0.0.1: в тестах локальный сервер играет роль внешнего источника."""
    return ip == "127.0.0.1" or is_public_ip(ip)


def make_audio(path: Path, seconds: float = 2.0, codec_args: tuple[str, ...] = ()) -> Path:
    """Создаёт через FFmpeg тестовый звук заданной длины."""
    subprocess.run(
        ["ffmpeg", "-nostdin", "-loglevel", "error", "-y", "-f", "lavfi", "-i", f"sine=frequency=440:duration={seconds}", *codec_args, str(path)],
        check=True,
    )
    return path


def make_image(path: Path, size: str = "800x600") -> Path:
    """Создаёт через FFmpeg одноцветную картинку."""
    subprocess.run(
        ["ffmpeg", "-nostdin", "-loglevel", "error", "-y", "-f", "lavfi", "-i", f"color=c=red:s={size}", "-frames:v", "1", str(path)],
        check=True,
    )
    return path
