#!/usr/bin/env bash
# Fail before an expensive world build if the selected host LLVM is missing or unusable.
set -Eeuo pipefail
prefix=/usr/lib/llvm-18
export PATH="$prefix/bin:$PATH"
for name in clang llc llvm-dis opt llvm-strip ld.lld llvm-ar llvm-nm; do
  test -x "$prefix/bin/$name"
  test "$(command -v "$name")" = "$prefix/bin/$name"
  "$name" --version | head -n 1
done
major=$(clang --target=bpfel -dM -E - </dev/null | awk '$2=="__clang_major__"{print $3}')
test "$major" = 18
tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' EXIT
printf '%s\n' 'int test_bpf(void *ctx) { return ctx != 0; }' > "$tmp/program.c"
clang -g -O2 -target bpfel -emit-llvm -c "$tmp/program.c" -o "$tmp/program.bc"
opt -O2 -mtriple=bpfel < "$tmp/program.bc" > "$tmp/program.opt.bc"
llvm-dis < "$tmp/program.opt.bc" > "$tmp/program.ll"
llc -march=bpfel -mcpu=v3 -filetype=obj -o "$tmp/program.o" < "$tmp/program.ll"
llvm-strip --strip-debug "$tmp/program.o"
readelf -h "$tmp/program.o" | grep -F 'Linux BPF'
if [[ "${1:-}" == --defconfig ]]; then
  for line in CONFIG_DEVEL=y CONFIG_BPF_TOOLCHAIN_HOST=y CONFIG_USE_LLVM_HOST=y CONFIG_HAS_BPF_TOOLCHAIN=y 'CONFIG_BPF_TOOLCHAIN_HOST_PATH="/usr/lib/llvm-18"'; do
    grep -Fx "$line" .config
  done
  ! grep -Eq '^CONFIG_USE_LLVM_(PREBUILT|BUILD)=y$' .config
  test -s include/bpf.mk
  # Exercise the exact upstream include in a clean Make context, including its version check.
  cat > "$tmp/bpf-preflight.mk" <<'MK'
include .config
qstrip = $(strip $(subst ",,$(1)))
include include/bpf.mk
.PHONY: all
all:
	@printf 'CLANG=%s\n' '$(CLANG)'
	@test -x "$(CLANG)" && test "$(CLANG)" -ef /usr/lib/llvm-18/bin/clang
	@printf 'LLVM_LLC=%s\n' '$(LLVM_LLC)'
	@test -x "$(LLVM_LLC)" && test "$(LLVM_LLC)" -ef /usr/lib/llvm-18/bin/llc
	@printf 'LLVM_DIS=%s\n' '$(LLVM_DIS)'
	@test -x "$(LLVM_DIS)" && test "$(LLVM_DIS)" -ef /usr/lib/llvm-18/bin/llvm-dis
	@printf 'LLVM_OPT=%s\n' '$(LLVM_OPT)'
	@test -x "$(LLVM_OPT)" && test "$(LLVM_OPT)" -ef /usr/lib/llvm-18/bin/opt
	@printf 'LLVM_STRIP=%s\n' '$(LLVM_STRIP)'
	@test -x "$(LLVM_STRIP)" && test "$(LLVM_STRIP)" -ef /usr/lib/llvm-18/bin/llvm-strip
	@printf 'Upstream bpf.mk actually selects %s; target=%s; major=%s\n' '$(CLANG)' '$(BPF_TARGET)' '$(CLANG_VER)'
MK
  make -f "$tmp/bpf-preflight.mk" all
fi
