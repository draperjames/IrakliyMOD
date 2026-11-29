"""Emulator, firmware, and synthetic media for the firmware integration tests."""

import hashlib
import math
import os
import struct
import subprocess
import sys
import wave
from contextlib import contextmanager
from pathlib import Path
from zipfile import ZipFile

import pytest


ROOT = Path(__file__).resolve().parents[1]
RELEASE = ROOT / "downloads/IrakliyMOD_2_59_beta.zip"
RELEASE_SHA256 = "ffe09392ebe5eb0e69b489cfa0d2ae9ab1663b5a56992563ab23109044a24c05"


def pytest_addoption(parser):
    parser.addoption(
        "--app1",
        type=Path,
        default=None,
        help="Path to a local IrakliyMOD APP1 image. Defaults to the checked-in 2.59 beta ZIP.",
    )


@pytest.fixture(scope="session")
def emulator_api():
    deps = Path(os.environ.get("LAB404_DEPS", Path.home() / "lab404-deps")).expanduser()
    harness = deps / "404Lab"
    if not (harness / "lab404/emulator.py").is_file():
        pytest.fail(f"404Lab is missing at {harness}. Run sh tests/setup_emulator.sh.", pytrace=False)
    sys.path.insert(0, str(harness))
    from lab404 import emulator

    for name, path in (
        ("patched QEMU", emulator.DEFAULT_QEMU),
        ("blank internal drive", emulator.BLANK_DRIVE),
        ("fatimg", emulator.find_fatimg()),
    ):
        if not path or not Path(path).is_file():
            pytest.fail(f"Missing {name} ({path}). Run sh tests/setup_emulator.sh.", pytrace=False)
    return emulator


@pytest.fixture(scope="session")
def firmware(pytestconfig):
    candidate = pytestconfig.getoption("--app1")
    if candidate is not None:
        return candidate.read_bytes()
    with ZipFile(RELEASE) as release:
        image = release.read("IrakliyMOD_2.59_beta/SP404MKII_APP1.bin")
    assert hashlib.sha256(image).hexdigest() == RELEASE_SHA256
    return image


def write_tone(path, frequency, modulation):
    """Use a shaped, harmonic tone so filters and sample windows have audio to change."""
    rate = 48000
    pcm = bytearray()
    for n in range(rate * 2):
        time = n / rate
        phase = math.tau * time
        envelope = 0.55 + 0.35 * math.sin(phase * modulation)
        sample = int(13000 * envelope * (
            math.sin(phase * frequency) + 0.3 * math.sin(phase * (3 * frequency))
        ))
        pcm.extend(struct.pack("<hh", sample, sample))
    with wave.open(str(path), "wb") as wav:
        wav.setparams((2, 2, rate, 0, "NONE", "not compressed"))
        wav.writeframes(pcm)


@pytest.fixture(scope="session")
def sd_card(emulator_api, tmp_path_factory):
    directory = tmp_path_factory.mktemp("sp404-media")
    image = directory / "card.img"
    fatimg = str(emulator_api.find_fatimg())

    def fat(*args):
        subprocess.run([fatimg, *map(str, args)], check=True, capture_output=True)

    fat("create", image, 128, "fat32", "part", "PYTEST", "IMPORT", "EXPORT", "FM6")
    for name, frequency, modulation in (("TONE01.WAV", 220, 3), ("TONE02.WAV", 523, 7)):
        sample = directory / name
        write_tone(sample, frequency, modulation)
        fat("add", image, sample, "/IMPORT")
    with ZipFile(RELEASE) as release:
        for name in release.namelist():
            if name.endswith(".SYX"):
                bank = directory / Path(name).name
                bank.write_bytes(release.read(name))
                fat("add", image, bank, "/FM6")
    return image


@pytest.fixture
def boot_unit(emulator_api, firmware, sd_card, tmp_path):
    """Boot the exact test image, using temporary overlays for both drives."""
    @contextmanager
    def boot(audio_sink=None, *, image=None, media=None, emulator_type=None):
        app1 = firmware if image is None else image
        card = sd_card if media is None else media
        emulator = emulator_api.Emulator if emulator_type is None else emulator_type
        with emulator(app1, sd_card=card, audio_sink=audio_sink) as unit:
            if not unit.wait_for_main(timeout=45, quiet=0.8):
                unit.save_screen(tmp_path / "boot-failed.png")
                pytest.fail(f"Firmware did not boot to the Main screen. QEMU: {unit.output_tail(1500)}")
            try:
                yield unit
            except (Exception, pytest.fail.Exception):
                unit.save_screen(tmp_path / "failure.png")
                (tmp_path / "qemu.log").write_text(unit.output_tail(8000), encoding="utf-8")
                raise

    return boot
