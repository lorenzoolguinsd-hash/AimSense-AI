"""Procedural zero-asset tactical audio feedback (shot, hit, headshot, reload, anti-spam)."""

from __future__ import annotations

import os
from typing import Dict
import numpy as np
import pygame


class SoundEngine:
    """Synthesizes crisp 16-bit PCM feedback effects in memory via NumPy + pygame.mixer."""

    def __init__(self, enabled: bool = True) -> None:
        self.enabled = enabled
        self._sounds: Dict[str, pygame.mixer.Sound] = {}
        self._ready = False
        self._init_mixer()

    def _init_mixer(self) -> None:
        if os.environ.get("SDL_VIDEODRIVER") == "dummy":
            return
        try:
            if not pygame.mixer.get_init():
                pygame.mixer.init(frequency=44100, size=-16, channels=2, buffer=512)
            info = pygame.mixer.get_init()
            if not info:
                return
            freq, _, channels = info
            self._build_bank(int(freq), int(channels))
            self._ready = True
        except Exception:
            self._ready = False

    def _make_sound(self, wave: np.ndarray, channels: int) -> pygame.mixer.Sound:
        pcm = np.clip(wave * 32767.0, -32767.0, 32767.0).astype(np.int16)
        if channels >= 2:
            pcm = np.repeat(pcm[:, None], channels, axis=1)
        return pygame.mixer.Sound(buffer=pcm.tobytes())

    def _build_bank(self, freq: int, channels: int) -> None:
        rng = np.random.default_rng(7)

        # Light tactical shot (pistol / AR / SMG): crisp snap + short low thump
        t_l = np.linspace(0.0, 0.065, int(freq * 0.065), endpoint=False)
        env_l = np.exp(-t_l * 62.0)
        noise_l = rng.uniform(-1.0, 1.0, len(t_l)) * np.exp(-t_l * 95.0)
        tone_l = np.sin(2.0 * np.pi * (240.0 * np.exp(-t_l * 18.0)) * t_l)
        self._sounds["shot_light"] = self._make_sound(
            (0.45 * noise_l + 0.55 * tone_l) * env_l * 0.28, channels
        )

        # Heavy shot (shotgun / sniper): deeper punch
        t_h = np.linspace(0.0, 0.12, int(freq * 0.12), endpoint=False)
        env_h = np.exp(-t_h * 34.0)
        noise_h = rng.uniform(-1.0, 1.0, len(t_h)) * np.exp(-t_h * 52.0)
        tone_h = np.sin(2.0 * np.pi * (145.0 * np.exp(-t_h * 14.0)) * t_h)
        self._sounds["shot_heavy"] = self._make_sound(
            (0.50 * noise_h + 0.50 * tone_h) * env_h * 0.34, channels
        )

        # Hit tick: clean crisp click
        t_hit = np.linspace(0.0, 0.036, int(freq * 0.036), endpoint=False)
        wave_hit = np.sin(2.0 * np.pi * 1050.0 * t_hit) * np.exp(-t_hit * 115.0) * 0.32
        self._sounds["hit"] = self._make_sound(wave_hit, channels)

        # Headshot dink: bright dual-tone chime
        t_hs = np.linspace(0.0, 0.085, int(freq * 0.085), endpoint=False)
        wave_hs = (
            0.55 * np.sin(2.0 * np.pi * 1560.0 * t_hs)
            + 0.45 * np.sin(2.0 * np.pi * 2340.0 * t_hs)
        ) * np.exp(-t_hs * 48.0) * 0.36
        self._sounds["headshot"] = self._make_sound(wave_hs, channels)

        # Reload mechanical double click
        t_rel = np.linspace(0.0, 0.095, int(freq * 0.095), endpoint=False)
        p1 = np.exp(-((t_rel - 0.012) ** 2) / (2 * 0.004 ** 2))
        p2 = np.exp(-((t_rel - 0.065) ** 2) / (2 * 0.005 ** 2))
        wave_rel = (
            p1 * np.sin(2.0 * np.pi * 620.0 * t_rel)
            + p2 * np.sin(2.0 * np.pi * 840.0 * t_rel)
        ) * 0.25
        self._sounds["reload"] = self._make_sound(wave_rel, channels)

        # Subtle muted blocked-spam click
        t_sp = np.linspace(0.0, 0.032, int(freq * 0.032), endpoint=False)
        wave_sp = np.sin(2.0 * np.pi * 210.0 * t_sp) * np.exp(-t_sp * 130.0) * 0.16
        self._sounds["spam_block"] = self._make_sound(wave_sp, channels)

    def play(self, key: str) -> None:
        if not self.enabled or not self._ready:
            return
        snd = self._sounds.get(key)
        if snd is not None:
            try:
                snd.play()
            except Exception:
                pass
