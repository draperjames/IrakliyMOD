"""Build the faster Grains control and audio response candidate from 2.59 beta."""

import argparse
from hashlib import sha256
import importlib.util
import os
from pathlib import Path
import struct
import subprocess
from tempfile import TemporaryDirectory
from zipfile import BadZipFile, ZipFile

try:
    from .make_grains_pos_direct import RELEASE_MEMBER, RELEASE_SHA256
except ImportError:
    from make_grains_pos_direct import RELEASE_MEMBER, RELEASE_SHA256


RUNTIME = 0x83FD0000
SOURCE = Path(__file__).resolve().parent / "grains_response"
HOOKS = (
    (0x83835AA2, "41f66c22", "grains_input", False),
    (0x83835D52, "d2f87002", "grains_page", False),
    (0x83836476, "dff88817", "density_display", False),
    (0x8383510A, "d8f80010", "grains_pad_route", False),
    (0x83830EA4, "01f07f06", "pos_glide", False),
    (0x838312DC, "fef708f9", "render_grains", True),
    (0x8382F65C, "0e93179b", "voice_interval", False),
    (0x8382F726, "b8ee411a", "density_gain", False),
    (0x8382FAA8, "82ee060a", "voice_spawn", False),
    (0x8382FBC8, "80ee010a", "voice_phase", False),
    (0x8382FCB0, "9bed040a", "voice_gain", False),
)


def wide_thumb_branch(address, target, link):
    distance = (target & ~1) - (address + 4)
    if distance % 2 or not -(1 << 24) <= distance < 1 << 24:
        raise ValueError(f"Thumb branch at 0x{address:x} cannot reach 0x{target:x}.")
    immediate = distance & ((1 << 25) - 1)
    sign = immediate >> 24
    j1 = 1 ^ sign ^ ((immediate >> 23) & 1)
    j2 = 1 ^ sign ^ ((immediate >> 22) & 1)
    first = 0xF000 | (sign << 10) | ((immediate >> 12) & 0x3FF)
    second = (0xD000 if link else 0x9000) | (j1 << 13) | (j2 << 11)
    second |= (immediate >> 1) & 0x7FF
    return struct.pack("<HH", first, second)


def build_payload(directory):
    def arm(tool, *args):
        return subprocess.run(
            [f"arm-none-eabi-{tool}", *args], cwd=directory, check=True,
            stdout=subprocess.PIPE, text=True,
        ).stdout

    target = ("-mthumb", "-mcpu=cortex-m7", "-mfpu=fpv5-d16", "-mfloat-abi=hard")
    arm("gcc", *target, "-mgeneral-regs-only", "-std=c11", "-Os", "-ffreestanding", "-fno-unwind-tables",
        "-fno-asynchronous-unwind-tables", "-fno-stack-protector", "-Wall", "-Wextra",
        "-Werror", "-c", SOURCE / "response.c", "-o", "response.o")
    arm("gcc", *target, "-c", SOURCE / "hooks.S", "-o", "hooks.o")
    arm("ld", "--no-warn-rwx-segments", "-z", "noexecstack", "-T", SOURCE / "payload.ld",
        "-o", "response.elf", "hooks.o", "response.o")
    arm("objcopy", "-O", "binary", "-j", ".payload", "response.elf", "response.bin")
    symbols = {}
    for line in arm("nm", "--defined-only", "response.elf").splitlines():
        address, kind, name = line.split()
        if kind == "T":
            symbols[name] = int(address, 16)
    return (directory / "response.bin").read_bytes(), symbols


def make_grains_response(image):
    if sha256(image).hexdigest() != RELEASE_SHA256:
        raise ValueError("Expected the exact IrakliyMOD 2.59 beta APP1 image.")

    deps = Path(os.environ.get("LAB404_DEPS", Path.home() / "lab404-deps")).expanduser()
    image_module = deps / "404Lab" / "lab404" / "image.py"
    if not image_module.is_file():
        raise ValueError(f"404Lab is missing at {image_module}. Run sh tests/setup_emulator.sh.")
    spec = importlib.util.spec_from_file_location("lab404_image", image_module)
    lab404_image = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(lab404_image)

    with TemporaryDirectory(prefix="grains-response-") as directory:
        payload, symbols = build_payload(Path(directory))
    patches = [
        {
            "address": address,
            "before": bytes.fromhex(before),
            "after": wide_thumb_branch(address, symbols[symbol], link),
        }
        for address, before, symbol, link in HOOKS
    ]
    return lab404_image.extend(image, RUNTIME, payload, patches)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path, help="IrakliyMOD 2.59 beta ZIP or its original APP1")
    parser.add_argument("output", type=Path, help="Path for the new emulator candidate APP1")
    args = parser.parse_args()
    try:
        if args.input.suffix.lower() == ".zip":
            with ZipFile(args.input) as release:
                image = release.read(RELEASE_MEMBER)
        else:
            image = args.input.read_bytes()
        candidate = make_grains_response(image)
        with args.output.open("xb") as output:
            output.write(candidate)
    except (BadZipFile, KeyError, OSError, ValueError, ImportError, subprocess.CalledProcessError) as error:
        parser.exit(1, f"{error}\n")

    print(f"{sha256(candidate).hexdigest()}  {args.output}")


if __name__ == "__main__":
    main()
