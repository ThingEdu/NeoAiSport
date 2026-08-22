"""Mở cửa sổ game — tách riêng vì chế độ ARM cần cờ SDL khác."""
from __future__ import annotations

import pygame

from neoaisport import config as C


def window_flags(is_arm=None):
    """Trên ARM dùng SCALED|DOUBLEBUF — đo trên NEO One: 24,5ms/khung thay 30,8ms."""
    if is_arm is None:
        is_arm = C.IS_ARM
    return pygame.SCALED | pygame.DOUBLEBUF if is_arm else 0


def open_window(caption):
    screen = pygame.display.set_mode((C.W, C.H), window_flags())
    pygame.display.set_caption(caption)
    return screen
