# IrakliyMOD firmware tests

These pytest tests boot the real APP1 image in DM-404 through 404Lab. The suite defaults to the checked-in 2.59 beta and verifies the associated SHA-256. Pass `--app1 /path/to/SP404MKII_APP1.bin` to exercise another build against the same control contract.

## Linux setup

Install Python 3.10+, Git, curl, a C/C++ toolchain, Ninja, pkg-config, GLib, Pixman, zstd, and xz. On Ubuntu 24.04 those dependencies come from the following packages.

```sh
sudo apt-get update
sudo apt-get install build-essential ca-certificates curl git libglib2.0-dev libpixman-1-dev \
  libzstd-dev ninja-build pkg-config python3 python3-venv xz-utils
```

From the repository root, build the emulator and run the tests.

```sh
sh tests/setup_emulator.sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r tests/requirements.txt
python -m pytest tests -v
```

The setup script checks out pinned versions of 404Lab, DM-404, and the DaisySP audio backend under `~/lab404-deps`. Set `LAB404_DEPS` to use a different directory for both setup and pytest. The full suite was exercised on Linux. On macOS with Docker Desktop, start a Linux shell with separate emulator dependencies and run the setup commands inside it.

```sh
mkdir -p "$HOME/irakliymod-linux-deps"
docker run --rm -it -v "$PWD:/work" -v "$HOME/irakliymod-linux-deps:/deps" \
  -w /work -e LAB404_DEPS=/deps ubuntu:24.04 bash
```

The container runs as root, so omit `sudo`. Use `python3 -m venv /deps/venv` and `. /deps/venv/bin/activate` to keep that environment with the Linux dependencies.

```sh
python -m pytest tests -v -k 'grains or wander'
python -m pytest tests -v --app1 /path/to/SP404MKII_APP1.bin
```

## Tests

The matrix exercises 72 page instances and 307 control assignments across 14 feature groups. Both Isolator LFO pages exercise FX MOD. The audio regression covers FM6 LEVEL independently of the display.

- The matrix in [pages.py](pages.py) gives each custom screen its actual CTRL 1–3 assignments and modifier layers. A dash means that layer has no setting on that knob.
- The tests use the same panel contacts as the emulator preview. Each control is swept in both directions. Assertions use the relevant OLED value field, ignoring the rest of the screen and normalizing inverse-video selection. This checks the firmware's visible parameter response.
- The suite also measures PCM output to check FM6 LEVEL. It generates its own test samples and SD image, using temporary drive overlays. Physical knob tracking, stock effects sound and real-time performance still require hardware tests.

On failure, pytest leaves the page PNGs, the failed knob readings, and a QEMU log under that case's temporary directory. Set `--basetemp` to choose where pytest keeps these files. The directory must be disposable because pytest clears it at the beginning of a run.
