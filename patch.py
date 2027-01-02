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
(60,290,'STATIC',''),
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
  // Claim the whole aligned allocation before DXE consumes the high run.
  UKE_RAM_RANGE Main={0x8C0000000ULL,0x9C0200000ULL};
  BOOLEAN SpanOk=FALSE;
  for (UINTN J=0; J<FreeCount; J++) {
    if (Free[J].Base<=Main.Base && Free[J].End>=Main.End) { SpanOk=TRUE; }
  }
  if (!SpanOk) { return; }
  EFI_MEMORY_REGION_DESCRIPTOR Owner=UkeFreeDescriptor();
  Owner.MemoryType=LdCode;
  if (!UkeAppend(Owner,Main.Base,Main.End,&Count) || !UkeCut(Free,&FreeCount,Main)) { return; }
  // Restrict free descriptors to the known DXE heap and the D02 high run.
  for (UINTN I=0; I<FreeCount; I++) {
    UINT64 Lo=Free[I].Base>=0x880000000ULL ? 0x8C0000000ULL : 0xBAB00000ULL;
    UINT64 Hi=Lo==0xBAB00000ULL ? 0xC3A00000ULL : 0x9C2004000ULL;
    Free[I].Base=MAX(Free[I].Base,Lo);
    Free[I].End=MIN(Free[I].End,Hi);
    if (Free[I].Base>=Free[I].End) { Free[I]=Free[--FreeCount]; I--; }
  }'''),
(310,311,'BOOLEAN Reclaim','    BOOLEAN Reclaim = FALSE;'),
(374,374,'mPreparedCount', '''  BOOLEAN HaveHigh=SpanOk, HaveHeap=FALSE;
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
 ])
# GetMemoryMap is deliberately unchanged. Each module has its own static library.
lib=pkg/'Library/MemoryMapLib'
sec=pkg/'Library/UkePlatformSecLib'
source=lib/'MemoryMapLib.c'
text=source.read_text()
at=text.index('VOID\nUkePrepareMemoryMap (')
end=text.index('\n}',at)
prefix,body,tail=text[:at],text[at:end],text[end:]
assert 'mPreparedCount ? mPrepared : gMemoryDescriptor' in tail and 'CpuDeadLoop' not in tail
reasons=['FDT HEADER','FDT NODES OR CELLS','RAM OR INITRD','BANK BOUNDS','BANK OVERLAP',
         'HIGH UNDER 4G','RESERVED REG','RESERVE TABLE','RESERVE OVERFLOW','RESERVE END',
         'CARVEOUT','FDT OR DMA','CPU GUARD','INITRD FDT OVERLAP','DECODE SPACE','INPUT BOUNDS',
         'INPUT CARVEOUT','OVERLAY NOT FREE','OVERLAY STATIC CONFLICT','OVERLAY DESCRIPTOR','MAIN NOT FREE','MAIN DESCRIPTOR',
         'STATIC DESCRIPTOR','SPLIT','HELD','INPUT SPLIT','INPUT DESCRIPTOR','FREE SPLIT',
         'FREE DESCRIPTOR','FINAL LENGTH','FINAL BOUNDS']
assert body.count('return;')==len(reasons),body.count('return;')
for reason in reasons:
    body=body.replace('return;', 'return "'+reason+'";',1)
body=body.replace('VOID\nUkePrepareMemoryMap','CONST CHAR8 *\nUkePrepareMemoryMap',1)
body+='''
  if (!HaveHeap) { return "NO DXE HEAP"; }
  if (!HaveHigh) { return "NO HIGH RAM"; }
  return mPreparedCount ? NULL : "TABLE COUNT";'''
source.write_text(prefix+body+tail)
edit(lib/'UkeMemoryMap.h',[(4,4,'VOID UkePrepareMemoryMap','CONST CHAR8 *UkePrepareMemoryMap (IN CONST VOID *Fdt);')])
edit(sec/'UkePlatformSecLib.c',[
(2,1,'PlatformSecLib.h','#include <Library/BaseLib.h>\n#include <Library/DebugLib.h>'),
(8,8,'UkePrepareMemoryMap','''  CONST CHAR8 *Reason=UkePrepareMemoryMap ((CONST VOID *)(UINTN)gSecEntryArg0);
  if (Reason != NULL) {
    DEBUG ((DEBUG_ERROR, "D02 SEC STOP MAP %a\\n", Reason));
    CpuDeadLoop ();
    for (;;) {}
  }
  DEBUG ((DEBUG_ERROR, "D02 SEC MAP OK LD 8C0000000+100200000\\n" ));''')])
