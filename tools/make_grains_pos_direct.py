"""Build the Grains POS direct-response variant of IrakliyMOD 2.59 beta."""

import argparse
import hashlib
from pathlib import Path
from zipfile import BadZipFile, ZipFile


RELEASE_SHA256 = "ffe09392ebe5eb0e69b489cfa0d2ae9ab1663b5a56992563ab23109044a24c05"
DIRECT_SHA256 = "a4d915e411a99679c2df7d9b301c3aeb31e46d6b82a8be505fc0625f47514a13"
RELEASE_MEMBER = "IrakliyMOD_2.59_beta/SP404MKII_APP1.bin"
OFFSET = 0x2FF4E6  # COPY-mapped Thumb code at 0x83835BAA
BEFORE = bytes.fromhex("0368009ad34003f07f03cb1a13f1020ffff638af022b3ff735af")

# Load the packed-parameter shift into r2, then accept immediately when both
# the engine (r6) and the parameter (r9) are zero: Grains POS. For every
# other engine/parameter, accept if unsigned(new - stored + 2) <= 4, the
# same two-step pickup range the original used for 7-bit knob values.
# The original accept/reject destinations remain 0x83835BC4 / 0x83835A2E.
AFTER = bytes.fromhex("009a56ea090308d00368d34003f07f03cb1a0233042b3ff635af")


def make_direct_grains_pos(image):
    if hashlib.sha256(image).hexdigest() != RELEASE_SHA256:
        raise ValueError("Expected the exact IrakliyMOD 2.59 beta APP1 image.")
    end = OFFSET + len(BEFORE)
    if image[OFFSET:end] != BEFORE:
        raise ValueError("The Grains pickup instructions differ from the expected bytes.")
    candidate = image[:OFFSET] + AFTER + image[end:]
    if hashlib.sha256(candidate).hexdigest() != DIRECT_SHA256:
        raise ValueError("The candidate SHA-256 differs from the verified output.")
    return candidate


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path, help="Released IrakliyMOD 2.59 beta ZIP or its APP1 file")
    parser.add_argument("output", type=Path, help="Path for a new APP1 candidate")
    args = parser.parse_args()

    try:
        if args.input.suffix.lower() == ".zip":
            with ZipFile(args.input) as release:
                image = release.read(RELEASE_MEMBER)
        else:
            image = args.input.read_bytes()
        candidate = make_direct_grains_pos(image)
        with args.output.open("xb") as output:
            output.write(candidate)
    except (BadZipFile, KeyError, OSError, ValueError) as error:
        parser.exit(1, f"{error}\n")

    print(f"{DIRECT_SHA256}  {args.output}")


if __name__ == "__main__":
    main()
