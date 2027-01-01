/* D02 R2. One serialized READ(10) per 4 KiB. No general command API. */
#ifndef D02_RO_H
#define D02_RO_H
#include <stdint.h>
#include <stddef.h>
#ifdef __cplusplus
extern "C" {
#endif
typedef struct { uint64_t first_lba, bytes; } D02Range;
/* Exclusive, mapped legacy queue. DMA: UTRL, UCD, bounce page.
 * Map and synchronize only these pages, preserve IOMMU isolation. */
typedef struct {
    volatile uint32_t *hc;
    uint32_t *dma;
    uint64_t iova;
    void (*publish)(void *, size_t);
    void (*acquire)(void *, size_t);
    uint64_t (*now_us)(void);
    /* Compare with the authenticated local handoff, return 0 only on exact match. */
    int (*authorize)(const uint8_t *, size_t);
} D02Port;
int d02_ufs_bind(const D02Port *, const D02Range *, unsigned count, uint64_t lun_blocks);
int d02_ufs_window(unsigned, void **, uint64_t *);
int d02_ufs_read(void *, uint64_t, size_t, void *);
/* The port must call this on its private zeroed 32-byte command UPIU. */
static inline void d02_read_upiu(uint8_t *u, uint8_t lun, uint32_t lba, uint8_t tag) {
    for(unsigned i=0;i<32;++i) u[i]=0;
    u[0]=1; u[1]=0x40; u[2]=lun; u[3]=tag;
    u[14]=0x10; /* big endian 4096 */
    u[16]=0x28;
    for(unsigned i=0;i<4;++i) u[18+i]=(uint8_t)(lba>>(24-8*i));
    u[24]=1;
}
/* Last check before publishing a slot. No query, task management or data-out. */
static inline int d02_submit_ok(const uint8_t *u, size_t len, unsigned direction,
                                unsigned bytes, uint8_t lun, uint32_t lba, uint8_t tag) {
    if(!u || len!=32 || direction!=2 || bytes!=4096 || lun>7) return 0;
    uint8_t ref[32];
    d02_read_upiu(ref,lun,lba,tag);
    for(unsigned i=0;i<32;++i) if(u[i]!=ref[i]) return 0;
    return 1;
}
#ifdef __cplusplus
}
#endif
#endif
