# IrakliyMOD firmware tests

These pytest tests boot the real APP1 image in DM-404 through 404Lab. The suite defaults to the checked-in 2.59 beta and verifies the associated SHA-256. Pass `--app1 /path/to/SP404MKII_APP1.bin` to exercise another build against the same control contract.

## Linux setup

Install Python 3.10+, Git, curl, a C/C++ toolchain, Ninja, pkg-config, GLib, Pixman, zstd, and xz. The Grains response tests also use the Arm GNU toolchain to build the candidate. On Ubuntu 24.04 those dependencies come from the following packages.

```sh
sudo apt-get update
sudo apt-get install --no-install-recommends build-essential ca-certificates curl git \
  libglib2.0-dev libpixman-1-dev libzstd-dev ninja-build pkg-config python3 python3-venv \
  xz-utils gcc-arm-none-eabi binutils-arm-none-eabi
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

## Grains POS direct-response candidate

IrakliyMOD 2.59 beta can wait for CTRL 1 to reach the pad's current POS before it accepts a change. The [candidate builder](../tools/make_grains_pos_direct.py) makes Grains POS follow the first knob movement. The first movement can jump to the physical knob position. In testing, switching pages with the knob settled preserved the stored POS.

Build and test the candidate in DM-404.

```sh
python3 tools/make_grains_pos_direct.py downloads/IrakliyMOD_2_59_beta.zip /tmp/IrakliyMOD-2.59-Grains-POS-direct.bin
python3 -m pytest tests/test_grains_pos_direct.py -v
python3 -m pytest tests/test_custom_controls.py -v \
  --app1 /tmp/IrakliyMOD-2.59-Grains-POS-direct.bin -k 'grains or wander'
```

The builder checks the input and output hashes. The two-image test places CTRL 1 above the held pad's stored POS and moves it farther in the same direction. The release waits for pickup and the candidate applies the movement. The candidate has been exercised in DM-404. Physical control response and installation still need hardware validation.

## Grains control and audio response candidate

The [response builder](../tools/make_grains_response.py) starts from the exact 2.59 beta APP1. It checks the original instructions at each hook and adds a payload outside the release's startup copy and zero ranges. It writes a separate APP1 image.

```sh
python3 tools/make_grains_response.py downloads/IrakliyMOD_2_59_beta.zip /tmp/IrakliyMOD-2.59-Grains-Response.bin
python3 -m pytest tests/test_grains_response.py tests/test_grains_loop.py -vs
python3 -m pytest tests/test_custom_controls.py -v \
  --app1 /tmp/IrakliyMOD-2.59-Grains-Response.bin -k 'grains or wander or keys'
```

POS anchors to the current value when the position page or selected note changes. SPREAD, DENSITY and SIZE anchor when the GRAIN page opens. SHAPE, RANDOM and STEREO anchor when the SHAPE page opens. Motion starts from those values and both mechanical stops remain reachable.

A new note advances the first grain's attack to a 16 ms ramp when its original attack is longer. A move of three steps on POS, SPREAD, SIZE, SHAPE, RANDOM or STEREO, a move to an endpoint, or a manual POS edit during note glide schedules a fresh grain and fades the previous voices over 16 ms. The scheduler coalesces edits during that fade. When all eight slots are occupied, it first fades one slot to make room.

DENSITY interpolates the grain rate across the full 7-bit range, from 2 to 8 starts per grain duration. The gain normalization follows the same rate, and the display shows one decimal place. DENSITY rescales the pending wait to the new interval and lets sounding grains finish.

The tests drive the panel contacts, read the live settings and scheduler, and capture 48 kHz PCM. A sample with 375 Hz in its first half and 1,500 Hz in its second half makes it possible to measure note onset and count how long the old sound persists after a POS move. The GRAIN and SHAPE page tests check first-turn response, spacing within an old density step, and which settings active grains use while a pad is held. Physical latency and processor headroom remain unmeasured.

While MARK is held in Grains, the firmware uses the looper's existing replay marker to keep recorded pad hits on the note path. A live MARK + PAD still selects a source. The loop A/B test records hits for a loaded pad and an empty pad, verifies continued replay during the hold, and checks that replay continues on the newly chosen source.

### Local SD-card build

Build the update file under `downloads/` with the name the SD-card updater expects. See the [project install instructions](../README.md#install) for the 5.52 base requirement and rollback.

```sh
mkdir -p downloads/IrakliyMOD_2_59_Grains_Update_Candidate
python3 tools/make_grains_response.py downloads/IrakliyMOD_2_59_beta.zip \
  downloads/IrakliyMOD_2_59_Grains_Update_Candidate/SP404MKII_APP1.bin
```

The update package built from firmware commit `323bf9e` matched the DM-404-tested image. The owner installed that build on an SP-404MKII and reported that it was working well.