inf=sec/'UkePlatformSecLib.inf'
inf.write_text(inf.read_text().rstrip()+'\n  BaseLib\n  DebugLib\n')
(driver/'D02.h').write_bytes(Path('D02.h').read_bytes())
edit(driver/'DarwinBoot.c',[
(151,154,'AllocatePool','''  // SEC reserves this entire span as EfiLoaderCode before loading the driver.
  if (D02_RAW_BASE < D02_FIRST || D02_RAW_BASE >= D02_RESERVE_END ||
      RawSize > D02_RESERVE_END - D02_RAW_BASE) {
    return EFI_BAD_BUFFER_SIZE;
  }
  *Image = (VOID *)(UINTN)D02_RAW_BASE;'''),
(158,158,'FreePool (*Image)',''),
(862,861,'ZeroMem','''  // Check before clearing, including the final owner and write-map ranges.
  if (Address >= D02_RAW_BASE || Used >= D02_RAW_BASE - Address) {
    D02Stop(15,L"RAW OVERLAP");
  }'''),
(904,904,'FreePool (Image)','''  if ((UINTN)Image != D02_RAW_BASE) { FreePool (Image); }
  Image = NULL;'''),
(955,955,'FreePool (Image)','  if (Image != NULL && (UINTN)Image != D02_RAW_BASE) { FreePool (Image); }'),
(964,963,'return Status','  gBS->Stall (20000000);'),
(19,18,'#include','#include "D02.h"'),
(393,392,'STATIC','STATIC UINTN D02Slot=MAX_UINTN, D02Meta[2]={MAX_UINTN,MAX_UINTN};'),
(406,405,'MemoryCandidate','  UINTN LocalSlot=MAX_UINTN, LocalMeta[2]={MAX_UINTN,MAX_UINTN};'),
(454,453,'AsciiStrCmp','''    if (AsciiStrCmp((CONST CHAR8 *)(Data+*Offset-36),"d02-ram-overlay")==0) {
      if (LocalSlot!=MAX_UINTN || Length!=64) { return FALSE; }
      LocalSlot=*Offset;
      if (CompareMem(Data+LocalSlot,D02Overlay,64)!=0) {
        for (UINTN K=0; K<64; K++) { if (Data[LocalSlot+K]) { return FALSE; } }
      }
    }
    for (UINTN K=0; K<2; K++) {
      if (!AsciiStrCmp((CONST CHAR8 *)(Data+*Offset-36),K==0 ? "D02OwnerLayout" : "D02WriteMap")) {
        if (Length!=16 || LocalMeta[K]!=MAX_UINTN || U64(Data+*Offset) || U64(Data+*Offset+8)) { return FALSE; }
        LocalMeta[K]=*Offset;
      }
    }'''),
(482,481,'MemoryCandidate','''  for (UINTN K=0; K<2; K++) {
    if (LocalMeta[K]!=MAX_UINTN) {
      if (Path!=2 || D02Meta[K]!=MAX_UINTN) { return FALSE; }
      D02Meta[K]=LocalMeta[K];
    }
  }
  if (LocalSlot!=MAX_UINTN) {
    if (Path!=1 || D02Slot!=MAX_UINTN) { return FALSE; }
    D02Slot=LocalSlot;
  }'''),
(546,567,'STATIC',''),
(618,672,'STATIC',''),
(781,780,'WindowSize','  D02Slot=D02Meta[0]=D02Meta[1]=MAX_UINTN;'),
(685,684,'*Image;', '''  VOID *D02Blob[2]={NULL,NULL};
  UINTN D02Bytes[2]={0,0};
  UINT64 D02Pa[2];'''),
(845,844,'ReadBootVideo','''  if (!Policies || U64((UINT8 *)Policies+16)!=3) { D02Stop(3,L"POLICIES"); }
  for (UINTN K=0; K<2; K++) {
    if (D02Meta[K]==MAX_UINTN) { D02Stop(4,L"METADATA SLOT"); }
    CopyMem(TreePath,Request->KernelPath,Length);
    if (RETURN_ERROR(StrCatS(TreePath,Length/sizeof(CHAR16)+11,K==0 ? L".owner" : L".wmap"))) { D02Stop(5,L"METADATA PATH"); }
    Status=ReadFile(Root,TreePath,K==0 ? 41504 : 524224,&D02Blob[K],&D02Bytes[K]);
    if (EFI_ERROR(Status) || !D02Blob[K] ||
        (K==0 ? (D02Bytes[K]<38944 || D02Bytes[K]>41504) : D02Bytes[K]!=524224)) {
      D02Stop(K==0 ? 10 : 11,K==0 ? L"OWNER INPUT" : L"WRITE MAP INPUT");
    }
  }'''),
(856,856,'Used =','''  D02Pa[0]=ALIGN_VALUE(PolicyAddress+PolicySize,SIZE_16KB);
  D02Pa[1]=ALIGN_VALUE(D02Pa[0]+D02Bytes[0],SIZE_16KB);
  Used=ALIGN_VALUE(D02Pa[1]+D02Bytes[1],SIZE_16KB)-Address;
  if (D02Pa[0]<PolicyAddress || D02Pa[1]<D02Pa[0] || Used>WindowSize-BLOCK_SIZE) { D02Stop(6,L"METADATA RANGE"); }'''),
(904,903,'FreePool (Image)','''  for (UINTN K=0; K<2; K++) {
    CopyMem((VOID *)(UINTN)D02Pa[K],D02Blob[K],D02Bytes[K]);
    WriteUnaligned64((UINT64 *)(UINTN)(TreeAddress+D02Meta[K]),D02Pa[K]);
    WriteUnaligned64((UINT64 *)(UINTN)(TreeAddress+D02Meta[K]+8),D02Bytes[K]);
    FreePool(D02Blob[K]); D02Blob[K]=NULL;
  }'''),
(954,953,'if (Root','  for (UINTN K=0; K<2; K++) { if (D02Blob[K]) { FreePool(D02Blob[K]); } }'),
(847,847,'AllocateWindow','''  if (D02Slot==MAX_UINTN) { D02Stop(7,L"ADT SLOT"); }
  Address=D02_FIRST+(Kernel.Base & (BLOCK_SIZE-1));
  Status=GetMap(&Map,&Capacity,&MapSize,&Key,&Stride);
  if (EFI_ERROR(Status) || !D02Owns(Map,MapSize,Stride,Address,WindowSize)) { D02Stop(8,L"OWNERSHIP"); }'''),
(880,879,'if (','  CopyMem((VOID *)(UINTN)(TreeAddress+D02Slot),D02Overlay,sizeof(D02Overlay));'),
(962,962,'FreePages',''),
(990,989,'mImage =','''  EFI_PHYSICAL_ADDRESS Start=D02_FIRST;
  // SEC supplied the LdCode allocation HOB. Never allocate this range twice.

  EFI_MEMORY_DESCRIPTOR *EarlyMap=NULL;
  UINTN EarlyCap=0, EarlySize=0, EarlyKey=0, EarlyStep=0;
  Status=GetMap(&EarlyMap,&EarlyCap,&EarlySize,&EarlyKey,&EarlyStep);
  if (EFI_ERROR(Status) || !D02Covered(EarlyMap,EarlySize,EarlyStep,Start,D02_SIZE+BLOCK_SIZE,EfiLoaderCode)) {
    D02Stop(1,L"EARLY RESERVE");
  }
  if (
      !D02Owns(EarlyMap,EarlySize,EarlyStep,Start,D02_SIZE)) {
    DiagDraw(L"D02 STOP EARLY MAP",1); D02Stop(2,L"EARLY MAP");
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
(785,785,'WindowSize == 0','  if (WindowSize != D02_SIZE) { D02Stop(12,L"ADT SIZE"); }'),
(848,848,'EFI_ERROR','''  if (EFI_ERROR(Status) || !D02Window(Address,WindowSize)) {
    D02Stop(13,L"WINDOW");
  }'''),
(914,914,'command line',''),
(937,936,'for (Attempt','''  CHAR16 D02Line[100];
  UnicodeSPrint(D02Line,sizeof(D02Line),L"D02 FINAL %lx - %lx SIZE %lx",Address,Address+WindowSize,(UINT64)WindowSize);
  Print(L"%s\\n",D02Line);
  DiagDraw(D02Line,5);
  if (!D02Owns(Map,MapSize,Stride,Address,WindowSize)) { D02Stop(9,L"LAST MAP"); }
  for (UINTN K=0; K<4; K++) {
    UINT64 P=D02Overlay[2*K], N=D02Overlay[2*K+1];
    SetMem((VOID *)(UINTN)P,4096,(UINT8)(0xA0+K));
    SetMem((VOID *)(UINTN)(P+N-4096),4096,(UINT8)(0xB0+K));
    UnicodeSPrint(D02Line,sizeof(D02Line),L"D02 D%u %lx + %lx",(UINT32)K,P,N);
    Print(L"%s\\n",D02Line);
    DiagDraw(D02Line,7+K);
  }'''),
(944,943,'ExitBootServices','''    if (!D02Owns(Map,MapSize,Stride,Address,WindowSize)) {
      if (Attempt==0) { DiagDraw(L"D02 STOP MAP",6); D02Stop(14,L"MAP"); }
      CpuDeadLoop(); for (;;) {}
    }''')])
print('D02 RAM-only edits applied')
# No Windows IORT updater on this target. The DSC includes PalawanPkg.
for cfg in (pkg/'uke.fdf', Path('u/Silicon/Qualcomm/PalawanPkg/PalawanPkg.dsc.inc')):
    src=cfg.read_text()
    src,n=re.subn(r'(?m)^[ \t]*(?:INF[ \t]+)?QcomPkg/Drivers/IortDtDxe/IortDtDxe\.inf[ \t]*\n','',src)
    assert n==1 and 'IortDtDxe.inf' not in src
    cfg.write_text(src)
si=Path('u/Silicon/Silicium/SiliciumPkg')
for file,var,label,old,new in (
    ('Sec/Sec.c','FrameBufferRegion','Display Reserved','if (FrameBufferRegion.Address != 0','if (FoundFrameBufferRegion && FrameBufferRegion.Address != 0'),
    ('Sec/Sec.c','UefiMemoryRegion','DXE Heap','if (UefiMemoryBase == 0 && UefiMemorySize == 0)','if (!FoundUefiMemoryRegion || !UefiMemoryBase || !UefiMemorySize)'),
    ('Drivers/SimpleFbDxe/SimpleFb.c','FrameBufferRegion','Display Reserved','if (!FrameBufferRegion.Address)','if (!FoundFrameBufferRegion || !FrameBufferRegion.Address || !FrameBufferRegion.Length)'),
    ('Library/FrameBufferSerialPortLib/FrameBufferSerialPortLib.c','FbRegion','Display Reserved','if (!FbRegion.Address && !FbRegion.Length)','if (!FoundFbRegion || !FbRegion.Address || !FbRegion.Length)')):
    p=si/file
    s=p.read_text()
    decl=r'(EFI_MEMORY_REGION_DESCRIPTOR\s+'+var+r');'
    s,n=re.subn(decl,r'\1 = {0};'+'\n  BOOLEAN Found'+var+';',s)
    assert n==1 and s.count(old)==1
    calls=['LocateMemoryRegionByName ("'+name+'", &'+var+')' for name in (label,label.replace(' ','_'))]
    pair='  '+calls[0]+';\n  '+calls[1]+';'
    assert s.count(pair)==1
    checked='  Found'+var+' = !EFI_ERROR ('+calls[0]+') ||\n    !EFI_ERROR ('+calls[1]+');'
    p.write_text(s.replace(pair,checked).replace(old,new))
