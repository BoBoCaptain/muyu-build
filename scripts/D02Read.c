#include "D02Read.h"
/* Serialized across all nine views. D binds the fixed local windows once.
 * No raw range is accepted by either of the consumer calls. */
static D02Range ranges[9];
static unsigned char handles[9];
static D02Port port;
static int state; /* 0 cold, -2 boot only, 1 ready, -1 quarantined */
static unsigned busy;
static unsigned max_pages=1;
unsigned d02_ufs_pages(void){return __atomic_load_n(&max_pages,__ATOMIC_RELAXED);}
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
extern void IOSleep(unsigned);
extern void IODelay(unsigned);
static unsigned sense_code(const uint8_t *s){
    unsigned n=((unsigned)s[10]<<8)|s[11], k=((unsigned)s[32]<<8)|s[33];
    if(n<2 || n>480 || k>n-2)return 0;
    const uint8_t *b=s+34;
    unsigned t=b[0]&127;
    if(k>=14 && (t==0x70 || t==0x71))return ((b[2]&15U)<<16)|(b[12]<<8)|b[13];
    if(k>=4 && (t==0x72 || t==0x73))return ((b[1]&15U)<<16)|(b[2]<<8)|b[3];
    return 0;
}
/* Never inspect response DMA when completion was not established. */
static int report(const char *stage,unsigned win,uint32_t lba,const uint8_t *s){
    uint32_t is=hc_load(port.hc+0x20/4),hcs=hc_load(port.hc+0x30/4);
    if(s)IOLog("D02 %s win=%u LBA=%u OCS=%x type=%x response=%x status=%x sense=%06x IS=%08x HCS=%08x\n",
        stage,win,lba,port.dma[2]&255U,(unsigned)s[0],(unsigned)s[6],(unsigned)s[7],sense_code(s),is,hcs);
    else IOLog("D02 %s win=%u LBA=%u OCS=? response=? status=? sense=? IS=%08x HCS=%08x\n",stage,win,lba,is,hcs);
    return -1;
}
/* Both callers finish their own fixed descriptor checks before ringing. */
static int complete(uint32_t limit,unsigned bytes){
    __atomic_thread_fence(__ATOMIC_SEQ_CST);
    hc_store(port.hc+0x20/4,1); /* W1C only UTRCS, preserve fatal bits */
    __atomic_thread_fence(__ATOMIC_SEQ_CST);
    uint64_t start=port.now_us();
    hc_store(port.hc+0x58/4,1);
    __atomic_thread_fence(__ATOMIC_SEQ_CST);
    for(unsigned tries=0;;++tries){
        if(tries>=10000000 || port.now_us()-start>=limit)return -1;
        uint32_t db=hc_load(port.hc+0x58/4);
        if(hc_load(port.hc+0x20/4)&0x71880U)return -2;
        if(!(db&1)){
            port.acquire(port.dma,64);
            if((((volatile uint32_t*)port.dma)[2]&255U)!=15){
                port.acquire(port.dma,bytes);
                return 0;
            }
        }
        IODelay(2);
    }
}
enum boot_op { B_NOP, B_POWER, B_ACTIVE, B_TUR };
static const uint8_t boot_request[4][32]={
    [B_NOP]    = {[3]=1},
    [B_POWER]  = {[0]=0x16,[3]=1,[5]=1,[12]=3,[13]=2},
    [B_ACTIVE] = {[0]=1,[2]=0xd0,[16]=0x1b,[20]=0x10},
    [B_TUR]    = {[0]=1}
};
/* No CDB, LU or data parameter. Only a completed TUR with SCSI status may retry. */
static int boot_cmd(enum boot_op op){
    if(state!=-2 || (unsigned)op>=4)return -1;
    uint32_t *t=port.dma;
    uint8_t *u=(uint8_t*)t+4096,*s=u+512;
    const uint8_t *req=boot_request[op];
    uint64_t a=port.iova+4096;
    if(!idle(&port))return report("wake-idle",9,0,NULL);
    for(unsigned j=0;j<3072;j++)t[j]=0;
    t[0]=0x10000000;t[2]=15;t[4]=(uint32_t)a;t[5]=(uint32_t)(a>>32);
    t[6]=0x00800080;t[7]=0x01000000; /* no data, zero PRDT length */
    for(unsigned j=0;j<32;j++)u[j]=req[j];
    port.publish(t,12288);
    if(!idle(&port) || t[0]!=0x10000000 || t[1] || t[2]!=15 || t[3] ||
       t[4]!=(uint32_t)a || t[5]!=(uint32_t)(a>>32) || t[6]!=0x00800080 || t[7]!=0x01000000)
        return report("wake-desc",9,0,NULL);
    for(unsigned j=0;j<32;j++)if(u[j]!=req[j])return report("wake-UPIU",9,0,NULL);
    int rc=complete(op==B_ACTIVE?500000:200000,D02_SMALL);
    if(rc)return report(rc==-2?"wake-fatal":"wake-timeout",9,0,NULL);
    unsigned len=((unsigned)s[10]<<8)|s[11];
    if(!idle(&port) || (t[2]&255) || s[0]!=(op==B_NOP?0x20:op==B_POWER?0x36:0x21) ||
       s[2]!=req[2] || s[3]!=req[3] || s[6] || s[8] || len>480)
        return report("wake-rsp",9,0,s);
    if(op==B_NOP || op==B_POWER){
        if(len || s[7])return report("wake-control",9,0,s);
        if(op==B_NOP)return 0;
        if(s[12]!=3 || s[13]!=2 || s[14] || s[15])return report("wake-query",9,0,s);
        return s[23]; /* low byte of big-endian bCurrentPowerMode */
    }
    if(len && (len<2 || (((unsigned)s[32]<<8)|s[33])>len-2))return report("wake-length",9,0,s);
    if(s[7]){
        report(op==B_TUR?"TUR":"ACTIVE",9,0,s);
        return op==B_TUR?1:-1;
    }
    if((s[1]&0x60) || s[12] || s[13] || s[14] || s[15])return report("wake-residual",9,0,s);
    return 0;
}
static int wake_once(void){
    IOLog("D02 wake NOP\n");
    if(boot_cmd(B_NOP))return -1;
    IOLog("D02 wake power-query\n");
    int mode=boot_cmd(B_POWER);
    if(mode<0)return -1;
    IOLog("D02 wake power=%02x\n",(unsigned)mode);
    if(mode!=0x11){
        IOLog("D02 wake ACTIVE\n");
        if(boot_cmd(B_ACTIVE))return -1;
        IOSleep(50);
    }
    IOLog("D02 wake TUR\n");
    for(unsigned n=1;n<=20;n++){
        int rc=boot_cmd(B_TUR);
        if(!rc){IOLog("D02 wake ready tries=%u\n",n);return 0;}
        if(rc<0)return -1;
        if(n<20)IOSleep(10);
    }
    IOLog("D02 wake TUR exhausted\n");
    return -1;
}
int d02_ufs_bind(const D02Port *p,const D02Range *r,unsigned count,uint64_t limit){
    if(!take())return -1;
    if(state || !p || !r || count!=9 || !limit || limit>0x100000000ULL ||
       (p->dma_bytes!=D02_SMALL && p->dma_bytes!=D02_LARGE) ||
       !p->hc || ((uintptr_t)p->hc&3) || (uintptr_t)p->dma>UINTPTR_MAX-p->dma_bytes || !p->dma || !p->iova || (p->iova&4095) || ((uintptr_t)p->dma&4095) ||
       p->iova>UINT64_MAX-p->dma_bytes || !p->now_us || !p->publish || !p->acquire)return done(-1);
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
    port=*p;state=-2;
    if(wake_once()){state=-1;return done(-1);}
    __atomic_store_n(&max_pages,p->dma_bytes==D02_LARGE?32u:1u,__ATOMIC_RELAXED);
    IOLog("D02 READ10 maxKiB=%u\n",d02_ufs_pages()*4);
    state=1;return done(0);
}
int d02_ufs_window(unsigned i,void **ctx,uint64_t *size){
    if(ctx)*ctx=NULL;
    if(size)*size=0;
    if(!ctx || !size || i>=9 || !take())return -1;
    if(state!=1)return done(-1);
    *ctx=&handles[i];*size=ranges[i].bytes;
    return done(0);
}
/* 0 success, 1 completed batch rejected by device, -1 quarantine.
 * The caller supplies a range-relative page number, never an absolute LBA. */
