"""Test chế độ ARM: nhịp vẽ và cờ cửa sổ."""
import pygame

import neoaisport.config as C
from neoaisport.batde.game import CatchController
from neoaisport.batde.render import CatchRenderer
from neoaisport.ui.screen import window_flags


def test_frame_rate_target_is_lower_on_arm():
    """35 chọn theo số đo trên NEO One, không phải đoán: từ 30 lên 35 thì vẽ +15% và
    trễ mỗi khung giảm 4,5ms, đổi lại nhận diện chỉ mất 3,9% (21,7 → 20,8 Hz)."""
    assert C.fps_target(is_arm=True) == 35
    assert C.fps_target(is_arm=True) < C.fps_target(is_arm=False)


def test_frame_rate_target_stays_at_60_off_arm():
    assert C.fps_target(is_arm=False) == C.FPS


def test_frame_rate_target_can_be_overridden():
    assert C.fps_target(is_arm=True, override="45") == 45


def test_window_uses_scaled_double_buffer_on_arm():
    assert window_flags(is_arm=True) == pygame.SCALED | pygame.DOUBLEBUF


def test_window_uses_plain_surface_off_arm():
    assert window_flags(is_arm=False) == 0


def _playing(screen_free_pixel=(5, 300)):
    ctrl = CatchController()
    ctrl.press(0)
    while ctrl.state != ctrl.PLAY:
        ctrl.update(1 / 60)
    ctrl.crickets = []
    return ctrl


def _draw_white_background(predarkened):
    pygame.init()
    screen = pygame.display.set_mode((C.W, C.H))
    bg = pygame.Surface((C.W, C.H))
    bg.fill((255, 255, 255))
    ctrl = _playing()
    rend = CatchRenderer(screen, source_name="test", predarkened=predarkened)
    ev = ctrl.update(1 / 60)
    rend.draw(ctrl, ev, None, 1 / 60, bg=bg, hands=[])
    return screen.get_at((5, 300))


def test_predarkened_background_is_blitted_untouched():
    assert _draw_white_background(predarkened=True)[:3] == (255, 255, 255)


def test_plain_background_still_gets_the_dim_overlay():
    assert _draw_white_background(predarkened=False)[0] < 250
