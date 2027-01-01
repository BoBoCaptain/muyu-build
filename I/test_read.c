#include "D02Read.h"
#include <assert.h>
#include <stdio.h>
#include <string.h>
static uint32_t regs[64];
_Alignas(4096) static uint32_t buf[3072];
static unsigned calls,mode;
static uint64_t tick;
static void clean(void *b,size_t n){
    assert(b==buf && n==12288);
    if(mode==1)((uint8_t*)b)[4096+16]=0x2a;
    if(mode==2)buf[0]=0x12000000;
    if(mode==3)buf[1283]=8191;
}
static void invalidate(void *b,size_t n){assert(b==buf && n==12288);}
static uint64_t now(void){
    tick+=500;
    if(regs[22] && mode!=4){
        assert(regs[22]==1 && buf[0]==0x14000000 && buf[2]==15);
        uint8_t *u=(uint8_t*)buf+4096;
        assert(u[0]==1 && u[1]==64 && u[2]==0 && u[16]==40 && u[24]==1);
        assert(buf[1280]==0x6000 && buf[1283]==4095);
        ++calls;memset(u+4096,u[21],4096);
        regs[22]=0;buf[2]=0;u[512]=0x21;
        if(mode==5)u[519]=2;
        if(mode==6)u[527]=1;
        if(mode==7)buf[2]=1;
        if(mode==8)u[515]=4;
        if(mode==9)regs[8]=0x10000;
    }
    return tick;
}
static uint8_t expected[160];
static int mock_authorize(const uint8_t *p,size_t n){
    return n!=sizeof(expected) || memcmp(p,expected,n);
}
int main(int argc,char **argv){
    uint8_t u[32];
    d02_read_upiu(u,0,0x12345678,0);
    assert(u[18]==18 && u[19]==52 && u[20]==86 && u[21]==120);
    unsigned pass=0;
    for(unsigned type=0;type<256;type++)for(unsigned op=0;op<256;op++)
        for(unsigned dir=0;dir<4;dir++){
            u[0]=(uint8_t)type;u[16]=(uint8_t)op;
            int ok=d02_submit_ok(u,32,dir,4096,0,0x12345678,0);
            assert(ok==(type==1 && op==40 && dir==2));pass+=ok;
        }
    assert(pass==1);
    d02_read_upiu(u,0,1,0);
    for(unsigned i=0;i<256;i++){
        u[i/8]^=1<<(i%8);assert(!d02_submit_ok(u,32,2,4096,0,1,0));u[i/8]^=1<<(i%8);
    }
    D02Range r[9]={0};
    for(unsigned i=0;i<4;++i)r[i].bytes=(i+1)*128ULL*4096;
    for(int i=0;i<4;i++)r[i+4].bytes=r[i].bytes/128;
    r[8].bytes=7*4096;
    uint64_t end=100;
    for(int i=0;i<9;i++){r[i].first_lba=end;end+=r[i].bytes/4096;}
    D02Port p={regs,buf,0x4000,clean,invalidate,now,NULL};
    void *ctx=NULL;uint64_t size=0;
    assert(d02_ufs_window(0,&ctx,&size));
    assert(d02_ufs_bind(&p,r,9,end));
    regs[13]=1;regs[12]=3;regs[24]=1;regs[20]=0x4000;
    assert(d02_ufs_bind(&p,r,9,end));
    p.authorize=mock_authorize;
    assert(d02_ufs_bind(&p,r,9,end));
    memcpy(expected,"D02WIN01",8);memcpy(expected+8,&end,8);memcpy(expected+16,r,sizeof(r));
    for(unsigned i=0;i<sizeof(expected);++i){
        expected[i]^=1;assert(d02_ufs_bind(&p,r,9,end));expected[i]^=1;
    }
    assert(d02_ufs_bind(&p,r,8,end));assert(d02_ufs_bind(&p,r,9,end-1));
    r[2].first_lba--;assert(d02_ufs_bind(&p,r,9,end));r[2].first_lba++;
    for(unsigned bit=1;bit<0x80000;bit<<=1)if(bit&0x71880){
        regs[8]=bit;assert(d02_ufs_bind(&p,r,9,end));
    }
    regs[8]=0;
    assert(!d02_ufs_bind(&p,r,9,end));assert(d02_ufs_bind(&p,r,9,end));
    assert(d02_ufs_window(9,&ctx,&size));
    for(int i=8;i>=0;--i){
        assert(!d02_ufs_window(i,&ctx,&size) && size==r[i].bytes);
        assert(!d02_ufs_read(ctx,size-1,1,u));
        assert(d02_ufs_read(ctx,size-1,2,u));
    }
    assert(d02_ufs_read(ctx,UINT64_MAX,1,u) && d02_ufs_read(r,0,1,u));
    assert(d02_ufs_read(ctx,0,0,u) && d02_ufs_read(ctx,0,1,buf));
    assert(!d02_ufs_read(ctx,4095,2,u) && u[0]==100 && u[1]==101 && calls==11);
    assert(argc==2);mode=argv[1][0]-'0';
    assert(d02_ufs_read(ctx,0,1,u)==-2);
    if(mode<=3)assert(!regs[22] && calls==11);
    regs[22]=0;mode=0;
    assert(d02_ufs_read(ctx,0,1,u) && d02_ufs_window(0,&ctx,&size));
    printf("PASS %s\n",argv[1]);return 0;
}
