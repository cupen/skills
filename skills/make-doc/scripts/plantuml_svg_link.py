#!/usr/bin/env python3
"""Emit Markdown reference links for PlantUML server-rendered SVGs."""
import argparse
import pathlib
import zlib

ALPHABET = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz-_"
SERVER = "https://www.plantuml.com/plantuml/svg/"


def encode6(value):
    return ALPHABET[value & 0x3F]


def append3bytes(b1, b2, b3):
    return "".join((
        encode6(b1 >> 2),
        encode6(((b1 & 0x3) << 4) | (b2 >> 4)),
        encode6(((b2 & 0xF) << 2) | (b3 >> 6)),
        encode6(b3),
    ))


def encode(data):
    compressed = zlib.compress(data, 9)[2:-4]
    parts = []
    for i in range(0, len(compressed), 3):
        b1 = compressed[i]
        b2 = compressed[i + 1] if i + 1 < len(compressed) else 0
        b3 = compressed[i + 2] if i + 2 < len(compressed) else 0
        parts.append(append3bytes(b1, b2, b3))
    return "".join(parts)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("sources", nargs="+", type=pathlib.Path)
    parser.add_argument("-e", "--embed", action="store_true", help="also emit image syntax")
    args = parser.parse_args()
    for source in args.sources:
        label = f"{source.stem}-svg"
        if args.embed:
            print(f"![{source.stem}][{label}]\n")
        print(f"[{label}]: {SERVER}{encode(source.read_bytes())}")


if __name__ == "__main__":
    main()
