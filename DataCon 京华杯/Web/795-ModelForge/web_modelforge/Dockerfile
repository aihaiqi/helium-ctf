FROM python:3.11-slim-bookworm AS readflag-build
RUN apt-get update && apt-get install -y --no-install-recommends gcc libc6-dev \
    && rm -rf /var/lib/apt/lists/*
COPY readflag.c /readflag.c
RUN gcc -O2 -static -s -o /readflag /readflag.c

FROM python:3.11-slim-bookworm
LABEL maintainer="TPCTF"
ENV REFRESHED_AT=2026-11-17
ENV LANG=C.UTF-8

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

RUN printf 'Types: deb\nURIs: http://snapshot.debian.org/archive/debian/20261115T000000Z\nSuites: forky\nComponents: main\nTrusted: yes\nCheck-Valid-Until: no\n' > /etc/apt/sources.list.d/debian.sources \
    && rm -f /etc/apt/sources.list \
    && apt-get update && apt-get install -y --no-install-recommends \
      -o Dpkg::Options::="--force-overwrite" \
      ghostscript libgs10 libgs10-common libgs-common \
      util-linux ca-certificates \
      libssl3t64 libffi8 libsqlite3-0 zlib1g libbz2-1.0 liblzma5 \
      libreadline8t64 libuuid1 \
    && rm -rf /var/lib/apt/lists/* \
    && gs --version

COPY --from=readflag-build /readflag /readflag
WORKDIR /opt/modelforge
COPY requirements.txt ./requirements.txt
RUN pip install --no-cache-dir -r requirements.txt \
    && useradd --create-home --uid 10001 --shell /usr/sbin/nologin ctf

COPY app ./app
COPY start.sh /root/start.sh
COPY flag.sh /usr/bin/flag.sh
RUN chmod 0755 /root/start.sh \
    && chmod 0700 /usr/bin/flag.sh \
    && chown root:root /readflag \
    && chmod 4755 /readflag

ENV PORT=8080
EXPOSE 8080
CMD ["/root/start.sh"]