static int fetch(unsigned win,uint64_t page,unsigned blocks){
    if(state!=1 || win>=9 || !blocks || blocks>32 || blocks>d02_ufs_pages())return -1;
    const D02Range *w=&ranges[win];
    uint64_t count=w->bytes>>12;
    if(page>=count || blocks>count-page || w->first_lba>UINT64_C(0x100000000)-page-blocks)return -1;
    uint32_t lba=(uint32_t)(w->first_lba+page);
    unsigned bytes=blocks*4096,span=8192+bytes;
    if(span>port.dma_bytes)return -1;
    uint32_t *t=port.dma,*pr=t+1280;
    uint8_t *u=(uint8_t*)t+4096;
    uint64_t addr=port.iova+4096;
    if(!idle(&port))return report("read-idle",win,lba,NULL);
    for(unsigned i=0;i<span/4;i++)t[i]=0;
    t[0]=0x14000000;t[2]=15;
    t[4]=(uint32_t)addr;t[5]=(uint32_t)(addr>>32);
    t[6]=0x00800080;t[7]=0x01000000U|blocks;
    for(unsigned k=0;k<blocks;k++){
        uint64_t pa=addr+4096+(uint64_t)k*4096;
        pr[4*k]=(uint32_t)pa;pr[4*k+1]=(uint32_t)(pa>>32);pr[4*k+3]=4095;
    }
    d02_read_upiu(u,0,lba,0,blocks);
    port.publish(t,span);
    if(!idle(&port) || t[0]!=0x14000000 || t[1] || t[2]!=15 || t[3] ||
       t[4]!=(uint32_t)addr || t[5]!=(uint32_t)(addr>>32) ||
       t[6]!=0x00800080U || t[7]!=(0x01000000U|blocks) ||
       !d02_submit_ok(u,32,(t[0]>>25)&3,bytes,0,lba,0))return report("read-desc",win,lba,NULL);
    for(unsigned k=0;k<blocks;k++){
        const uint32_t *e=pr+4*k;
        if((((uint64_t)e[1]<<32)|e[0])!=port.iova+8192+4096*k || e[2] || e[3]!=4095)
            return report("read-prdt",win,lba,NULL);
    }
    int rc=complete(1000000,span);
    if(rc)return report(rc==-2?"read-fatal":"read-timeout",win,lba,NULL);
    uint8_t *s=u+512;
    if(!idle(&port) || (t[2]&255)==15)return report("read-unsafe",win,lba,s);
    if((t[2]&255) || s[0]!=0x21 || s[1] || s[2] || s[3] ||
       s[6] || s[7] || s[8] || s[10] || s[11] || s[12] || s[13] || s[14] || s[15]){
        report("read-rsp",win,lba,s);
        return blocks>1?1:-1;
    }
    static unsigned first;
    if(blocks>1 && !first){first=1;IOLog("D02 READ10 batch OK win=%u PRDT=%u\n",win,blocks);}
    return 0;
}
int d02_ufs_read(void *ctx,uint64_t off,size_t len,void *dst){
    if(!ctx || !dst || !len || !take()){IOLog("D02 read rejected argument/busy (no IO)\n");return -1;}
    unsigned i=0;
    while(i<9 && ctx!=&handles[i])++i;
    if(state!=1 || i==9 || off>=ranges[i].bytes || len>ranges[i].bytes-off){
        IOLog("D02 read rejected win=%u state/range (no IO)\n",i);return done(-1);
    }
    uintptr_t out=(uintptr_t)dst,area=(uintptr_t)port.dma;
    if(len>UINTPTR_MAX-out || (out<area+port.dma_bytes && area<out+len)){
        IOLog("D02 read rejected win=%u destination (no IO)\n",i);return done(-1);
    }
    uint8_t *d=(uint8_t *)dst;
    while(len){
        size_t s=off&4095,n=d02_ufs_pages()*4096-s;
        if(n>len)n=len;
        unsigned blocks=(unsigned)((s+n+4095)>>12);
        int rc=fetch(i,off>>12,blocks);
        if(rc==1){
            __atomic_store_n(&max_pages,1u,__ATOMIC_RELAXED);
            IOLog("D02 READ10 fallback=4KiB win=%u blocks=%u\n",i,blocks);
            continue; /* same offset, discard every byte of the failed batch */
        }
        if(rc){state=-1;return done(-2);}
        for(size_t j=0;j<n;++j)d[j]=((uint8_t *)port.dma)[8192+s+j];
        d+=n;off+=n;len-=n;
    }
    return done(0);
}
