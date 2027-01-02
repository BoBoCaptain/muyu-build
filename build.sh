#!/bin/bash
set -euo pipefail
export LC_ALL=C.UTF-8 GIT_TERMINAL_PROMPT=0
export DEBIAN_FRONTEND=noninteractive
sudo apt-get install -y -qq clang-18 lld-18 llvm-18 nasm uuid-dev acpica-tools device-tree-compiler python3-yaml >/dev/null || { sudo apt-get -qq update >/dev/null; sudo apt-get install -y -qq clang-18 lld-18 llvm-18 nasm uuid-dev acpica-tools device-tree-compiler python3-yaml >/dev/null; }
top=$PWD
fetch(){
  echo "source $1 $2"
  mkdir -p "$3"
  local sel=()
  if [ "$4" != . ]; then sel=(--wildcards "*/$4/*"); fi
  curl --fail --silent --show-error -L --retry 3 --max-time 120 "https://codeload.github.com/$1/tar.gz/$2" | tar xz --strip-components=1 -C "$3" --no-same-owner --exclude='AGENTS.md' --exclude='*.pem' --exclude='*.key' --exclude='*.pfx' --exclude='*.p12' "${sel[@]}"
}
fetch yym108/uefi-uke ebadfcb97fade460eb3f3aef5bf4e78ef283ee72 u .
fetch TongHuaQWQ/DarwinBoot 80d1695e9b8f8f83d94ecd04b0d702706dd0f0c9 db DarwinBootPkg
fetch yym108/UniXNU bc3205393ccc6815a19c00a9d4c866a9aa9d5114 x package/UniXNUPkg
fetch yym108/UniXNU-muyu 83e837f353f249105f61619ca2f64ceee3ff79dd dev dts
fetch Allenwdk/UniXNU-sm7675-common e5c8d35c32381613e72d37b5dfdc3d65c923b39e soc dts
python3 patch.py
fetch microsoft/mu_basecore cfb93724a06ff86ff5ba971413368a7809ee42a5 core .
fetch microsoft/mu_plus b85fb3793c7a7b1991ceff8257912825025866a9 u/Common/Mu .
fetch microsoft/mu_oem_sample 8de23f4ae04866a0f4aa8d009f90d232c9bf42b6 u/Common/Mu_OEM_Sample .
fetch Project-Silicium/Silicium-ACPI 30c0bb1cc98b183ac69a1dd75d22a45375337d9e u/Silicium-ACPI .
fetch openssl/openssl 67b5686b4419b4cb8caa502711c41815f5279751 u/Silicon/Silicium/OpensslPkg/Library/OpensslLib/openssl .
fetch google/brotli e230f474b87134e8c6c85b630084c612057f253e core/BaseTools/Source/C/BrotliCompress/brotli .
fetch google/brotli e230f474b87134e8c6c85b630084c612057f253e core/MdeModulePkg/Library/BrotliCustomDecompressLib/brotli .
fetch devicetree-org/pylibfdt cfff805481bdea27f900c32698171286542b8d3c core/MdePkg/Library/BaseFdtLib/libfdt .
fetch MIPI-Alliance/public-mipi-sys-t 370b5944c046bab043dd8b133727b2135af7747a core/MdePkg/Library/MipiSysTLib/mipisyst .
fetch DMTF/libspdm f55cf6d48ec69b4ac60a63903e9c6a2cb0fd155d core/SecurityPkg/DeviceSecurity/SpdmLib/libspdm include
fetch kkos/oniguruma 4ef89209a239c1aea328cf13c05a2807e5c146d1 core/MdeModulePkg/Universal/RegularExpressionDxe/oniguruma src
export WORKSPACE=$top/u EDK_TOOLS_PATH=$top/core/BaseTools CONF_PATH=$top/conf
export PACKAGES_PATH=$top/u:$top/u/Platforms/Xiaomi:$top/x/package:$top/db:$top/core:$top/u/Common/Mu:$top/u/Common/Mu_OEM_Sample:$top/u/Silicon/Qualcomm:$top/u/Silicon/Silicium:$top/u/Silicium-ACPI:$top/u/Silicium-ACPI/Platforms/Xiaomi:$top/u/Silicium-ACPI/Silicon/Qualcomm
export CLANG_BIN=/usr/lib/llvm-18/bin/ PYTHON_COMMAND=python3 SOURCE_DATE_EPOCH=1750000000
export PATH=$EDK_TOOLS_PATH/BinWrappers/PosixLike:$EDK_TOOLS_PATH/Source/C/bin:$CLANG_BIN:$PATH
mkdir -p conf product
for n in target tools_def build_rule; do cp "$EDK_TOOLS_PATH/Conf/$n.template" "conf/$n.txt"; done
git -C core apply --no-index "$top/u/Resources/MuPatches/Gic-Spurious.patch"
report(){
  grep -Ei 'error|not found|failed|exception|undefined|No such|cannot|missing|warning.*treated|^ +[[:alnum:]]+\.inf|fatal' "$1" | tail -24 | cut -c1-320 | sed "s|$top/||g" || :
  tail -10 "$1" | cut -c1-220 | sed "s|$top/||g"
  exit 1
}
echo BaseTools
make -C "$EDK_TOOLS_PATH/Source/C" -j4 >base.log 2>&1 || report base.log
echo UEFI
cd u
compile_fd(){
build -p Platforms/Xiaomi/ukePkg/uke.dsc -a AARCH64 -b DEBUG -t CLANGPDB -n 4 \
 -D FD_BASE=0xa7100000 -D FD_SIZE=0x300000 -D FD_BLOCKS=768 -D ENABLE_SECUREBOOT=1 \
 -D DEVICE_MODEL=uke -D MEMORY_PROTECTION=TRUE -D SHIP_MODE=FALSE -D BUILDID_STRING=uke-research >../build.log 2>&1 || report ../build.log
}
compile_fd
cd ..
fv=u/Build/ukePkg/DEBUG_CLANGPDB/FV
test "$(stat -c %s "$fv/SILICIUM_UEFI.fd")" = 3145728
find "$fv/Ffs" -iname '*DarwinBoot*' | grep -qi DarwinBoot
if find "$fv/Ffs" -mindepth 1 -maxdepth 1 -printf '%f\n' | grep -Ei 'IortDtDxe|UfsDxe|60FB166A-7362-441E-8CB2-7A59BC5BDDA4|UsbMassStorage|PartitionDxe|SdccDxe|UsbMsdDxe'; then exit 1; fi
cp "$fv/SILICIUM_UEFI.fd" product/
python3 - <<'PY'
from pathlib import Path
import re
rows=set()
for path in Path('u/Build').rglob('*.map'):
    if path.stem.lower() not in ('darwinboot','dxecore','simplefbdxe','sec','prepi'):continue
    for l in path.read_text(errors='ignore').splitlines():
        items=l.split()
        if not items:continue
        if not re.search(r'(?i)darwin|Boot|gBS|gST|gRT|gDS|gImage|Print|GetMap|ReadFile|HandleProtocol|AllocatePool|FreePool|CopyMem|SetMem|ZeroMem|DiagDraw|D02|AdtNode|ParseKernel|ReadKernel|ReadBootVideo|StrCat|StrSize|lzma|decompress|readkernel|readfile|memorymap|locatememoryregion|debugprint|framebuffer|serialportwrite|moduleentry|dxemain|dxeinitial|coremain|simplefb|platforminitialize',l):continue
        words=[w for w in items if re.fullmatch(r'[A-Za-z_][A-Za-z0-9_]{1,90}|[0-9a-fA-F]{1,16}(?::[0-9a-fA-F]{1,16})?',w)]
        if len(words)>=2:rows.add(path.stem+' '+' '.join(words))
Path('product/symbols.txt').write_text('\n'.join(sorted(rows))+'\n')
PY
clang-18 --target=aarch64-linux-gnu -c u/BootShim/BootShim.S -o shim.o \
  -DFD_BASE=0xA7100000 -DFD_SIZE=0x300000 -DINLINE_PAYLOAD_BASE=0xCA000000 \
  -DINLINE_PAYLOAD_SIZE=0x4000000 -DREQUIRES_KERNEL_HEADER=1
llvm-objcopy-18 -O binary shim.o product/shim.bin
cd product
sha256sum SILICIUM_UEFI.fd symbols.txt shim.bin > SHA256SUMS
cat SHA256SUMS
