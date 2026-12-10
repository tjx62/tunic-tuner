@ The one change to the game's own code: the second instruction of GlobalContext_Update
@ ("mov r7, r0", just after it has saved its registers) becomes a call to here.
.arm
.section .hook, "ax"
    bl frame_hook

.section .text.frame_hook, "ax"
.global frame_hook
.type frame_hook, %function
frame_hook:
    push {r0-r3, r12, lr}
    bl mod_frame
    pop {r0-r3, r12, lr}
    mov r7, r0          @ the instruction the call replaced
    bx lr
