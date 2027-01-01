#!/bin/bash
set -euo pipefail
export GIT_TERMINAL_PROMPT=0 GIT_LFS_SKIP_SMUDGE=1 HOMEBREW_NO_AUTO_UPDATE=1 HOMEBREW_NO_ANALYTICS=1
work="$1"
cd "$work"
current=''
finish() { if [[ -n "$current" ]]; then printf 'END %s exit=%s\n' "$current" "$1" >&3; fi; }
phase() { finish 0; current="$1"; printf 'BEGIN %s\n' "$current" >&3; }
exec 3>&1
trap 'finish "$?"' EXIT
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
phase core
get_source() {
  git init -q "$1"
  git -C "$1" remote add origin "https://github.com/yym108/$2.git"
  git -C "$1" fetch --depth=1 --no-tags origin "$3"
  git -C "$1" checkout -q --detach "$3"
  test "$(git -C "$1" rev-parse HEAD)" = "$3"
}
get_source UniXNU UniXNU bc3205393ccc6815a19c00a9d4c866a9aa9d5114
phase board
get_source UniXNU-uke UniXNU-muyu 83e837f353f249105f61619ca2f64ceee3ff79dd
cd UniXNU
phase pins
python3 - <<'PY'
import re,tomllib,pathlib
for p in ('feeds.toml','../UniXNU-uke/feeds.toml'):
    for s in tomllib.loads(pathlib.Path(p).read_text())['source']:
        if s.get('git') and not re.fullmatch('[0-9a-f]{40}',s.get('commit','')):
            raise SystemExit('unpinned dependency '+s['name'])
PY
phase dependencies
./unixnu fetch xnu libplatform libdispatch AvailabilityVersions libpthread corecrypto-2023 IOStorageFamily -D ../UniXNU-uke
phase defconfig
./unixnu defconfig bootstrap_defconfig -D ../UniXNU-uke
phase tree
./unixnu tree -D ../UniXNU-uke
phase headers
x=(out/feeds/xnu-*)
test "${#x[@]}" = 1
a=ac9718fb1af618d5ce8678d0dc6e8a58f252216f
b=aca3beaa3dfbd42498b42c5e5ce20a938e6554e5
test "$(git -C "$x" rev-parse HEAD)" = "$a"
c=2c2f96dc2b9a4408a43d3150ae9c105355ca3daa
git -C "$x" fetch --depth=1 --no-tags origin "$b" "$c"
git -C "$x" tag -f xnu-10063.121.3 "$c"
git -C "$x" tag -f xnu-12377.121.6 "$a"
git -C "$x" tag -f xnu-8796.101.5 "$b"
for pair in xnu-10063.121.3:$c xnu-12377.121.6:$a xnu-8796.101.5:$b; do
  test "$(git -C "$x" rev-parse "${pair%:*}^{commit}")" = "${pair#*:}"
done
phase compile
export GIT_ALLOW_PROTOCOL=file
./unixnu build kernel --skip-prelink -D ../UniXNU-uke
phase status
out=$(./unixnu status --json -D ../UniXNU-uke | python3 -c 'import json,sys; print(json.load(sys.stdin)["output"])')
test -s "$out/kernel/kernel.macho"
phase architecture
xcrun lipo -verify_arch arm64 "$out/kernel/kernel.macho"
test ! -L "$out/kernel/kernel.macho"
cp "$out/kernel/kernel.macho" "$work/kernel.macho"
