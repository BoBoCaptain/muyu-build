// SPDX-License-Identifier: MIT
// Arm64 Mach-O. One aligned, physically contiguous, pinned text fragment.
// CPU_ON context points to an isolated cache line. No stack, MMU or XNU calls.
// Keep deadline exclusively in x19 after the one load. Never poll a mailbox.
extern "C" void d02_bite_entry(void);
__asm__(
".text\n"
".p2align 8\n"
".globl _d02_bite_entry\n"
"_d02_bite_entry:\n"
"msr daifset,#15\n"
"ldr x19,[x0]\n"
"mrs x1,mpidr_el1\n"
"and x1,x1,#0xffffff\n"
"cmp x1,#0x200\n"
"b.ne 3f\n"
"mrs x2,cntvct_el0\n"
"str x2,[x0,#8]\n"
"dsb sy\n"
"1: isb\n"
"mrs x3,cntvct_el0\n"
"cmp x3,x2\n"
"b.lo 3f\n"
"cmp x3,x19\n"
"b.hs 3f\n"
"yield\n"
"b 1b\n"
"3: mov w0,#9\n"
"movk w0,#0x8400,lsl #16\n"
"mov x1,#0\nmov x2,#0\nmov x3,#0\n"
"smc #0\n"
"b 3b\n");
