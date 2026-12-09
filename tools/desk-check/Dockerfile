FROM node:22-bookworm-slim@sha256:be979e5523c76fa4d5ca4ebd3099078f220aa47ec39c48ad5b5df9314debd6eb

LABEL org.opencontainers.image.source="https://github.com/loopfunder/kit-rooftop"
LABEL org.opencontainers.image.description="Minimal read-only non-root Tier-1 desk-check sandbox for loopfunder/kit-rooftop"
LABEL org.opencontainers.image.licenses="Apache-2.0"

ENV PYTHONDONTWRITEBYTECODE=1

RUN apt-get update \
    && apt-get install -y --no-install-recommends \
      python3 python3-numpy \
      libx11-6 libxi6 libxxf86vm1 libxfixes3 libxrender1 libxkbcommon0 \
      libsm6 libice6 libxext6 libgl1 libglx0 libegl1 libgomp1 \
      libfontconfig1 libfreetype6 \
    && rm -rf /var/lib/apt/lists/* \
    && groupadd -g 65532 deskcheck \
    && useradd -u 65532 -g 65532 -M -s /usr/sbin/nologin deskcheck

USER 65532:65532
