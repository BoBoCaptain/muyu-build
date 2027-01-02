#define D02_RAW_BASE 0x9B0000000ULL
#define D02_RESERVE_END 0x9C0200000ULL
/* D02. Physical ends are exclusive. Caller supplies the EFI definitions. */
#define D02_FIRST 0x8C0000000ULL
#define D02_LAST  0x9C2004000ULL
#define D02_SIZE  0x100000000ULL
static int D02Window(UINT64 a, UINT64 n) {
  return n == D02_SIZE && (a & 0x3fff) == 0 && a >= D02_FIRST && a <= D02_LAST-D02_SIZE;
}
/* No console or allocation between the final GetMemoryMap and ExitBootServices. */
static int D02Covered(EFI_MEMORY_DESCRIPTOR *m, UINTN bytes, UINTN stride, UINT64 a, UINT64 n, UINTN kind) {
  UINT64 covered=0;
  if (!n || a>~(UINT64)0-n || !m || stride < sizeof(*m) || (stride & 7) || bytes%stride) return 0;
  for (UINTN i=0;i<bytes;i+=stride) {
    EFI_MEMORY_DESCRIPTOR *d=(EFI_MEMORY_DESCRIPTOR*)((UINT8*)m+i);
    UINT64 b=d->PhysicalStart;
    if ((b&4095) || !d->NumberOfPages || d->NumberOfPages > ((~(UINT64)0-b)>>12)) return 0;
    UINT64 e=b+(d->NumberOfPages<<12);
    if (b>=a+n || e<=a) continue;
    if (d->Type!=kind || (d->Attribute & EFI_MEMORY_RUNTIME)) return 0;
    if (b<a) b=a;
    if (e>a+n) e=a+n;
    for (UINTN j=0;j<i;j+=stride) {
      EFI_MEMORY_DESCRIPTOR *q=(EFI_MEMORY_DESCRIPTOR*)((UINT8*)m+j);
      if (q->PhysicalStart<e && q->PhysicalStart+(q->NumberOfPages<<12)>b) return 0;
    }
    covered+=e-b;
  }
  return covered==n;
}
static const UINT64 D02Overlay[8]={
  0x880000000ULL, 0x2FB00000ULL,
  0x9C2004000ULL, 0x20000000ULL,
  0x8B0000000ULL, 0x9500000ULL,
  0xE7000000ULL, 0x07008000ULL,
};
static int D02Owns(EFI_MEMORY_DESCRIPTOR *m, UINTN bytes, UINTN stride, UINT64 a, UINT64 n) {
  if (!D02Window(a,n) || !D02Covered(m,bytes,stride,a,n,EfiLoaderCode)) return 0;
  for (UINTN k=0;k<8;k+=2) {
    if (!D02Covered(m,bytes,stride,D02Overlay[k],D02Overlay[k+1],EfiReservedMemoryType)) return 0;
  }
  return 1;
}
#ifndef D02_TEST
STATIC VOID DiagDraw(CONST CHAR16 *Text, UINTN Row);
static void D02Stop(UINT32 id,const CHAR16 *s) {
  CHAR16 line[80];
  UnicodeSPrint(line,sizeof(line),L"D02 E%02u STOP %s",id,s);
  DiagDraw(line,0);
  DEBUG ((DEBUG_ERROR, "D02 E%02u STOP %s\n",id,s));
  Print(L"%s\n",line);
  CpuDeadLoop();
  for (;;) {}
}
#endif
