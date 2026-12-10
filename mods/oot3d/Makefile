# Builds the two patches with devkitARM (any arm-none-eabi GCC works). Easiest: ./build.sh
CROSS ?= $(DEVKITARM)/bin/arm-none-eabi-
CC := $(CROSS)gcc
OBJCOPY := $(CROSS)objcopy
SIZE := $(CROSS)size

CFLAGS := -march=armv6k -mtune=mpcore -mfloat-abi=soft -mthumb -Os -std=c11 -Wall -Wextra -Werror \
          -ffreestanding -fno-builtin -ffunction-sections
LDFLAGS := -march=armv6k -mfloat-abi=soft -mthumb -nostartfiles -nostdlib -T mod.ld -Wl,--no-warn-rwx-segments
SOURCES := src/hook.s src/mod.c src/recolor.c

# the hooked instruction, per version (title id)
HOOK_EUR := 0x004523B0
HOOK_USA := 0x00452390
TITLE_EUR := 0004000000033600
TITLE_USA := 0004000000033500

all: patch/$(TITLE_EUR)/code.ips patch/$(TITLE_USA)/code.ips

define version
patch/$$(TITLE_$(1))/code.ips: $$(SOURCES) src/mailbox.h src/recolor.h mod.ld make_ips.py Makefile
	@mkdir -p build/$(1) $$(dir $$@)
	$$(CC) $$(CFLAGS) $$(LDFLAGS) -Wl,--defsym,HOOK=$$(HOOK_$(1)) $$(SOURCES) -lgcc -o build/$(1)/mod.elf
	$$(OBJCOPY) -O binary -j .hook build/$(1)/mod.elf build/$(1)/hook.bin
	$$(OBJCOPY) -O binary -j .text build/$(1)/mod.elf build/$(1)/text.bin
	python3 make_ips.py $$@ $$(HOOK_$(1))=build/$(1)/hook.bin 0x004C99A8=build/$(1)/text.bin
	$$(SIZE) -A build/$(1)/mod.elf
endef
$(eval $(call version,EUR))
$(eval $(call version,USA))

clean:
	rm -rf build

.PHONY: all clean
