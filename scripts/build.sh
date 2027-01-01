#!/bin/bash
set -euo pipefail
export GIT_TERMINAL_PROMPT=0 GIT_LFS_SKIP_SMUDGE=1 HOMEBREW_NO_AUTO_UPDATE=1 HOMEBREW_NO_ANALYTICS=1
work="$1"
cd "$work"
phase() { printf '%s\n' "$1" > "$work/phase"; }
phase tools
xcodebuild -version
if ! python3 -c 'import tomllib'; then
  for p in python3.14 python3.13 python3.12 python3.11; do
    if command -v "$p"; then
      mkdir -p bin
      ln -s "$(command -v "$p")" bin/python3
      export PATH="$work/bin:$PATH"
      break
    fi
  done
fi
python3 -c 'import tomllib'
for t in cmake ninja unifdef; do
  command -v "$t" || brew install "$t"
  command -v "$t"
done
phase sources
get_source() {
  git init -q "$1"
  git -C "$1" remote add origin "https://github.com/yym108/$2.git"
  git -C "$1" fetch --depth=1 --no-tags origin "$3"
  git -C "$1" checkout -q --detach "$3"
  test "$(git -C "$1" rev-parse HEAD)" = "$3"
}
get_source UniXNU UniXNU bc3205393ccc6815a19c00a9d4c866a9aa9d5114
get_source UniXNU-uke UniXNU-muyu 83e837f353f249105f61619ca2f64ceee3ff79dd
cd UniXNU
python3 - <<'PY'
import re,tomllib,pathlib
for p in ('feeds.toml','../UniXNU-uke/feeds.toml'):
    for s in tomllib.loads(pathlib.Path(p).read_text())['source']:
        if s.get('git') and not re.fullmatch('[0-9a-f]{40}',s.get('commit','')):
            raise SystemExit('unpinned dependency '+s['name'])
PY
phase dependencies
./unixnu fetch xnu libplatform libdispatch AvailabilityVersions libpthread corecrypto-2023 IOStorageFamily -D ../UniXNU-uke
./unixnu defconfig bootstrap_defconfig -D ../UniXNU-uke
./unixnu tree -D ../UniXNU-uke
x=(out/feeds/xnu-*)
test "${#x[@]}" = 1
a=ac9718fb1af618d5ce8678d0dc6e8a58f252216f
b=aca3beaa3dfbd42498b42c5e5ce20a938e6554e5
test "$(git -C "$x" rev-parse HEAD)" = "$a"
git -C "$x" fetch --depth=1 --no-tags origin "$b"
git -C "$x" tag -f xnu-12377.121.6 "$a"
git -C "$x" tag -f xnu-8796.101.5 "$b"
phase compile
export GIT_ALLOW_PROTOCOL=file
./unixnu build kernel --skip-prelink -D ../UniXNU-uke
out=$(./unixnu status --json -D ../UniXNU-uke | python3 -c 'import json,sys; print(json.load(sys.stdin)["output"])')
test -s "$out/kernel/kernel.macho"
xcrun lipo -verify_arch arm64 "$out/kernel/kernel.macho"
test ! -L "$out/kernel/kernel.macho"
cp "$out/kernel/kernel.macho" "$work/kernel.macho"
