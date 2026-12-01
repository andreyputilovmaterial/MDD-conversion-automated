#!/usr/bin/env bash
# POSIX (macOS / Linux) counterpart of build.bat.

set -u

fail() {
    echo "ERROR: Failure" >&2
    exit 1
}

BUNDLE_NAME="mdmautoconversion_bundle.py"

echo "Clear up dist/..."
rm -rf dist
mkdir -p dist

echo "-"
echo "-"
echo "Produce distributable .py bundle - calling pinliner (with --main entry point)..."
python3 src_dev_build/lib/pinliner/pinliner/pinliner.py src -o "dist/$BUNDLE_NAME" --main src.launcher --main-attr main || fail
echo "Done"

echo "-"
echo "-"
echo "Bring LICENSE, README.md and requirements.txt to dist..."
cp LICENSE dist/LICENSE
cp README.md dist/README.md
cp requirements.txt dist/requirements.txt
echo "Done"

echo "-"
echo "-"
echo "Verify the bundle: run --program done..."
python3 "dist/$BUNDLE_NAME" --program done || fail
echo "Done"

echo "-"
echo "-"
echo "All done, the end"
