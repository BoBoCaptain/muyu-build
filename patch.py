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
edit(Path('x/package/UniXNUPkg/Library/UniXNULib/Main.c'),[(67,70,'//',''),(197,197,'SetWatchdogTimer','')])
edit(pkg/'Drivers/UkeBootMemoryDxe/UkeBootMemoryDxe.c',[
(492,493,'Destination','''    CONST UINT64 Destination=0xA8020000ULL;
    CONST UINT64 Capacity=0x0A000000ULL;'''),
(60,290,'STATIC',''),(404,430,'inline',''),(529,529,'PublishBlock:',''),
(554,589,'//',''),(599,600,'Scm0',''),(603,608,'UkeScmCall',''),
(633,633,'AddMemory','')])
edit(pkg/'Library/MemoryMapLib/MemoryMapLib.c',[
(87,95,'High DRAM',''),
(259,259,'0x1000000000ULL','          (Base >= 0x880000000ULL && End <= 0xA00000000ULL))) { return; }'),
(265,265,'HighBankBytes', '''  if (HighBankBytes < 0x100000000ULL) { return; }
'''),
(293,293,'Inputs[2]', '''  Inputs[2]=(UKE_RAM_RANGE){0xA8020000ULL,0xB2020000ULL};
  // Keep the previous parked-CPU guard clear, even during decompression.
  if (Inputs[0].Base<0xA8020000ULL && Inputs[0].End>0xA8000000ULL) { return; }
  if (Inputs[0].Base<Inputs[1].End && Inputs[1].Base<Inputs[0].End) { return; }
  BOOLEAN TargetOk=FALSE;
  for (UINTN J=0; J<FreeCount; J++) {
    if (Free[J].Base<=Inputs[2].Base && Free[J].End>=Inputs[2].End) { TargetOk=TRUE; }
  }
  if (!TargetOk) { return; }'''),
(296,296,'0x1000000000ULL','          (Inputs[I].Base >= 0x8C0000000ULL && Inputs[I].End <= 0x9E2004000ULL))) { return; }'),
(301,300,'for (UINTN I', '''  // Check the actual free list after firmware, FDT and initrd exclusions.
  CONST UINT64 O[8]={0x880000000ULL,0x2FB00000ULL,0x9C2004000ULL,0x20000000ULL,0x8B0000000ULL,0x9500000ULL,0xE7000000ULL,0x07008000ULL};
  for (UINTN K=0; K<8; K+=2) {
    UINT64 Start=O[K], Limit=Start+O[K+1];
    BOOLEAN Found=FALSE;
    for (UINTN J=0; J<FreeCount; J++) {
      if (Free[J].Base<=Start && Free[J].End>=Limit) { Found=TRUE; }
    }
    if (!Found) { return; }
    for (UINTN J=0; J<ARRAY_SIZE(gMemoryDescriptor); J++) {
      CONST EFI_MEMORY_REGION_DESCRIPTOR *D=&gMemoryDescriptor[J];
      if (D->Address<Limit && D->Address+D->Length>Start) { return; }
    }
    EFI_MEMORY_REGION_DESCRIPTOR R=UkeFreeDescriptor();
    R.MemoryType=Reserv;
    if (!UkeAppend(R,Start,Limit,&Count) || !UkeCut(Free,&FreeCount,(UKE_RAM_RANGE){Start,Limit})) { return; }
  }
  // Restrict free descriptors to the known DXE heap and the D02 high run.
  for (UINTN I=0; I<FreeCount; I++) {
    UINT64 Lo=Free[I].Base>=0x880000000ULL ? 0x8C0000000ULL : 0xBAB00000ULL;
    UINT64 Hi=Lo==0xBAB00000ULL ? 0xC3A00000ULL : 0x9C2004000ULL;
    Free[I].Base=MAX(Free[I].Base,Lo);
    Free[I].End=MIN(Free[I].End,Hi);
    if (Free[I].Base>=Free[I].End) { Free[I]=Free[--FreeCount]; I--; }
  }'''),
(310,311,'BOOLEAN Reclaim','    BOOLEAN Reclaim = FALSE;'),
(374,374,'mPreparedCount', '''  BOOLEAN HaveHigh=FALSE, HaveHeap=FALSE;
  for (UINTN I=0; I<Count; I++) {
    EFI_MEMORY_REGION_DESCRIPTOR *D=&mPrepared[I];
    if (D->MemoryType!=Conv || D->ResourceType!=SYS_MEM) { continue; }
    if (D->Length==0 || D->Length>MAX_UINT64-D->Address) { return; }
    UINT64 End=D->Address+D->Length;
    if (D->Address>=0xBAB00000ULL && End<=0xC3A00000ULL) { HaveHeap=TRUE; }
    else if (D->Address>=0x8C0000000ULL && End<=0x9C2004000ULL) { HaveHigh=TRUE; }
    else { return; }
  }
  if (HaveHigh && HaveHeap && Count<=255) { mPreparedCount=Count; }'''),
(382,384,'Pass Data','''  if (!mPreparedCount) { CpuDeadLoop(); for (;;) {} }
  *MemoryDescriptor=mPrepared;
  *MemoryDescriptorCount=(UINT8)mPreparedCount;''')])
