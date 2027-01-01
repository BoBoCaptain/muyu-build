from pathlib import Path
import re
pkg=Path('u/Platforms/Xiaomi/ukePkg')
driver=Path('db/DarwinBootPkg/Driver')
def edit(path,changes):
    lines=path.read_text().splitlines()
    for a,b,start,repl in sorted(changes,reverse=True):
        if start not in lines[a-1]:raise ValueError((path.name,a))
        lines[a-1:b]=repl.splitlines()
    path.write_text('\n'.join(lines)+'\n')
for p in [pkg/'uke.dsc',pkg/'Include/DXE.inc']:
    text=p.read_text()
    assert text.count('UkeUfsDxe.inf')==1 and 'DarwinBoot.inf' in text
    clean='\n'.join(l for l in text.splitlines() if not re.search(r'(?:UfsDxe|SdccDxe|UsbMsdDxe|UsbMassStorageDxe|PartitionDxe|ULogDxe)\.inf',l,re.I))+'\n'
    assert 'UkeUfsDxe' not in clean
    p.write_text(clean)
assert re.search(r'UKE_VENDOR_HW\s+= 0',(pkg/'uke.dsc').read_text())
apr=pkg/'Include/APRIORI.inc'
apr.write_text(''.join(l for l in apr.read_text().splitlines(True) if not re.search(r'(?:UfsDxe|SdccDxe|UsbMsdDxe|UsbMassStorageDxe|PartitionDxe|ULogDxe)\.inf',l,re.I)))
dsc=pkg/'uke.dsc'
dsc.write_text(dsc.read_text().replace('[PcdsFixedAtBuild]','[PcdsFixedAtBuild]\n  gEfiMdeModulePkgTokenSpaceGuid.PcdEmuVariableNvModeEnable|TRUE',1))
edit(Path('x/package/UniXNUPkg/Library/UniXNULib/Inject.c'),[(581,596,'EFI_STATUS','  return Entry->VariableCount==0 ? EFI_SUCCESS : EFI_UNSUPPORTED;')])
# Preserve firmware-owned low ranges. No free re-discovery in DXE.
edit(pkg/'Drivers/UkeBootMemoryDxe/UkeBootMemoryDxe.c',[
(60,290,'STATIC',''),(404,430,'inline',''),(529,529,'PublishBlock:',''),
(554,589,'//',''),(599,600,'Scm0',''),(603,608,'UkeScmCall',''),
(633,633,'AddMemory','')])
edit(pkg/'Library/MemoryMapLib/MemoryMapLib.c',[
(87,95,'High DRAM',''),
(259,259,'0x1000000000ULL','          (Base >= 0x880000000ULL && End <= 0xA00000000ULL))) { return; }'),
(265,265,'HighBankBytes', '''  if (HighBankBytes < 0x100000000ULL) { return; }
  // Restrict free descriptors to the known DXE heap and the D02 high run.
  for (UINTN I=0; I<FreeCount; I++) {
    UINT64 Lo=Free[I].Base>=0x880000000ULL ? 0x8C0000000ULL : 0xBAB00000ULL;
    UINT64 Hi=Lo==0xBAB00000ULL ? 0xC3A00000ULL : 0x9E2004000ULL;
    Free[I].Base=MAX(Free[I].Base,Lo);
    Free[I].End=MIN(Free[I].End,Hi);
    if (Free[I].Base>=Free[I].End) { Free[I]=Free[--FreeCount]; I--; }
  }'''),
(296,296,'0x1000000000ULL','          (Inputs[I].Base >= 0x8C0000000ULL && Inputs[I].End <= 0x9E2004000ULL))) { return; }'),
(310,311,'BOOLEAN Reclaim','    BOOLEAN Reclaim = FALSE;'),
(374,374,'mPreparedCount', '''  BOOLEAN HaveHigh=FALSE, HaveHeap=FALSE;
  for (UINTN I=0; I<Count; I++) {
    EFI_MEMORY_REGION_DESCRIPTOR *D=&mPrepared[I];
    if (D->MemoryType!=Conv || D->ResourceType!=SYS_MEM) { continue; }
    if (D->Length==0 || D->Length>MAX_UINT64-D->Address) { return; }
    UINT64 End=D->Address+D->Length;
    if (D->Address>=0xBAB00000ULL && End<=0xC3A00000ULL) { HaveHeap=TRUE; }
    else if (D->Address>=0x8C0000000ULL && End<=0x9E2004000ULL) { HaveHigh=TRUE; }
    else { return; }
  }
  if (HaveHigh && HaveHeap && Count<=255) { mPreparedCount=Count; }'''),
(382,384,'Pass Data','''  if (!mPreparedCount) { CpuDeadLoop(); for (;;) {} }
  *MemoryDescriptor=mPrepared;
  *MemoryDescriptorCount=(UINT8)mPreparedCount;''')])
(driver/'D02.h').write_bytes(Path('D02.h').read_bytes())
edit(driver/'DarwinBoot.c',[
(19,18,'#include','#include "D02.h"'),
(653,652,'AllocatePages','    if (!D02Window(Candidate,WindowSize)) { continue; }'),
(785,785,'WindowSize == 0','  if (WindowSize != D02_SIZE) { DiagDraw(L"D02 STOP ADT SIZE",0); CpuDeadLoop(); for (;;) {} }'),
(848,848,'EFI_ERROR','''  if (EFI_ERROR(Status) || !D02Window(Address,WindowSize)) {
    DiagDraw(L"D02 STOP WINDOW",9); CpuDeadLoop(); for (;;) {}
  }'''),
(914,914,'command line',''),
(937,936,'for (Attempt','''  CHAR16 D02Line[100];
  UnicodeSPrint(D02Line,sizeof(D02Line),L"D02 FINAL %lx - %lx SIZE %lx",Address,Address+WindowSize,(UINT64)WindowSize);
  Print(L"%s\\n",D02Line);
  DiagDraw(D02Line,5);'''),
(944,943,'ExitBootServices','''    if (!D02Owns(Map,MapSize,Stride,Address,WindowSize)) {
      if (Attempt==0) { DiagDraw(L"D02 STOP MAP",6); }
      CpuDeadLoop(); for (;;) {}
    }''')])
print('D02 RAM-only edits applied')
