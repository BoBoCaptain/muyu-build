#include "D02Read.h"
/* Serialized across all nine views. D binds the fixed local windows once.
 * No raw range is accepted by either of the consumer calls. */
static D02Range ranges[9];
static unsigned char handles[9];
static D02Port port;
static int state; /* 0 cold, 1 ready, -1 quarantined */
static unsigned busy;
static int take(void){return !__atomic_exchange_n(&busy,1,__ATOMIC_ACQUIRE);}
static int done(int rc){__atomic_store_n(&busy,0,__ATOMIC_RELEASE);return rc;}
extern void IOLog(const char *, ...);
static inline uint32_t hc_load(volatile uint32_t *a){
    uint32_t v;
    __asm__ volatile("ldr %w0,[%1]" : "=&r"(v) : "r"(a) : "memory");
    return v;
}
static inline void hc_store(volatile uint32_t *a,uint32_t v){
    __asm__ volatile("str %w0,[%1]" :: "r"(v),"r"(a) : "memory");
}
static int idle_check(const D02Port *p,int binding){
    volatile uint32_t *h=p->hc;
    uint32_t off,v;
#define HC_READ(o) (off=(o),v=hc_load(h+off/4))
    int ok=(HC_READ(0x34)&1) && (HC_READ(0x30)&3)==3 && (HC_READ(0x60)&1) &&
        HC_READ(0x50)==(uint32_t)p->iova && HC_READ(0x54)==(uint32_t)(p->iova>>32) &&
        !HC_READ(0x58) && !HC_READ(0x78) && !(HC_READ(0x20)&0x71880U);
#undef HC_READ
    if(!ok && binding)IOLog("D02 port FAIL bind-idle hc[%x]=%08x\n",off,v);
    return ok;
}
static int idle(const D02Port *p){return idle_check(p,0);}
int d02_ufs_bind(const D02Port *p,const D02Range *r,unsigned count,uint64_t limit){
    if(!take())return -1;
    if(state || !p || !r || count!=9 || !limit || limit>0x100000000ULL ||
       !p->hc || ((uintptr_t)p->hc&3) || (uintptr_t)p->dma>UINTPTR_MAX-12288 || !p->dma || !p->iova || (p->iova&4095) || ((uintptr_t)p->dma&4095) ||
       p->iova>UINT64_MAX-12288 || !p->now_us || !p->publish || !p->acquire)return done(-1);
    for(unsigned i=0;i<9;++i)ranges[i]=r[i];
    r=ranges;
    for(unsigned i=0;i<9;++i){
        uint64_t a=r[i].first_lba,n=r[i].bytes>>12;
        if(!a || a>=limit || !n || (r[i].bytes&4095) || n>limit-a ||
           (i<4 && (n%128)!=0) ||
           (i>=4 && i<8 && r[i].bytes!=r[i-4].bytes/128))return done(-1);
        for(unsigned j=0;j<i;++j)
            if(a<r[j].first_lba+(r[j].bytes>>12) && r[j].first_lba<a+n)return done(-1);
    }
    if(!idle_check(p,1))return done(-1);
    port=*p;state=1;return done(0);
}
int d02_ufs_window(unsigned i,void **ctx,uint64_t *size){
    if(ctx)*ctx=NULL;
    if(size)*size=0;
    if(!ctx || !size || i>=9 || !take())return -1;
    if(state!=1)return done(-1);
    *ctx=&handles[i];*size=ranges[i].bytes;
    return done(0);
}
static int fetch(uint32_t lba){
    uint32_t *t=port.dma;
    uint8_t *u=(uint8_t *)t+4096;
    uint32_t *pr=t+1280;
    uint64_t addr=port.iova+4096;
    if(!idle(&port))return -1;
    for(unsigned i=0;i<3072;++i)t[i]=0;
    t[0]=0x14000000; t[2]=15;
    t[4]=(uint32_t)addr;t[5]=(uint32_t)(addr>>32);
    t[6]=(128U<<16)|128; t[7]=(256U<<16)|1;
    addr+=4096;
    pr[0]=(uint32_t)addr;pr[1]=(uint32_t)(addr>>32);pr[3]=4095;
    d02_read_upiu(u,0,lba,0);
    port.publish(t,12288);
    uint64_t start=port.now_us();
    if(!idle(&port) || t[0]!=0x14000000 || t[1] || t[2]!=15 || t[3] ||
       t[4]!=(uint32_t)(addr-4096) || t[5]!=(uint32_t)((addr-4096)>>32) ||
       t[6]!=0x00800080U || t[7]!=0x01000001U ||
       pr[0]!=(uint32_t)addr || pr[1]!=(uint32_t)(addr>>32) || pr[2] || pr[3]!=4095 ||
       !d02_submit_ok(u,32,(t[0]>>25)&3,pr[3]+1,0,lba,0))return -1;
    __atomic_thread_fence(__ATOMIC_SEQ_CST);
    hc_store(port.hc+0x58/4,1);
    __atomic_thread_fence(__ATOMIC_SEQ_CST);
    for(unsigned tries=0;;++tries){
        if(tries>=10000000 || port.now_us()-start>=1000000)return -1;
        if(!(hc_load(port.hc+0x58/4)&1))break;
    }
    port.acquire(t,12288);
    uint8_t *s=u+512;
    if(!idle(&port) || (t[2]&255) || s[0]!=0x21 || s[1] || s[2] || s[3] ||
       s[6] || s[7] || s[8] || s[10] || s[11] || s[12] || s[13] || s[14] || s[15])return -1;
    return 0;
}
int d02_ufs_read(void *ctx,uint64_t off,size_t len,void *dst){
    if(!ctx || !dst || !len || !take())return -1;
    unsigned i=0;
    while(i<9 && ctx!=&handles[i])++i;
    if(state!=1 || i==9 || off>=ranges[i].bytes || len>ranges[i].bytes-off)return done(-1);
    uintptr_t out=(uintptr_t)dst,area=(uintptr_t)port.dma;
    if(len>UINTPTR_MAX-out || (out<area+12288 && area<out+len))return done(-1);
    uint8_t *d=(uint8_t *)dst;
    while(len){
        size_t s=off&4095,n=4096-s;
        if(n>len)n=len;
        if(fetch((uint32_t)(ranges[i].first_lba+(off>>12)))){state=-1;return done(-2);}
        for(size_t j=0;j<n;++j)d[j]=((uint8_t *)port.dma)[8192+s+j];
        d+=n;off+=n;len-=n;
    }
    return done(0);
}
