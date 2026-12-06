"""Gemeinsame Testkonfiguration."""
from __future__ import annotations

import os
import sys

# Ohne Display-Server (CI-Container, SSH-Sitzung) beendet Qt den gesamten
# pytest-Prozess per abort(), sobald ein Test eine QApplication erzeugt. Dort
# laufen die Qt-Tests deshalb auf der offscreen-Plattform. Windows, macOS und
# Linux mit Display bleiben auf der nativen Plattform, die der
# Store-Screenshot-Test braucht.
if sys.platform not in ("win32", "darwin") and not (
    os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")
):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
