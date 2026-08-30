"""Con Dế được vẽ lại từ đầu mỗi khung — trên NEO One tốn 10,91ms/khung cho 8 con."""
import pygame

from neoaisport import config as C
from neoaisport.ui import sprites


def _init():
    pygame.init()
    pygame.display.set_mode((64, 48))


def test_the_same_cricket_is_drawn_once_and_reused():
    _init()
    a = sprites.cricket_surface(C.BLUE_ELECTRIC, 1.0, 0.4, 0.0, None)
    b = sprites.cricket_surface(C.BLUE_ELECTRIC, 1.0, 0.4, 0.0, None)
    assert a is b, "cùng tham số phải trả về CÙNG một surface, không vẽ lại"


def test_a_different_colour_is_a_different_cricket():
    _init()
    a = sprites.cricket_surface(C.BLUE_ELECTRIC, 1.0, 0.4, 0.0, None)
    b = sprites.cricket_surface(C.PINK_HOT, 1.0, 0.4, 0.0, None)
    assert a is not b


def test_tiny_animation_steps_reuse_the_same_cricket():
    """Hub xoay con Dế bằng sin() nên mỗi khung một góc khác nhau. Làm tròn góc để
    cache không phình vô hạn — 2 độ thì mắt không thấy."""
    _init()
    a = sprites.cricket_surface(C.GREEN_LIME, 1.0, 0.5, 10.0, None)
    b = sprites.cricket_surface(C.GREEN_LIME, 1.0, 0.5, 10.9, None)
    assert a is b


def test_a_clearly_different_angle_is_a_different_cricket():
    _init()
    a = sprites.cricket_surface(C.GREEN_LIME, 1.0, 0.5, 10.0, None)
    b = sprites.cricket_surface(C.GREEN_LIME, 1.0, 0.5, 40.0, None)
    assert a is not b


def test_draw_cricket_still_puts_it_where_asked():
    _init()
    screen = pygame.display.set_mode((300, 300))
    screen.fill((0, 0, 0))
    sprites.draw_cricket(screen, 150, 150, C.PINK_HOT, 1.0, 0.4, 0)
    assert screen.get_at((150, 150))[:3] != (0, 0, 0), "không vẽ gì ở chỗ được yêu cầu"
