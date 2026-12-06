from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest

from generate_store_screenshots import (
    SCREENSHOT_FILES,
    SUMMARY_FILE,
    generate_store_screenshots,
    native_platform_available,
)

PROJECT_ROOT = Path(__file__).resolve().parents[1]


def _native_screenshots_possible() -> bool:
    """Native Plattform vorhanden und keine fremde offscreen-QApplication aktiv."""
    if not native_platform_available():
        return False
    from PySide6 import QtWidgets

    app = QtWidgets.QApplication.instance()
    return app is None or app.platformName() != "offscreen"


def test_generate_store_screenshots_creates_expected_pngs_and_summary() -> None:
    if not _native_screenshots_possible():
        pytest.skip("Store-Screenshots brauchen die native Qt-Plattform (kein Display "
                    "oder eine offscreen-QApplication aus einem frueheren Test).")
    with tempfile.TemporaryDirectory(prefix="litzentrum-store-shots-test-") as tmp_dir:
        output_dir = Path(tmp_dir)
        targets = generate_store_screenshots(output_dir)

        expected = {output_dir / name for name in SCREENSHOT_FILES.values()}
        assert set(targets) == expected

        for target in targets:
            data = target.read_bytes()
            assert data.startswith(b"\x89PNG\r\n\x1a\n")
            assert len(data) > 4096

        summary = json.loads((output_dir / SUMMARY_FILE).read_text(encoding="utf-8"))
        assert [entry["name"] for entry in summary["files"]] == list(SCREENSHOT_FILES.values())


# --- Tofu-Regression (Welle-1 U2) ------------------------------------------
# Root-Cause: QT_QPA_PLATFORM=offscreen + widget.grab() rendert auf diesem
# System keine echten Glyphen (.notdef-Kaestchen = Tofu). Die erzeugten
# Store-Screenshots bestanden dadurch komplett aus leeren Kaestchen.
# Fix: native Plattform + Qt.WA_DontShowOnScreen. Diese Tests sichern dagegen.

def _generator_source() -> str:
    generator = Path(__file__).resolve().parents[1] / "generate_store_screenshots.py"
    return generator.read_text(encoding="utf-8")


def test_generator_uses_native_platform_not_offscreen() -> None:
    """Der Generator darf die offscreen-Plattform nicht erzwingen."""
    import re

    source = _generator_source()
    assert "WA_DontShowOnScreen" in source, (
        "Fix fehlt: Das Fenster muss ueber WA_DontShowOnScreen unsichtbar "
        "gehalten werden statt ueber die offscreen-Plattform."
    )
    forces_offscreen = re.search(
        r"""environ(?:\.setdefault\(|\[)\s*["']QT_QPA_PLATFORM["']\s*[,\]]\s*=?\s*["']offscreen["']""",
        source,
    )
    assert not forces_offscreen, (
        "Generator setzt QT_QPA_PLATFORM auf offscreen -- die Screenshots "
        "wuerden Tofu (Kaestchen statt Text) enthalten."
    )


def test_generator_guards_against_offscreen_at_runtime() -> None:
    """Auch zur Laufzeit muss offscreen erkannt und abgelehnt werden."""
    source = _generator_source()
    assert 'platform_name == "offscreen"' in source, (
        "Laufzeit-Guard fehlt: Laeuft Qt doch unter offscreen, muss der "
        "Generator abbrechen statt unbrauchbare Bilder zu schreiben."
    )


def test_status_message_hides_overlapping_label() -> None:
    """Die Statuszeile darf sich nicht mit dem Projekt-Label ueberlagern."""
    source = _generator_source()
    assert "_show_status_message" in source, (
        "Ohne _show_status_message zeichnen Statusbotschaft und Projekt-Label "
        "uebereinander -- im Screenshot entsteht unlesbarer Textsalat."
    )
    # showMessage darf nur an genau einer Stelle stehen: in der Hilfsfunktion
    # selbst. Jeder weitere Aufruf umgeht das Ausblenden des Projekt-Labels.
    assert source.count("().showMessage(") == 1, (
        "showMessage() wird ausserhalb von _show_status_message() aufgerufen; "
        "dort fehlt das Ausblenden des Projekt-Labels, wodurch sich Botschaft "
        "und Label im Screenshot ueberlagern."
    )


# --- Import-Seiteneffekt / Headless-Abbruch ---------------------------------
# Der Generator loeschte QT_QPA_PLATFORM=offscreen frueher schon beim Import.
# pytest importiert alle Testmodule waehrend der Collection; danach lief jeder
# Qt-Test der Sitzung ohne offscreen und Qt beendete auf einem Rechner ohne
# Display den gesamten pytest-Prozess per abort().

def _run_python(code: str, env: dict[str, str], *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, "-c", code, *args],
        cwd=PROJECT_ROOT,
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )


def test_importing_generator_keeps_qt_platform_environment() -> None:
    env = dict(os.environ, QT_QPA_PLATFORM="offscreen")
    result = _run_python(
        "import os, generate_store_screenshots; print(os.environ.get('QT_QPA_PLATFORM'))",
        env,
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip().splitlines()[-1] == "offscreen"


@pytest.mark.skipif(
    sys.platform in ("win32", "darwin"),
    reason="Windows und macOS haben immer eine native Qt-Plattform.",
)
def test_generator_without_display_raises_instead_of_aborting(tmp_path: Path) -> None:
    env = {k: v for k, v in os.environ.items() if k not in ("DISPLAY", "WAYLAND_DISPLAY")}
    env["QT_QPA_PLATFORM"] = "offscreen"
    result = _run_python(
        "import sys\n"
        "from pathlib import Path\n"
        "from generate_store_screenshots import generate_store_screenshots\n"
        "try:\n"
        "    generate_store_screenshots(Path(sys.argv[1]))\n"
        "except RuntimeError as exc:\n"
        "    print('RuntimeError', exc)\n"
        "    sys.exit(3)\n",
        env,
        str(tmp_path),
    )
    assert result.returncode == 3, (result.returncode, result.stderr[-500:])
    assert "Display-Server" in result.stdout
