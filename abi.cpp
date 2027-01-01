// SPDX-License-Identifier: MIT
// Syntax/object probe for our adapter only. No operating system sources.
using vm_offset_t=unsigned long long;
using wait_result_t=int;
using thread_t=void*;
struct IOMemoryMap { vm_offset_t getVirtualAddress(); };
struct IOMemoryDescriptor {
    static IOMemoryDescriptor *withPhysicalAddress(vm_offset_t,unsigned,int);
    IOMemoryMap *map(int);
};
template<class T>struct OSSharedPtr {
    T *p;
    OSSharedPtr()=default;
    OSSharedPtr(T *x,int):p(x){}
    explicit operator bool()const{return p!=nullptr;}
    T *operator->(){return p;}
};
enum {OSNoRetain,kIODirectionInOut,kIOMapAnywhere,kIOMapInhibitCache,kIOMapReadOnly,KERN_SUCCESS=0};
extern unsigned armcpu_boot_mpidr;
extern unsigned long long gCounterHz;
extern void IOLog(const char *,...);
extern void IOSleep(unsigned);
extern bool psciConduit(bool *);
extern long long psciCall(bool,unsigned long long,unsigned long long,unsigned long long,unsigned long long);
extern vm_offset_t counter();
extern vm_offset_t ml_static_vtop(vm_offset_t);
extern void cleanToMemory(const void *,unsigned long);
extern int kernel_thread_start(void(*)(void*,int),void*,thread_t*);
extern void thread_deallocate(thread_t);
#include "D02Runtime.inc"
void compile_probe(){d02::start();}
