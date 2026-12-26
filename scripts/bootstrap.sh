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
    export DISTRO_DOCS="https://github.com/jgm240/megabyte-mac-installer#installing"

    # A connection that loses things on the way is tried again. If the name is not
    # found, with GitHub's own addresses (as in src/network.py): the certificate
    # is still checked against the name.
    fetch() {
        try=0 known=""
        while :; do
            # shellcheck disable=SC2086
            if curl --no-progress-meter --fail -L --connect-timeout 12 --speed-limit 1 --speed-time 30 $known "$@"; then
                return 0
            else
                rc=$?
            fi
            try=$((try + 1)) known=""
            case $rc in
                22) return $rc ;;                            # it answered: not there
                56) [ $try -lt 4 ] || return $rc ;;          # (some versions say so)
                6) known="--resolve github.com:443:140.82.121.4,140.82.121.3,140.82.112.4,140.82.113.3
                          --resolve release-assets.githubusercontent.com:443:185.199.108.133,185.199.109.133,185.199.110.133,185.199.111.133" ;;
            esac
            if [ $try -ge 20 ]; then
                echo "  There is no connection to GitHub. Please try again later." >&2
                return $rc
            fi
            echo "  Trying again..." >&2
            sleep "${MEGABYTE_PAUSE:-2}"
        done
    }

    TMP="$(mktemp -d /tmp/megabyte-install.XXXXXX)"

    echo
    echo "Bootstrapping installer:"

    cd "$TMP"

    echo "  Checking version..."

    PKG_VER="$(fetch "$VERSION_FLAG")"
    case "$PKG_VER" in
        "" | *[!A-Za-z0-9._-]*) echo "  The installer could not be found. Please try again later."; exit 1 ;;
    esac
    echo "  Version: $PKG_VER"

    PKG="installer-$PKG_VER.tar.gz"

    echo "  Downloading..."

    fetch -o "$PKG" "$INSTALLER_BASE/$PKG"
    fetch -o "$PKG.sha256" "$INSTALLER_BASE/$PKG.sha256"
    fetch -o installer_data.json "$INSTALLER_DATA"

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
