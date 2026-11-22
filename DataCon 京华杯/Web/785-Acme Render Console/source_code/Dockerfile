FROM node:22-bookworm-slim AS node-deps
WORKDIR /stage/app
COPY target/package.json target/package-lock.json ./
RUN npm ci --omit=dev --ignore-scripts

FROM debian:bookworm AS rootfs-build
RUN apt-get update \
 && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
      debootstrap e2fsprogs ca-certificates iproute2 passwd login python3 \
      libcap2-bin procps \
 && rm -rf /var/lib/apt/lists/*
RUN debootstrap --variant=minbase \
      --include=ca-certificates,iproute2,passwd,login,python3,libcap2-bin,procps \
      bookworm /rootfs http://deb.debian.org/debian

COPY --from=node-deps /usr/local/bin/node /rootfs/usr/local/bin/node
COPY --from=node-deps /stage/app/node_modules /rootfs/opt/app/node_modules
COPY target/package.json /rootfs/opt/app/package.json
COPY target/server.js /rootfs/opt/app/server.js
COPY target/init /rootfs/sbin/ctf-init

RUN chroot /rootfs /usr/sbin/useradd --create-home --uid 1001 --shell /bin/sh ctf \
 && chmod 0755 /rootfs/sbin/ctf-init \
 && find /rootfs -xdev -type f -perm /6000 ! -path /rootfs/usr/bin/su -exec chmod a-s {} + \
 && chmod 4755 /rootfs/usr/bin/su \
 && printf 'nameserver 10.0.2.3\n' > /rootfs/etc/resolv.conf \
 && truncate -s 1G /rootfs.ext4 \
 && mke2fs -q -F -t ext4 -d /rootfs /rootfs.ext4

FROM debian:bookworm-slim AS runtime
RUN apt-get update \
 && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
      qemu-system-x86 nginx gosu ca-certificates \
 && rm -rf /var/lib/apt/lists/*

RUN mkdir -p /opt/tpctf /answers && chmod 0755 /answers
COPY target/kernel/bzImage /opt/tpctf/bzImage
RUN echo 'd0f34c2c091976cb2c7cf670c63d5927b76ed284afbd744c86186882c97affcb  /opt/tpctf/bzImage' \
 | sha256sum -c -
COPY --from=rootfs-build /rootfs.ext4 /opt/tpctf/rootfs.ext4
COPY target/run-vm.sh /usr/local/bin/run-vm.sh
COPY nginx.conf /etc/nginx/nginx.conf
COPY start.sh /usr/local/bin/start.sh
COPY flag.sh /usr/local/bin/flag.sh
RUN chmod 0755 /usr/local/bin/run-vm.sh /usr/local/bin/start.sh /usr/local/bin/flag.sh \
 && nginx -t -q

EXPOSE 8080
CMD ["/usr/local/bin/start.sh"]
