"""Hứng Mưa — vòng lặp chính: webcam + MediaPipe Pose (hoặc chuột) hứng giọt mưa.

  python -m neoaisport.huongmua.app            # camera
  python -m neoaisport.huongmua.app --source mouse
"""
from __future__ import annotations

import argparse
import os

import pygame

from neoaisport import config as C
from neoaisport.huongmua.game import RainController
from neoaisport.huongmua.render import RainRenderer
from neoaisport.input.vision import get_source
from neoaisport.storage.db import Leaderboard
from neoaisport.ui.screen import open_window
from neoaisport.ui.sound import SoundManager


def run(source="camera", db_path="neoaisport.db", sound=True):
    pygame.init()
    screen = open_window("Hứng Mưa — NeoAiSport · Dế Foundation")
    clock = pygame.time.Clock()
    lb = Leaderboard(db_path)
    ctrl = RainController(leaderboard=lb)
    src = get_source("pose", source)
    renderer = RainRenderer(screen, source_name=src.name, predarkened=src.predarkened)
    snd = SoundManager(enabled=sound)

    prev_tick, running = None, True
    while running:
        dt = min(clock.tick(C.fps_target()) / 1000.0, 0.05)
        for e in pygame.event.get():
            if e.type == pygame.QUIT:
                running = False
            elif e.type == pygame.KEYDOWN:
                if e.key == pygame.K_ESCAPE:
                    running = False
                elif e.key in (pygame.K_SPACE, pygame.K_w):
                    ctrl.press(0)
                elif e.key in (pygame.K_RETURN, pygame.K_KP_ENTER):
                    ctrl.press(1)
        bg, points = src.read()
        ev = ctrl.update(dt, points)
        for _ in ev.caught:
            snd.play("score")
        if ev.ended:
            snd.play("win")
        if ev.countdown_tick is not None and ev.countdown_tick != prev_tick:
            snd.play("count")
        prev_tick = ev.countdown_tick
        renderer.draw(ctrl, ev, lb, dt, bg=bg, points=points)
        pygame.display.flip()
    src.close()
    lb.close()
    pygame.quit()


def main():
    ap = argparse.ArgumentParser(description="Hứng Mưa — NeoAiSport")
    ap.add_argument("--source", default="camera", choices=["camera", "mouse"])
    ap.add_argument("--db", default=os.environ.get("NEOAISPORT_DB", "neoaisport.db"))
    ap.add_argument("--no-sound", action="store_true")
    args = ap.parse_args()
    run(source=args.source, db_path=args.db, sound=not args.no_sound)


if __name__ == "__main__":
    main()
