"""Build the Grains response candidate from the exact upstream 2.66 APP1."""

import argparse
from hashlib import sha256
import importlib.util
import os
from pathlib import Path
import struct
import subprocess
from tempfile import TemporaryDirectory

RELEASE_SHA256 = "9ed06aad214b71c1707f9528d10046a64ec946f0324499322b029c6419daecc8"
RUNTIME = 0x83FD0000
SOURCE = Path(__file__).resolve().parent / "grains_response"
HOOKS = (
    (0x83836AFE, "01998a40", "grains_input", False),
    (0x83836D38, "d6f87002", "grains_page", False),
    (0x83837452, "dff88c17", "density_display", False),
    (0x8383618E, "d2f89800", "grains_pad_route", False),
    (0x83831B9A, "01f07f06", "pos_glide", False),
    (0x83832078, "fef736fa", "render_grains", True),
    (0x83830654, "0e93179b", "voice_interval", False),
    (0x8383071E, "b8ee411a", "density_gain", False),
    (0x83830AA0, "82ee060a", "voice_spawn", False),
    (0x83830BC0, "80ee010a", "voice_phase", False),
    (0x83830CA8, "9bed040a", "voice_gain", False),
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
        raise ValueError("Expected the exact IrakliyMOD 2.66 beta APP1 image.")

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


def make_overlay(base, candidate):
    records = []
    start = None
    for offset, (original, updated) in enumerate(zip(base, candidate)):
        if original != updated and start is None:
            start = offset
        elif original == updated and start is not None:
            records.append((start, candidate[start:offset]))
            start = None
    start = len(base) if start is None else start
    if start < len(candidate):
        records.append((start, candidate[start:]))
    header = struct.pack("<8sIII", b"IMODPAT1", len(base), len(candidate), len(records))
    return header + b"".join(
        struct.pack("<II", offset, len(data)) + data for offset, data in records
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path, help="IrakliyMOD 2.66 beta APP1")
    parser.add_argument("output", type=Path, help="Path for the candidate APP1 or browser overlay")
    parser.add_argument(
        "--imodpatch", action="store_true", help="Write the browser overlay instead of the APP1 image."
    )
    args = parser.parse_args()
    try:
        image = args.input.read_bytes()
        candidate = make_grains_response(image)
        with args.output.open("xb") as output:
            output.write(make_overlay(image, candidate) if args.imodpatch else candidate)
    except (KeyError, OSError, ValueError, ImportError, subprocess.CalledProcessError) as error:
        parser.exit(1, f"{error}\n")

    print(f"APP1 SHA-256 {sha256(candidate).hexdigest()}")


if __name__ == "__main__":
    main()
