FROM reference-bench-audit-python:20261126
USER root
RUN apt-get update && apt-get install -y --no-install-recommends make gcc libc6-dev gcc-riscv64-unknown-elf binutils-riscv64-unknown-elf qemu-system-misc gdb-multiarch git && rm -rf /var/lib/apt/lists/*
