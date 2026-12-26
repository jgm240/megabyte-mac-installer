# The installer of Megabyte for Macs with Apple's chips

This installs [Megabyte](https://jgm240.github.io/kilobyte/megabyte.html) on a Mac with
an M1 or M2 chip, next to macOS, from the Terminal of macOS and without a USB stick.

> **This is an experiment.** Nobody has tried it on a real Mac yet. Do not use it on a
> Mac you need, and have a backup of everything on it.

It is a modified copy of the [Asahi Linux installer](https://github.com/AsahiLinux/asahi-installer).
**The Asahi Linux project did not make this version, does not endorse it and does not
support it.** Please report problems [here](https://github.com/jgm240/megabyte-mac-installer/issues),
not to them. If you want Asahi Linux, go to [asahilinux.org](https://asahilinux.org/).

## Installing

You need a Mac with an M1 or M2 chip that you can do without, macOS 13.5 or newer, a full
backup, an internet connection, and at least 12 GB to spare on the disk (more is better).
In macOS, open Terminal and run:

```
curl -fL https://github.com/jgm240/megabyte-mac-installer/releases/latest/download/install | sh
```

It asks how much room Megabyte gets, makes macOS smaller, and puts Megabyte next to it. At
the end it explains how to finish in the Mac's start-up options: read that to the end. The
first start asks for the keyboard, your name and a password.

To choose between macOS and Megabyte, hold the power button while the Mac is off until the
start-up options appear.

**Never change the Mac's other partitions**, not with Disk Utility and not with another
program. If one of them is damaged, the whole Mac has to be restored from another computer,
and everything on it is gone. To remove Megabyte, follow Asahi Linux's
[partitioning cheatsheet](https://asahilinux.org/docs/sw/partitioning-cheatsheet/), with care.

Macs with an M3 or a later chip are not supported yet.

## What is different here


* It offers Megabyte (`data/installer_data.json`), with its name and its icon.
* It can load from GitHub's releases: those redirect to signed addresses that expire
  (`src/urlcache.py`).
* Macs with an M3 are refused: Megabyte does not support them yet.
* It never sends a report about the installation to anybody.
* A progress bar shows how much is copied, how fast, and how long it will still take
  (`Progress` in `src/util.py`). A connection that breaks off in the middle is noticed.
* A lost internet connection does not end the installation: it waits for up to ten minutes
  (`src/network.py`). If GitHub's name is not found, it uses GitHub's own addresses; the
  certificate is checked all the same.
* The start script checks the checksum of what it loaded, and works in a new folder.
* `tests/` runs the installer's own code with a pretended GitHub and a pretended disk:
  `python3 tests/test_installer.py`.

A tag `mb-v*` builds it on GitHub and puts it on a release (`.github/workflows/build.yml`).
The image it installs is built in [Kilobyte's repository](https://github.com/jgm240/kilobyte)
(`./build.sh --megabyte --apple`).

What follows is the original description.

---

# Asahi Linux installer
The Asahi Linux installer provides a way to install [Asahi Linux](https://asahilinux.org)
on Apple Silicon Macs. These systems have a bespoke [boot process](https://asahilinux.org/docs/platform/introduction/)
that requires special considerations to support [alternative operating systems](https://asahilinux.org/docs/platform/open-os-interop/).
The Asahi Installer takes care of preparing the system for the installation,
downloading an image of the distribution to install and laying it on disk.

This repository provides the installer itself, supporting scripts, and the
`asahi_firmware` Python module (which is also used by [asahi-scripts](https://github.com/AsahiLinux/asahi-scripts)).

## Building
Run `./build.sh`, which will produce an installer tree under `releases/`. By
default this will build m1n1 with chainloading support. You can optionally set
`M1N1_STAGE1` to a prebuilt m1n1 stage 1 binary, and `LOGO` to a logo in icns format.
These are mostly useful for downstream distributions that would like to customize
or brand the installer. By default, the build will fetch required dependencies from
the Internet and cache them under `dl/`. If this isn't desired, place the required
files there before running the build.

The reference installer at https://alx.sh is deployed from the latest tag of this
repo by `.github/workflows/release-prod.yaml`. The dev installer at https://alx.sh/dev
is deployed from the latest push to `main` by `.github/workflows/release-dev.yaml`.

## Bootstrapping and branding
The installer is meant to be executed via a bootstrap script. We provide reference
implementations for [local development](scripts/bootstrap.sh) and for alx.sh
([prod](scripts/bootstrap-prod.sh), [dev](scripts/bootstrap-dev.sh)). Following
our [distribution guidelines](https://asahilinux.org/docs/alt/policy/), downstream
distributions are encouraged to host their own modified copy of these, alongside
their downstream build of the installer and their installation images. Downstreams
will also want to customize the variable definitions at the beginning of the script,
as those will be consumed by the installer and used for its branding. These include:

* `VERSION_FLAG`: a URI pointing to the `latest` file within the installer tree
* `INSTALLER_BASE`: a URL pointing to your installer tree
* `INSTALLER_DATA`: a URI pointing to your installer medatata file (see
  [asahi-installer-data](https://github.com/AsahiLinux/asahi-installer-data) for
  the one we're using for alx.sh)
* `INSTALLER_DATA_ALT`: optionally, a URI pointing to an alternative location for
  your installer metadata file; this can be useful in locations where the
  primary location might be blocked by local network policies
* `REPO_BASE`: a URI pointing to your OS images root (meaning, the parent folder
  of the relative paths referenced inside the metadata file)
* `REPORT`: a URI pointing to the stats server for installation metrics collection
* `REPORT_TAG`: a string used to identify your distribution for metrics collection

## License
Copyright The Asahi Linux Contributors

The Asahi Linux installer is distributed under the MIT license. See LICENSE for the
license text.

This installer vendors [python-asn1](https://github.com/andrivet/python-asn1), which
is distributed under the same license.