(driver/'D02.h').write_bytes(Path('D02.h').read_bytes())
edit(driver/'DarwinBoot.c',[
(19,18,'#include','#include "D02.h"'),
(393,392,'STATIC','STATIC UINTN D02Slot=MAX_UINTN;'),
(406,405,'MemoryCandidate','  UINTN LocalSlot=MAX_UINTN;'),
(454,453,'AsciiStrCmp','''    if (AsciiStrCmp((CONST CHAR8 *)(Data+*Offset-36),"d02-ram-overlay")==0) {
      if (LocalSlot!=MAX_UINTN || Length!=64) { return FALSE; }
      LocalSlot=*Offset;
      for (UINTN K=0; K<64; K++) { if (Data[LocalSlot+K]) { return FALSE; } }
    }'''),
(482,481,'MemoryCandidate','''  if (LocalSlot!=MAX_UINTN) {
    if (Path!=1 || D02Slot!=MAX_UINTN) { return FALSE; }
    D02Slot=LocalSlot;
  }'''),
(546,567,'STATIC',''),
(618,672,'STATIC',''),
(781,780,'WindowSize','  D02Slot=MAX_UINTN;'),
(847,847,'AllocateWindow','''  if (D02Slot==MAX_UINTN) { D02Stop(L"ADT SLOT"); }
  Address=D02_FIRST+(Kernel.Base & (BLOCK_SIZE-1));
  Status=GetMap(&Map,&Capacity,&MapSize,&Key,&Stride);
  if (EFI_ERROR(Status) || !D02Owns(Map,MapSize,Stride,Address,WindowSize)) { D02Stop(L"OWNERSHIP"); }'''),
(880,879,'if (','  CopyMem((VOID *)(UINTN)(TreeAddress+D02Slot),D02Overlay,sizeof(D02Overlay));'),
(962,962,'FreePages',''),
(990,989,'mImage =','''  EFI_PHYSICAL_ADDRESS Start=D02_FIRST;
  Status=gBS->AllocatePages(AllocateAddress,EfiLoaderCode,EFI_SIZE_TO_PAGES(D02_SIZE+BLOCK_SIZE),&Start);
  if (EFI_ERROR(Status) || Start!=D02_FIRST) { DiagDraw(L"D02 STOP EARLY RESERVE",1); D02Stop(L"RESERVE"); }
  EFI_MEMORY_DESCRIPTOR *EarlyMap=NULL;
  UINTN EarlyCap=0, EarlySize=0, EarlyKey=0, EarlyStep=0;
  Status=GetMap(&EarlyMap,&EarlyCap,&EarlySize,&EarlyKey,&EarlyStep);
  if (EFI_ERROR(Status) || !D02Covered(EarlyMap,EarlySize,EarlyStep,Start,D02_SIZE+BLOCK_SIZE,EfiLoaderCode) ||
      !D02Owns(EarlyMap,EarlySize,EarlyStep,Start,D02_SIZE)) {
    DiagDraw(L"D02 STOP EARLY MAP",1); D02Stop(L"EARLY MAP");
  }
  FreePool(EarlyMap);
  Print(L"D02 RESERVED %lx + %lx\\n",Start,(UINT64)(D02_SIZE+BLOCK_SIZE));
  DiagDraw(L"D02 RESERVED 8C0000000 + 100200000",1);
  for (UINTN K=0; K<4; K++) {
    CHAR16 Info[100];
    UnicodeSPrint(Info,sizeof(Info),L"D02 D%u %lx + %lx",(UINT32)K,D02Overlay[2*K],D02Overlay[2*K+1]);
    Print(L"%s\\n",Info);
    DiagDraw(Info,2+K);
  }
  // D02_PROBE_POINT
  '''),
(785,785,'WindowSize == 0','  if (WindowSize != D02_SIZE) { DiagDraw(L"D02 STOP ADT SIZE",0); CpuDeadLoop(); for (;;) {} }'),
(848,848,'EFI_ERROR','''  if (EFI_ERROR(Status) || !D02Window(Address,WindowSize)) {
    DiagDraw(L"D02 STOP WINDOW",9); CpuDeadLoop(); for (;;) {}
  }'''),
(914,914,'command line',''),
(937,936,'for (Attempt','''  CHAR16 D02Line[100];
  UnicodeSPrint(D02Line,sizeof(D02Line),L"D02 FINAL %lx - %lx SIZE %lx",Address,Address+WindowSize,(UINT64)WindowSize);
  Print(L"%s\\n",D02Line);
  DiagDraw(D02Line,5);
  if (!D02Owns(Map,MapSize,Stride,Address,WindowSize)) { D02Stop(L"LAST MAP"); }
  for (UINTN K=0; K<4; K++) {
    UINT64 P=D02Overlay[2*K], N=D02Overlay[2*K+1];
    SetMem((VOID *)(UINTN)P,4096,(UINT8)(0xA0+K));
    SetMem((VOID *)(UINTN)(P+N-4096),4096,(UINT8)(0xB0+K));
    UnicodeSPrint(D02Line,sizeof(D02Line),L"D02 D%u %lx + %lx",(UINT32)K,P,N);
    Print(L"%s\\n",D02Line);
    DiagDraw(D02Line,7+K);
  }'''),
(944,943,'ExitBootServices','''    if (!D02Owns(Map,MapSize,Stride,Address,WindowSize)) {
      if (Attempt==0) { DiagDraw(L"D02 STOP MAP",6); }
      CpuDeadLoop(); for (;;) {}
    }''')])
print('D02 RAM-only edits applied')
