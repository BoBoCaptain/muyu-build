/* D02. Physical ends are exclusive. Caller supplies the EFI definitions. */
#define D02_FIRST 0x8C0000000ULL
#define D02_LAST  0x9E2004000ULL
#define D02_SIZE  0x100000000ULL
static int D02Window(UINT64 a, UINT64 n) {
  return n == D02_SIZE && (a & 0x3fff) == 0 && a >= D02_FIRST && a <= D02_LAST-D02_SIZE;
}
/* No console or allocation between the final GetMemoryMap and ExitBootServices. */
static int D02Owns(EFI_MEMORY_DESCRIPTOR *m, UINTN bytes, UINTN stride, UINT64 a, UINT64 n) {
  UINT64 covered=0;
  if (!D02Window(a,n) || !m || stride < sizeof(*m) || (stride & 7) || bytes%stride) return 0;
  for (UINTN i=0;i<bytes;i+=stride) {
    EFI_MEMORY_DESCRIPTOR *d=(EFI_MEMORY_DESCRIPTOR*)((UINT8*)m+i);
    UINT64 b=d->PhysicalStart;
    if ((b&4095) || !d->NumberOfPages || d->NumberOfPages > ((~(UINT64)0-b)>>12)) return 0;
    UINT64 e=b+(d->NumberOfPages<<12);
    if (b>=a+n || e<=a) continue;
    if (d->Type!=EfiLoaderCode || (d->Attribute & EFI_MEMORY_RUNTIME)) return 0;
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
