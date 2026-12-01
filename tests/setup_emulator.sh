#!/bin/sh
# Dependencies are built outside the firmware checkout.
set -eu

deps=${LAB404_DEPS:-"$HOME/lab404-deps"}
lab404_revision=76d14db59643cbb66ae07b079cd4ee7e7cdf5eee
dm404_revision=cbccf0d04b71adf38607ded77507219f319b250f
daisy_revision=2c72eaf9eac5fc0dca1919d65d606da907832618

checkout() {
    directory=$1
    upstream=$2
    revision=$3
    if [ ! -d "$directory/.git" ]; then
        git init -q "$directory"
        git -C "$directory" remote add origin "$upstream"
        git -C "$directory" fetch --depth 1 origin "$revision"
        git -C "$directory" checkout --detach "$revision"
    fi
    if [ "$(git -C "$directory" rev-parse HEAD)" != "$revision" ]; then
        echo "Expected $directory at $revision. Use a separate LAB404_DEPS directory." >&2
        exit 1
    fi
}

mkdir -p "$deps"
export LAB404_DEPS="$deps"
checkout "$deps/404Lab" https://github.com/jjjadeRRR/404Lab.git "$lab404_revision"
checkout "$deps/dm-404" https://github.com/nickpetty/dm-404.git "$dm404_revision"

# The upstream setup script downloads QEMU into this directory.
mkdir -p "$deps/dm-404/third_party"
checkout "$deps/dm-404/third_party/DaisySP" https://github.com/electro-smith/DaisySP.git "$daisy_revision"
sh "$deps/404Lab/tools/setup_dm404.sh"
