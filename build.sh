#!/bin/bash
set -euo pipefail
export LC_ALL=C.UTF-8 GIT_TERMINAL_PROMPT=0
sudo apt-get -qq update >/dev/null
sudo apt-get install -y -qq clang-18 lld-18 llvm-18 nasm uuid-dev acpica-tools device-tree-compiler python3-yaml >/dev/null
top=$PWD
fetch(){
  echo "source $1 $2"
  git init -q "$3"
  git -C "$3" fetch -q --depth=1 --filter=blob:none "https://github.com/$1.git" "$2"
  test "$(git -C "$3" rev-parse FETCH_HEAD)" = "$2"
  git -C "$3" checkout -q FETCH_HEAD -- "$4" ':(exclude,glob)**/AGENTS.md' ':(exclude,glob)**/*.pem' ':(exclude,glob)**/*.key' ':(exclude,glob)**/*.pfx' ':(exclude,glob)**/*.p12'
}
fetch yym108/uefi-uke ebadfcb97fade460eb3f3aef5bf4e78ef283ee72 u .
fetch TongHuaQWQ/DarwinBoot 80d1695e9b8f8f83d94ecd04b0d702706dd0f0c9 db DarwinBootPkg
fetch yym108/UniXNU bc3205393ccc6815a19c00a9d4c866a9aa9d5114 x package/UniXNUPkg
fetch yym108/UniXNU-muyu 83e837f353f249105f61619ca2f64ceee3ff79dd dev dts
fetch Allenwdk/UniXNU-sm7675-common e5c8d35c32381613e72d37b5dfdc3d65c923b39e soc dts
python3 patch.py
fetch microsoft/mu_basecore cfb93724a06ff86ff5ba971413368a7809ee42a5 core .
sub(){
  h=$(git -C "$1" ls-tree FETCH_HEAD "$2" | awk '$1==160000 {print $3}')
  test -n "$h"
  fetch "$3" "$h" "$1/$2" .
}
sub u Common/Mu microsoft/mu_plus
sub u Common/Mu_OEM_Sample microsoft/mu_oem_sample
sub u Silicium-ACPI Project-Silicium/Silicium-ACPI
sub u Silicon/Silicium/OpensslPkg/Library/OpensslLib/openssl openssl/openssl
sub core BaseTools/Source/C/BrotliCompress/brotli google/brotli
sub core MdeModulePkg/Library/BrotliCustomDecompressLib/brotli google/brotli
sub core MdePkg/Library/BaseFdtLib/libfdt devicetree-org/pylibfdt
sub core MdePkg/Library/MipiSysTLib/mipisyst MIPI-Alliance/public-mipi-sys-t
export WORKSPACE=$top/u EDK_TOOLS_PATH=$top/core/BaseTools CONF_PATH=$top/conf
export PACKAGES_PATH=$top/u:$top/u/Platforms/Xiaomi:$top/x/package:$top/db:$top/core:$top/u/Common/Mu:$top/u/Common/Mu_OEM_Sample:$top/u/Silicon/Qualcomm:$top/u/Silicon/Silicium:$top/u/Silicium-ACPI:$top/u/Silicium-ACPI/Platforms/Xiaomi:$top/u/Silicium-ACPI/Silicon/Qualcomm
export CLANG_BIN=/usr/lib/llvm-18/bin/ PYTHON_COMMAND=python3 SOURCE_DATE_EPOCH=1750000000
export PATH=$EDK_TOOLS_PATH/BinWrappers/PosixLike:$EDK_TOOLS_PATH/Source/C/bin:$CLANG_BIN:$PATH
mkdir -p conf product
for n in target tools_def build_rule; do cp "$EDK_TOOLS_PATH/Conf/$n.template" "conf/$n.txt"; done
git -C core apply "$top/u/Resources/MuPatches/Gic-Spurious.patch"
report(){
  grep -Ei 'error|not found|failed|exception|undefined|No such|cannot|missing|warning.*treated|^ +[[:alnum:]]+\.inf|fatal' "$1" | tail -24 | cut -c1-320 | sed "s|$top/||g" || :
  tail -10 "$1" | cut -c1-220 | sed "s|$top/||g"
  exit 1
}
echo BaseTools
make -C "$EDK_TOOLS_PATH/Source/C" -j4 >base.log 2>&1 || report base.log
echo UEFI
cd u
build -p Platforms/Xiaomi/ukePkg/uke.dsc -a AARCH64 -b DEBUG -t CLANGPDB -n 4 \
 -D FD_BASE=0xa7100000 -D FD_SIZE=0x300000 -D FD_BLOCKS=768 -D ENABLE_SECUREBOOT=1 \
 -D DEVICE_MODEL=uke -D MEMORY_PROTECTION=TRUE -D SHIP_MODE=FALSE -D BUILDID_STRING=uke-research >../build.log 2>&1 || report ../build.log
cd ..
fv=u/Build/ukePkg/DEBUG_CLANGPDB/FV
test "$(stat -c %s "$fv/SILICIUM_UEFI.fd")" = 3145728
find "$fv/Ffs" -iname '*DarwinBoot*' | grep -qi DarwinBoot
if find "$fv/Ffs" -iname '*ufs*dxe*' | grep -qi ufs; then exit 1; fi
cp "$fv/SILICIUM_UEFI.fd" product/
clang --target=aarch64-none-elf -c -DFD_BASE=0xa7100000 -DFD_SIZE=0x300000 -DREQUIRES_KERNEL_HEADER=1 u/BootShim/BootShim.S -o shim.o
llvm-objcopy -O binary shim.o product/shim.bin
dtc -q -I dts -O dtb -i soc/dts -o product/muyu.dtb dev/dts/muyu.dts
cd product
sha256sum SILICIUM_UEFI.fd shim.bin muyu.dtb > SHA256SUMS
cat SHA256SUMS
