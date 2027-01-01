// SPDX-License-Identifier: MIT
#include "D02Guard.h"
#include <cassert>
#include <cstdio>
#include <initializer_list>
using namespace d02;
static Scan read(U cpu=420,U gpu=380,int omit=-1){
    Scan x;
    for(int i=0;i<20;++i)if(i!=omit)x.add(i,(1u<<21)|(i<16?cpu:gpu));
    return x;
}
int main(){
    static_assert(Plan==34560000000ull && Bite==40320000000ull,"D02 ticks");
    static_assert(Core==0x200 && OneStep==384000 && GroupStep==38400,"D02 timing");
    for(U i=0;i<20;++i){
        auto s=read(420,380,int(i));
        assert(Scan::tm(i)==(i>=13));
        assert(Scan::slot(i)==(i<13?1+i:i<16?1+i-13:8+i-16));
        s.add(i,850);s.add(i,0x200fff);
        State fail;
        for(T k=0;k<=250;k++)
            assert(fail.check(k*OneStep,s,0,false,false)==(k==250?Invalid:Ready));
        s.add(i,0x200000|(i<16?850:700));s.add(i,0x200001);
        State t;
        assert(t.check(2,s,2,true,false)==(i<16?CpuHot:Ready));
        if(i>=16)assert(t.off && t.check(Pulse+2,read(),0,true,false)==GpuOff);
        assert(t.check(3,read(),1,false,false)==t.reason && t.reason!=Ready);
    }
    for(U t=1;t<1001;t++){
        State a,b;
        assert(a.check(1,read(t),0,false,false)==(t>=850?CpuHot:Ready));
        assert(b.check(1,read(849,t),0,true,false)==(t>=850?CpuHot:Ready));
        if(t<850)assert(b.off==(t>=700));
        if(t<700)assert(b.low==(t>=650));
    }
    State off;
    assert(off.check(1,read(849,700),0,true,false)==Ready && off.off);
    assert(off.check(1+Pulse,read(),0,true,false,true)==Ready && off.off);
    assert(off.check(2+Pulse,read(850),0,true,false,true)==CpuHot);
    State resumed;
    assert(resumed.check(1,read(400,700),0,true,true,false)==Ready);
    assert(resumed.check(2,read(),0,true,true,true)==Ready);
    assert(resumed.check(Pulse+1,read(),0,true,true,false)==GpuOff);
    State changed;
    assert(changed.check(1,read(400,650),0,true,true)==Ready);
    assert(changed.check(Pulse+1,read(),0,true,false)==VoteFailed);
    State low;
    assert(low.check(1,read(849,650),0,true,false)==Ready && low.low);
    assert(low.check(Pulse,read(),0,true,false)==Ready && low.low);
    assert(low.check(Pulse+1,read(),0,true,false)==VoteFailed);
    State ack;
    assert(ack.check(1,read(849,699),0,true,false)==Ready);
    assert(ack.check(1+Pulse,read(),0,true,true)==Ready && ack.low);
    for(U i=1;i<16;i++)assert(cap(i,ack.low)==1);
    State boot,late,clock,partial,hot,zero;
    Scan z;
    z.add(0,0x200000);
    assert(zero.check(0,z,0,false,false)==Invalid);
    assert(boot.check(2305388ull*Hz/1000000,{},0,false,false)==Ready);
    assert(boot.check(3*Hz,{},0,false,false)==Ready && boot.loss[20]==GroupStep);
    assert(late.check(3*Hz,read(),0,false,false)==Late);
    State steady; steady.last=60*Hz;
    assert(steady.check(steady.last+Hz/4,read(),0,false,false)==Ready);
    assert(steady.check(steady.last+401*Hz/1000,read(),0,false,false)==Ready);
    assert(steady.check(steady.last+Hz/2,read(),0,false,false)==Late);
    for(U mask: {0u,CpuMask,GpuMask}){
        State loss;
        Scan v;v.seen=mask;
        for(T k=0;k<=500;k++)
            assert(loss.check(k*Hz/1000,v,0,false,false)==(k==500?Invalid:Ready));
    }
    for(T k=0;k<600;k++)
        assert(partial.check(k*OneStep,read(420,380,k%2),0,false,false)==Ready);
    assert(hot.check(1,read(850,300,1),0,false,false)==CpuHot);
    State gpu;assert(gpu.check(1,read(440,700,17),0,true,false)==Ready && gpu.off);
    State back;
    for(T k=0;k<=401;k++)assert(back.check(k*Hz/1000,{},0,false,false)==Ready);
    assert(back.check(402*Hz/1000,read(),0,false,false)==Ready && !back.loss[21]);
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
    std::puts("PASS 20 TSENS, 2000 threshold sweeps, 5s/500ms loss, 7205 gaps, GPU latch+ack, 36000 ticks, plan and independent expiry");
}
