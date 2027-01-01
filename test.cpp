// SPDX-License-Identifier: MIT
#include "D02Guard.h"
#include <cassert>
#include <cstdio>
using namespace d02;
static Scan read(U cpu=420,U gpu=380,int omit=-1){
    Scan x;
    for(int i=0;i<20;++i)if(i!=omit)x.add(i,(1u<<21)|(i<16?cpu:gpu));
    return x;
}
int main(){
    static_assert(Plan==34560000000ull && Bite==40320000000ull,"D02 ticks");
    static_assert(Core==0x200 && Retry==384000 && Stale==4800000,"D02 timing");
    for(U i=0;i<20;++i){
        auto s=read(420,380,int(i));
        assert(Scan::tm(i)==(i>=13));
        assert(Scan::slot(i)==(i<13?1+i:i<16?1+i-13:8+i-16));
        s.add(i,850);s.add(i,0x200000);s.add(i,0x200fff);
        State fail;
        assert(fail.check(1,s,1,false,false)==Invalid);
        s.add(i,0x200000|(i<16?850:700));s.add(i,0x200001);
        State t;
        assert(t.check(2,s,2,true,false)==(i<16?CpuHot:Ready));
        if(i>=16)assert(t.off && t.check(Pulse+2,read(),0,true,false)==GpuOff);
        assert(t.check(3,read(),1,false,false)==t.reason && t.reason!=Ready);
    }
    for(U t=1;t<1001;t++){
        State a,b;
        assert(a.check(1,read(t),0,false,false)==(t>=850?CpuHot:Ready));
        assert(b.check(1,read(849,t),0,true,false)==Ready && b.off==(t>=700));
        if(t<700)assert(b.low==(t>=650));
    }
    State off;
    assert(off.check(1,read(849,700),0,true,false)==Ready && off.off);
    assert(off.check(1+Pulse,read(),0,true,false,true)==Ready && off.off);
    assert(off.check(2+Pulse,read(850),0,true,false,true)==CpuHot);
    State low;
    assert(low.check(1,read(849,650),0,true,false)==Ready && low.low);
    assert(low.check(Pulse,read(),0,true,false)==Ready && low.low);
    assert(low.check(Pulse+1,read(),0,true,false)==VoteFailed);
    State ack;
    assert(ack.check(1,read(849,699),0,true,false)==Ready);
    assert(ack.check(1+Pulse,read(),0,true,true)==Ready && ack.low);
    for(U i=1;i<16;i++)assert(cap(i,ack.low)==1);
    State retry,late,clock;
    assert(retry.check(Retry,read(),Retry,false,false)==Ready);
    assert(retry.check(Retry+1,read(),Retry+1,false,false)==Invalid);
    assert(late.check(Stale,read(),0,false,false)==Late);
    clock.start=clock.last=100;
    assert(clock.check(99,read(),0,false,false)==Clock);
    State plan;plan.start=plan.last=123456789012ull;
    for(T dt=0;dt<Plan;dt+=Hz/20)
        assert(plan.check(plan.start+dt,read(),0,true,true)==Ready);
    assert(plan.check(plan.start+Plan-1,read(),0,false,false)==Ready);
    assert(plan.check(plan.start+Plan,read(),0,false,false)==Scheduled);
    assert(!expired(plan.start+Bite-1,plan.start));
    assert(expired(plan.start+Bite,plan.start));
    assert(expired(plan.start-1,plan.start));
    std::puts("PASS 20 TSENS, 2000 threshold sweeps, bad/late samples, GPU latch+ack, 36000 ticks, plan and independent expiry");
}
