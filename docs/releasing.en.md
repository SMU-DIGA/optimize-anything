# Building and publishing CLI binaries

**English** · [简体中文](releasing.md) · [Overview](../README.md) · [CLI guide](guide.md) · [Release workflow](../.github/workflows/release.yml)

This guide is for maintainers who want people to run Optimize Anything without installing Rust. A GitHub Release distributes the CLI. Publishing the project website is independent of packaging the CLI. For installation, first check the [available releases](https://github.com/SMU-DIGA/optimize-anything/releases) for a matching archive. The `latest/download` installer path needs a published stable release with all required assets. You can always [build from source](guide.md).

## Target matrix

The repository's workflow requests the following runners. Check that the runners and tools are available for the target repository before a release.

| Platform | Rust target | Runner configured in this repository |
| --- | --- | --- |
| macOS, Apple Silicon | `aarch64-apple-darwin` | `macos-15` |
| macOS, Intel | `x86_64-apple-darwin` | `macos-15-intel` |
| Linux, x86-64 | `x86_64-unknown-linux-musl` | `ubuntu-24.04` |
| Linux, ARM64 | `aarch64-unknown-linux-musl` | `ubuntu-24.04-arm` |

The Linux job installs `musl-tools` and checks the executable for an ELF interpreter. The macOS builds use system libraries. The workflow does not perform Apple Developer ID signing or notarization. There is no Windows package in this matrix.

Each target produces two assets. The archive contains a single regular executable named `optimize-anything` at its root.

```text
optimize-anything-<target>.tar.gz
optimize-anything-<target>.tar.gz.sha256
```

The publish job adds `install.sh` and `install.sh.sha256` for a total of ten assets across the four platforms. Each checksum file contains the 64-character SHA-256 digest, two spaces and the filename. Checksums can detect a mismatched download. An archive and checksum from the same release share the same source of trust.

## Test a native package without publishing

From a clean checkout, use the native target for the machine running the tests. The following example uses Apple Silicon and workspace version `0.1.0`. Update both values as needed. Local packaging executes the binary to check its version.

```sh
target=aarch64-apple-darwin
version=0.1.0
rustup target add "$target"
cargo build --locked --release -p optimize-cli --bin optimize-anything --target "$target"
./scripts/package-release.sh "$target" "$version"
archive="optimize-anything-$target.tar.gz"
(
  cd artifacts/release
  shasum -a 256 -c "$archive.sha256"
  tar -tzf "$archive"
)
```

On systems with `sha256sum`, use `sha256sum --check "$archive.sha256"` in the same directory. The [packaging script](../scripts/package-release.sh) accepts `TARGET VERSION [OUTPUT_DIR] [BINARY_PATH]`. The version omits the `v` prefix and must match `workspace.package.version` in [Cargo.toml](../Cargo.toml). The defaults are `artifacts/release` and `target/<target>/release/optimize-anything`. Override the binary path only with a build for the specified platform.

Exercise the same download layout as a pinned release in a temporary directory, without uploading anything or changing a user's installation. Continue in the same shell after packaging.

```sh
work=$(mktemp -d)
assets="$work/releases/download/v$version"
mkdir -p "$assets"
cp "artifacts/release/$archive" "artifacts/release/$archive.sha256" "$assets/"
OA_RELEASE_BASE_URL="file://$work/releases" bash scripts/install.sh \
  --version "$version" --prefix "$work/install" --no-shortcut
"$work/install/bin/optimize-anything" --version
"$work/install/bin/optimize-anything" solve examples/production.json \
  --json --output "$work/certificate.json"
"$work/install/bin/optimize-anything" verify "$work/certificate.json" --json
```

The production example should yield objective `9` with the claim `exact_optimal`. The [installer tests](../tests/cli/binary_install_smoke.py) cover checksum failures and existing command names.

## Rehearse and publish

1. Check the intended commit, workspace version and lockfile. Run **Release binaries** manually on the intended branch for a rehearsal. This builds the matrix, runs workspace tests, exercises the installers and terminal, packages the programs and uploads workflow artifacts. The publish job requires a tag push, so a manual rehearsal stops after building.
2. Inspect the artifacts for all four platforms and the release notes you intend to publish. Confirm that the tag and release do not already exist and that the release job may write repository contents.
3. **Only when ready to publish**, tag the reviewed commit with the matching version. The example below publishes version `0.1.0` from the current commit. Replace the version when appropriate.

```sh
git tag v0.1.0
git push origin v0.1.0
```

The tag triggers the build matrix again. Each job checks the tag against the workspace version. All builds must pass before the publish job, which alone requests `contents: write`. It verifies checksums, uploads assets to a draft and publishes that draft. A version containing a hyphen becomes a prerelease. A stable version becomes the latest release.

If a publication stops midway, inspect any draft with the same tag before retrying. The workflow creates a release and does not overwrite existing attachments. Preserve already published versions. After publication, test the installer from the release on clean machines without Rust. Confirm the full command works and that an unrelated existing `oa` command stays intact.
