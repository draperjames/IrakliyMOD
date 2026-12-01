# Grains response tests for IrakliyMOD 2.66

Use the 2.66 beta option on the project site to build the upstream APP1 from
your own Roland 5.52 file. Keep the resulting file outside the repository.

On Ubuntu 24.04, install the emulator and Arm toolchain dependencies.

```sh
sudo apt-get install --no-install-recommends ca-certificates curl git \
  build-essential libglib2.0-dev libpixman-1-dev libzstd-dev ninja-build \
  pkg-config python3 python3-venv xz-utils gcc-arm-none-eabi binutils-arm-none-eabi
sh tests/setup_emulator.sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r tests/requirements.txt
```

Set `LAB404_DEPS` if the 404Lab and DM-404 checkouts are outside
`~/lab404-deps`. On macOS the pinned Linux dependencies can run in an
Ubuntu Docker container.

Run the upstream and candidate comparison.

```sh
python -m pytest tests -v --app1 /path/to/upstream-2.66/SP404MKII_APP1.bin
```

The tests use real APP1 code through the emulated panel and capture 48 kHz PCM.
They cover Grains POS, long-grain onset and position changes, GRAIN and SHAPE
control response, the DENSITY scheduler and display, and selecting a sample
while a Grains loop plays. Physical latency and CPU use require hardware
measurements.

To reproduce the candidate APP1 or the site overlay, use the same upstream
2.66 image and Arm toolchain.

```sh
python tools/make_grains_response.py /path/to/upstream-2.66/SP404MKII_APP1.bin /tmp/SP404MKII_APP1.bin
python tools/make_grains_response.py --imodpatch /path/to/upstream-2.66/SP404MKII_APP1.bin /tmp/IrakliyMOD_2_66_grains.imodpatch
```
