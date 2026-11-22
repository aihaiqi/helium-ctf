FROM debian:bookworm

ARG KERNEL_VERSION=6.6.1
ARG BUILD_JOBS=4

RUN apt-get update \
 && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
      bc bison build-essential ca-certificates flex libelf-dev libssl-dev \
      wget xz-utils kmod cpio rsync \
 && rm -rf /var/lib/apt/lists/*

WORKDIR /build
RUN wget -q https://cdn.kernel.org/pub/linux/kernel/v6.x/linux-${KERNEL_VERSION}.tar.xz \
 && tar -xf linux-${KERNEL_VERSION}.tar.xz \
 && rm linux-${KERNEL_VERSION}.tar.xz

WORKDIR /build/linux-${KERNEL_VERSION}
RUN make defconfig \
 && ./scripts/config --disable CONFIG_MODULES \
      --disable CONFIG_USER_NS \
      --disable CONFIG_NET_NS \
      --disable CONFIG_IO_URING \
      --disable CONFIG_BPF_SYSCALL \
      --disable CONFIG_USERFAULTFD \
      --disable CONFIG_PERF_EVENTS \
      --disable CONFIG_NETFILTER \
      --disable CONFIG_PACKET \
      --enable CONFIG_CRYPTO_USER_API \
      --enable CONFIG_CRYPTO_USER_API_AEAD \
      --enable CONFIG_CRYPTO_AEAD \
      --enable CONFIG_CRYPTO_AUTHENC \
      --enable CONFIG_CRYPTO_HMAC \
      --enable CONFIG_CRYPTO_SHA256 \
      --enable CONFIG_CRYPTO_AES \
      --enable CONFIG_CRYPTO_CBC \
      --enable CONFIG_CRYPTO_MANAGER \
      --enable CONFIG_DEVTMPFS \
      --enable CONFIG_DEVTMPFS_MOUNT \
      --enable CONFIG_VIRTIO \
      --enable CONFIG_VIRTIO_PCI \
      --enable CONFIG_VIRTIO_BLK \
      --enable CONFIG_VIRTIO_NET \
      --enable CONFIG_EXT4_FS \
      --enable CONFIG_BINFMT_ELF \
      --enable CONFIG_SERIAL_8250 \
      --enable CONFIG_SERIAL_8250_CONSOLE \
 && make olddefconfig \
 && make -j"${BUILD_JOBS}" bzImage \
 && mkdir -p /out \
 && cp arch/x86/boot/bzImage /out/bzImage

CMD ["/bin/true"]
