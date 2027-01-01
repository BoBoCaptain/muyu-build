// SPDX-License-Identifier: MIT
#pragma once
// All thresholds are inclusive. Units: architected timer ticks, 0.1 C.
namespace d02 {
using U = unsigned;
using T = unsigned long long;
enum Reason : U { Ready=0, Arm=1, Clock=2, Scheduled=3, CpuHot=4,
    GpuOff=5, Invalid=6, Late=7, VoteFailed=8, Conflict=9 };
constexpr T Hz=19200000ull, Plan=1800*Hz, Bite=2100*Hz;
constexpr T Pulse=Hz/10, Retry=Hz/50, Stale=Hz/4;
constexpr U Core=0x200, All=(1u<<20)-1;
struct Scan {
    U seen=0, cpu=0, gpu=0;
    // 0..12 TM0 1..13, 13..15 TM1 1..3, 16..19 TM1 8..11
    static constexpr U tm(U i){return i>=13;}
    static constexpr U slot(U i){return i<13?i+1:i<16?i-12:i-8;}
    void add(U i,U v){
        if(i>=20 || !(v&(1u<<21)))return;
        U t=v&4095u;
        if(!t || t>=2048)return;
        seen|=1u<<i;
        U &max=i<16?cpu:gpu;
        if(t>max)max=t;
    }
};
struct State {
    T start=0,last=0,limitAt=0;
    bool low=false,off=false;
    T offAt=0;
    Reason reason=Ready;
    Reason stop(Reason r){if(reason==Ready)reason=r;return reason;}
    Reason check(T now,const Scan &s,T duration,bool running,bool lowAck,bool quiet=false){
        if(reason!=Ready)return reason;
        if(now<start || now<last)return stop(Clock);
        if(s.cpu>=850)return stop(CpuHot);

        if(now-start>=Plan)return stop(Scheduled);
        if(now-last>=Stale)return stop(Late);
        if(s.seen!=All || duration>Retry)return stop(Invalid);
        if(!off && s.gpu>=700){off=true;offAt=now;}
        if(off){
            if(running && !quiet && now-offAt>=Pulse)return stop(GpuOff);
            last=now;
            return Ready;
        }
        if(!low && s.gpu>=650){low=true;limitAt=now;}
        if(low && running && !lowAck && now-limitAt>=Pulse)return stop(VoteFailed);
        last=now;
        return Ready;
    }
};
inline U cap(U level,bool low){return low && level>1?1:level;}
inline bool expired(T now,T start){return now<start || now-start>=Bite;}
}
