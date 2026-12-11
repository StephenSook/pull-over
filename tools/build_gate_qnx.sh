#!/usr/bin/env bash
# Cross-build the Rust gate (gate/) for QNX 8.0 on x86_64.
#
# Run it inside the Linux x86_64 build box that holds the QNX SDP 8.0. Never
# run it in hosted CI (QNX licence 4.2.6). It builds the checkout it sits in:
#
#   tools/build_gate_qnx.sh
#
# Output: gate/target/x86_64-pc-qnx/release/pogate (gitignored). Never commit it.
#
# Pins: rustup-init by version and SHA-256, the nightly by date and rustc commit.
# A missing rustup is installed from static.rust-lang.org after the hash check.
# Environment: QNX_SDP_ENV (default $HOME/qnx800/qnxsdp-env.sh), CARGO_HOME and
# RUSTUP_HOME (rustup's own defaults when unset).
set -euo pipefail

RUSTUP_VERSION=1.29.3
RUSTUP_INIT_SHA256=b1c8cb14e30889e7e2999e6b69e62d9e9b9ffc0f4df8180564d306d9680e6c55
TOOLCHAIN=nightly-2026-12-11
RUSTC_COMMIT=e25a27c333ec51e8c440bb867f8f2995dcca69c3
# Rust's QNX 8.0 x86_64 target. Its target_os is "qnx" (older QNX targets use "nto").
TARGET=x86_64-pc-qnx
SDP_ENV=${QNX_SDP_ENV:-$HOME/qnx800/qnxsdp-env.sh}

ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
CARGO_HOME=${CARGO_HOME:-$HOME/.cargo}
export CARGO_HOME
RUSTUP=$CARGO_HOME/bin/rustup
CARGO=$CARGO_HOME/bin/cargo

die() {
    echo "build_gate_qnx: $*" >&2
    exit 1
}

[ "$(uname -s)" = Linux ] && [ "$(uname -m)" = x86_64 ] || die "run this in the Linux x86_64 build box"
[ -f "$SDP_ENV" ] || die "QNX SDP environment not found at $SDP_ENV (set QNX_SDP_ENV)"

if [ ! -x "$RUSTUP" ]; then
    dl=$(mktemp -d)
    trap 'rm -rf "$dl"' EXIT
    url=https://static.rust-lang.org/rustup/archive/$RUSTUP_VERSION/x86_64-unknown-linux-gnu/rustup-init
    curl --proto '=https' --tlsv1.2 -sSf -o "$dl/rustup-init" "$url"
    curl --proto '=https' --tlsv1.2 -sSf -o "$dl/rustup-init.sha256" "$url.sha256"
    published=$(cut -d ' ' -f 1 "$dl/rustup-init.sha256")
    actual=$(sha256sum "$dl/rustup-init" | cut -d ' ' -f 1)
    [ "$published" = "$RUSTUP_INIT_SHA256" ] || die "published hash $published is not the pinned $RUSTUP_INIT_SHA256"
    [ "$actual" = "$RUSTUP_INIT_SHA256" ] || die "rustup-init hash $actual is not the pinned $RUSTUP_INIT_SHA256"
    chmod +x "$dl/rustup-init"
    "$dl/rustup-init" -y --no-modify-path --profile minimal --default-toolchain none
fi

"$RUSTUP" toolchain install "$TOOLCHAIN" --profile minimal --component rust-src
rustc_info=$("$RUSTUP" run "$TOOLCHAIN" rustc -vV)
commit=$(sed -n 's/^commit-hash: //p' <<<"$rustc_info")
[ "$commit" = "$RUSTC_COMMIT" ] || die "rustc commit $commit is not the pinned $RUSTC_COMMIT"
echo "build_gate_qnx: $(sed -n 1p <<<"$rustc_info")"

# The SDP script reads variables that may be unset.
set +u
# shellcheck source=/dev/null
source "$SDP_ENV" >/dev/null
set -u
command -v qcc >/dev/null || die "qcc is not on PATH after sourcing $SDP_ENV"
command -v ntox86_64-nm >/dev/null || die "ntox86_64-nm is not on PATH after sourcing $SDP_ENV"

cd "$ROOT/gate"
# qcc is the target's default linker; naming it makes a missing SDP fail here.
CARGO_TARGET_X86_64_PC_QNX_LINKER=qcc \
    "$CARGO" "+$TOOLCHAIN" build -Zbuild-std=std,panic_abort --release --target "$TARGET" --locked

bin=$ROOT/gate/target/$TARGET/release/pogate
[ -s "$bin" ] || die "no binary at $bin"

# Check that the QNX ability drop is compiled in, not the host stub.
imports=$(ntox86_64-nm -D --undefined-only "$bin")
[ -n "$imports" ] || die "read no imports from $bin"
grep -q -w procmgr_ability <<<"$imports" || die "$bin does not import procmgr_ability"
grep -q -w procmgr_ability_lookup <<<"$imports" || die "$bin does not import procmgr_ability_lookup"
grep -q -a -F 'QNX ability drop succeeded' "$bin" || die "$bin lacks the QNX ability-drop path"
if grep -q -a -F 'ability drop skipped on this host' "$bin"; then
    die "$bin contains the host stub for the ability drop"
fi

file "$bin"
sha256sum "$bin"
echo "build_gate_qnx: OK"
