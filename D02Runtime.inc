// SPDX-License-Identifier: MIT
// Included once, in ArmCpu.cpp after cleanToMemory and psciCall.
#include "D02Guard.h"
#include "D02Bite.inc"
namespace d02 {
struct alignas(128) Ticket { T due; volatile T ack; };
static Ticket ticket;
static State state;
static volatile U level,active,confirmed,stopped,reading,quiet;
static volatile T lastTick;
static volatile U *tm[2];
static OSSharedPtr<IOMemoryMap> maps[2];
extern "C" { volatile U d02_evidence[8]; } // reason, cpu, gpu, valid, count, guard, voted, vote count

[[noreturn]] static void halt(U why){
    __atomic_store_n(&stopped,why,__ATOMIC_RELEASE);
    __atomic_store_n(&level,0u,__ATOMIC_RELEASE);
    d02_evidence[0]=why;
    __asm__ volatile("dsb sy" ::: "memory");
    // Do not wait for console, I/O, userland or the GPU to drain.
    (void)psciCall(false,0x84000008ULL,0,0,0);
    for(;;)(void)psciCall(false,0x84000009ULL,0,0,0);
}
static void sample(){
    const T t=counter();
    Scan s;

    for(U i=0;i<20;++i){
        for(U attempt=0;attempt<3 && !(s.seen&(1u<<i)) && !s.zero;++attempt)
            s.add(i,tm[Scan::tm(i)][0xa0/4+Scan::slot(i)]);
        if(s.cpu>=850 || s.gpu>=850)break;
    }
    const T now=counter();
    d02_evidence[1]=s.cpu; d02_evidence[2]=s.gpu;d02_evidence[3]=s.seen;
    const bool wasLow=state.low,wasOff=state.off;
    Reason reason=state.check(now,s,now-t,__atomic_load_n(&active,__ATOMIC_ACQUIRE)!=0,
                             __atomic_load_n(&confirmed,__ATOMIC_ACQUIRE)==1,
                             __atomic_load_n(&quiet,__ATOMIC_ACQUIRE)!=0);
    if(reason!=Ready)halt(reason);
    if((!wasLow && state.low) || (!wasOff && state.off)){
        __atomic_store_n(&confirmed,0u,__ATOMIC_RELEASE);
        __atomic_store_n(&quiet,0u,__ATOMIC_RELEASE);
    }
    __atomic_store_n(&lastTick,now,__ATOMIC_RELEASE);
    __atomic_store_n(&level,state.off?0u:(state.low?1u:2u),__ATOMIC_RELEASE);
    __atomic_store_n(&reading,(!(s.seen&CpuMask)||!(s.seen&GpuMask))?1u:0u,__ATOMIC_RELEASE);
    d02_evidence[4]=d02_evidence[4]+1;
    if(!wasOff && state.off)IOLog("D02 H GPU submissions OFF gpu=%u\n",s.gpu);
    if(!wasLow && state.low)IOLog("D02 H cap=1 gpu=%u\n",s.gpu);
}
static void poll(void *,wait_result_t){
    for(;;){sample();IOSleep(state.prior>>20?1:10);}
}
static void start(){
    bool hvc=false;
    if((armcpu_boot_mpidr&0xffffffu)==Core || ticket.due || gCounterHz!=Hz || !psciConduit(&hvc) || hvc)halt(Arm);
    const T t=counter();
    if(!t || t>~T(0)-Bite)halt(Clock);
    state.start=state.last=t;
    __atomic_store_n(&lastTick,t,__ATOMIC_RELEASE);
    ticket.due=t+Bite;
    const auto entry=ml_static_vtop(reinterpret_cast<vm_offset_t>(&d02_bite_entry));
    const auto data=ml_static_vtop(reinterpret_cast<vm_offset_t>(&ticket));
    if(!entry || (entry&255) || !data || (data&127))halt(Arm);
    cleanToMemory(&ticket,sizeof ticket);
    cleanToMemory(reinterpret_cast<const void *>(&d02_bite_entry),128);
    if(psciCall(false,0xc4000003ULL,Core,entry,data)!=0)halt(Arm);
    T ack=0;
    do {
        __asm__ volatile("dc ivac,%0\n\tdsb sy" :: "r"(&ticket):"memory");
        ack=ticket.ack;
        if(counter()-t>=Pulse)halt(Arm);
    }while(!ack);
    if(ack<t || ack>counter() || ticket.due!=t+Bite)halt(Clock);
    d02_evidence[5]=Core;
    for(U i=0;i<2;++i){
        OSSharedPtr<IOMemoryDescriptor> m(IOMemoryDescriptor::withPhysicalAddress(
                0xc228000ull+i*4096ull,4096,kIODirectionInOut),OSNoRetain);
        if(!m)halt(Invalid);
        maps[i]=OSSharedPtr<IOMemoryMap>(m->map(kIOMapAnywhere|kIOMapInhibitCache|kIOMapReadOnly),OSNoRetain);
        if(!maps[i] || !maps[i]->getVirtualAddress())halt(Invalid);
        tm[i]=reinterpret_cast<volatile U *>(maps[i]->getVirtualAddress());
    }
    sample();
    thread_t thread=nullptr;
    if(kernel_thread_start(poll,nullptr,&thread)!=KERN_SUCCESS)halt(Arm);
    thread_deallocate(thread);
    IOLog("D02 H armed core=200 start=%llu ack=%llu due=%llu hz=19200000 plan=1800 bite=2100 cpu=850 gpu=650/700\n",t,ack,ticket.due);
}
static void tick(){
    if(!__atomic_load_n(&lastTick,__ATOMIC_ACQUIRE))return;
    const T last=__atomic_load_n(&lastTick,__ATOMIC_ACQUIRE);
    const T now=counter();
    if(now<last || now<state.start)halt(Clock);
    if(now-state.start>=Plan)halt(Scheduled);
    if(now-last>=limit(last-state.start) && last==__atomic_load_n(&lastTick,__ATOMIC_ACQUIRE))halt(Late);
}
}
extern "C" unsigned d02_guard_level(void){
    d02::tick();
    if(__atomic_load_n(&d02::stopped,__ATOMIC_ACQUIRE))return 0;
    return __atomic_load_n(&d02::level,__ATOMIC_ACQUIRE);
}
extern "C" void d02_gpu_switch(void){
    __atomic_store_n(&d02::active,1u,__ATOMIC_RELEASE);
    __atomic_store_n(&d02::confirmed,0u,__ATOMIC_RELEASE);
    __atomic_store_n(&d02::quiet,0u,__ATOMIC_RELEASE);
}
extern "C" void d02_gpu_quiet(bool idle){
    __atomic_store_n(&d02::quiet,idle?1u:0u,__ATOMIC_RELEASE);
}
extern "C" bool d02_gpu_admit(void){
    const unsigned l=d02_guard_level();
    if(!l || __atomic_load_n(&d02::reading,__ATOMIC_ACQUIRE))return false;
    __atomic_store_n(&d02::active,1u,__ATOMIC_RELEASE);
    return l>1 || __atomic_load_n(&d02::confirmed,__ATOMIC_ACQUIRE)==1;
}
extern "C" void d02_gpu_ack(unsigned actual){
    __atomic_store_n(&d02::active,1u,__ATOMIC_RELEASE);
    __atomic_store_n(&d02::confirmed,actual,__ATOMIC_RELEASE);
    d02::d02_evidence[6]=actual;
    d02::d02_evidence[7]=d02::d02_evidence[7]+1;
    if(!actual)d02::halt(d02::VoteFailed);
}
