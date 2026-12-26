#!/bin/sh
# SPDX-License-Identifier: MIT
#
# Installs Megabyte on a Mac with an M1 or M2 chip, next to macOS:
#
#   curl -fL https://github.com/jgm240/megabyte-mac-installer/releases/latest/download/install | sh
#
# A modified copy of the Asahi Linux installer; the Asahi Linux project did not
# make it and does not support it. EXPERT=1 in front of "sh" asks about the
# expert mode. Nothing is sent to anybody.

# Truncation guard
if true; then
    set -e

    if [ ! -e /System ]; then
        echo "You appear to be running this script from Linux or another non-macOS system."
        echo "Megabyte can only be installed from macOS (or recoveryOS)."
        exit 1
    fi

    export LC_ALL=en_US.UTF-8
    export LANG=en_US.UTF-8
    export PATH="/usr/bin:/bin:/usr/sbin:/sbin:$PATH"

    if ! curl --no-progress-meter file:/// >/dev/null 2>&1; then
        echo "Your version of cURL is too old. This usually means your macOS is very out"
        echo "of date. Installing Megabyte requires at least macOS version 13.5."
        exit 1
    fi

    BASE="${MEGABYTE_INSTALLER_BASE:-https://github.com/jgm240/megabyte-mac-installer/releases/latest/download}"
    export VERSION_FLAG="$BASE/latest"
    export INSTALLER_BASE="$BASE"
    export INSTALLER_DATA="$BASE/installer_data.json"
    export REPO_BASE="https://github.com/jgm240/kilobyte/releases/download"

    export DISTRO="Megabyte"
    export DISTRO_DOCS="https://github.com/jgm240/kilobyte/blob/megabyte/docs/apple-silicon.md"

    TMP="$(mktemp -d /tmp/megabyte-install.XXXXXX)"

    echo
    echo "Bootstrapping installer:"

    cd "$TMP"

    echo "  Checking version..."

    PKG_VER="$(curl --no-progress-meter --fail -L "$VERSION_FLAG")"
    case "$PKG_VER" in
        "" | *[!A-Za-z0-9._-]*) echo "  The installer could not be found. Please try again later."; exit 1 ;;
    esac
    echo "  Version: $PKG_VER"

    PKG="installer-$PKG_VER.tar.gz"

    echo "  Downloading..."

    curl --no-progress-meter --fail -L -o "$PKG" "$INSTALLER_BASE/$PKG"
    curl --no-progress-meter --fail -L -o "$PKG.sha256" "$INSTALLER_BASE/$PKG.sha256"
    curl --no-progress-meter --fail -L -o installer_data.json "$INSTALLER_DATA"

    echo "  Checking the download..."

    if [ "$(shasum -a 256 "$PKG" | cut -d ' ' -f 1)" != "$(cut -d ' ' -f 1 "$PKG.sha256")" ]; then
        echo "  The download is damaged. Please try again."
        exit 1
    fi

    echo "  Extracting..."

    tar xf "$PKG"

    echo "  Initializing..."
    echo

    if [ "$USER" != "root" ]; then
        echo "The installer needs to run as root."
        echo "Please enter your sudo password if prompted."
        exec caffeinate -dis sudo -E ./install.sh "$@"
    else
        exec caffeinate -dis ./install.sh "$@"
    fi
fi
