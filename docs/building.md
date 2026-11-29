# Building

For development, run directly from the checkout using the [installation instructions](../README.md#installation). A build is only needed for a standalone executable or AppImage.

## Standalone executable

On Linux, install the runtime dependencies, Python's `venv` and `pip` tools, and `binutils` from your distribution. Include the PyGObject Cairo bridge (`python3-gi-cairo` on Debian/Ubuntu or `python-cairo` on Arch). Debian/Ubuntu also need `python3-venv`.

From the checkout root:

```sh
python3 -m venv --system-site-packages .venv-build
.venv-build/bin/python -m pip install -r requirements-build.txt
PYTHON=.venv-build/bin/python ./build.sh
```

`./setup.sh --with-build` installs the runtime dependencies and PyInstaller into
`.venv` instead; then use `PYTHON=.venv/bin/python ./build.sh`.

The output is `dist/libre-vault`, containing Python, GTK, Python dependencies, and application resources. Poppler PDF previews are bundled when its introspection bindings are installed at build time.

```sh
./dist/libre-vault
./dist/libre-vault /path/to/vault
```

The executable can be moved outside the checkout and uses the same settings and storage locations as running from source. PyInstaller extracts the bundle to a temporary directory on startup, which must allow executable files.

For Windows and macOS build environments and output paths, see [Desktop platforms](platforms.md#native-builds-and-checks).

## Linux AppImage

Install `appimagetool` separately, then run:

```sh
PYTHON=.venv-build/bin/python ./build.sh --appimage --appimagetool /path/to/appimagetool
```

If `appimagetool` is on `PATH`, omit `--appimagetool`. The output is `dist/LibreVault-<architecture>.AppImage`. The build does not download packaging tools automatically. AppImage runtimes may need FUSE; supported runtimes also offer `--appimage-extract-and-run` on systems without it.

Build on the oldest Linux distribution you intend to support, using the target CPU architecture. AppImage packaging does not remove the build system's glibc and native-library compatibility requirements. Cross-distribution validation, reproducible builds, and a complete dependency license inventory remain [release work](roadmap.md).

## Releases

The [Release workflow](../.github/workflows/release.yml) runs when a tag such as `v0.1.0` is pushed. It builds a Debian package and an AppImage on Ubuntu 22.04 (x86_64), and a disk image on macOS (arm64). It then signs each file with a detached GPG signature (`.asc`), writes a signed `SHA256SUMS`, and publishes them in a GitHub release with the public key `libre-vault-release-key.asc`. Tags with a suffix, such as `v0.2.0-rc.1`, are published as prereleases.

Add these repository secrets before tagging:

- `GPG_PRIVATE_KEY`: the ASCII-armored secret key, from `gpg --armor --export-secret-keys <fingerprint>`.
- `GPG_PASSPHRASE`: its passphrase. Leave it unset for a key without one.

To test the pipeline without publishing, run the workflow manually from the Actions tab. The signed files are uploaded as a workflow artifact instead of a release. `scripts/sign_release.sh DIR` signs and verifies a directory of files the same way.

GPG signatures let users check downloads, but they are not Apple code signing. The macOS app is not notarized, so Gatekeeper blocks the first launch until the user chooses **Open Anyway** in System Settings → Privacy & Security.

## Verify a build

Always run GUI build checks through the isolated test runner:

```sh
./check.sh --script scripts/check_build.py
./check.sh --script scripts/check_build.py dist/LibreVault-x86_64.AppImage
```

The check copies the artifact outside the checkout, clears `PYTHONPATH`, and exercises GTK startup, editing and saving, YAML aliases, Cairo, math rendering, image loading, and a spawned graph worker. It requires a background Hyprland workspace or private Xvfb display; do not run it on the active desktop.
