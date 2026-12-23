# OpenSpeakers' PostgreSQL: the pinned pgvector image plus VectorChord, the index of the voiceprint
# table (`vchordrq`, migration 008). Copied from OpenProcessor's docker/postgres/Dockerfile (22193ec8e9,
# 2026-12-08), the shared Open* PostgreSQL image; only the title and the comments that named
# OpenProcessor files differ. claude-setup holds no canonical version yet.
#
# VectorChord is the maintained fork https://github.com/pgsty/vchord (release 1.5.0, 2026-11-24,
# AGPL-3.0-only, ATTRIBUTION.md). TensorChord's repository stopped at 1.1.1 and its image ships an older
# PostgreSQL 18 minor, and PGSTY publishes no image ("install the .deb package in your own image",
# https://vchord.pgsty.com/docs/vchord/getting-started/installation/). The method is Immich's
# (https://github.com/immich-app/base-images/blob/main/postgres/Dockerfile, read at 4a9a027, 2026-12-03):
# build on the pgvector project's image for the PostgreSQL major and add the fork's
# postgresql-<major>-vchord .deb.
#
# Differences from Immich, and why:
# * The package depends on the distribution's postgresql-18-pgvector, which this base does not register
#   (the pgvector image builds pgvector from source), so its files are unpacked with `dpkg-deb -x` rather
#   than installed with apt: no second pgvector build lands in the image. The final stage runs only
#   `apt-get upgrade` (below) with the pgdg packages held, for the Debian security fixes the pinned base predates.
# * The download is checked against the SHA-256 the release publishes
#   (postgresql-18-vchord_1.5.0-1_amd64.deb.sha256) with `sha256sum -c`, which works with BuildKit and with
#   the classic builder (`ADD --checksum` needs BuildKit).
# * The package is checked and unpacked in a first stage and only its library and extension files are
#   copied, so the final image holds no downloaded .deb in a lower layer.
# * The images are linux/amd64 only, so one package is pinned.
#
# The library must be preloaded ("Add vchord to shared_preload_libraries ... and restart"; without it
# CREATE EXTENSION stops with "vchord must be loaded via shared_preload_libraries"). The sample
# configuration that initdb copies is edited, so a server started from this image without a command
# (the compose service, a plain `docker run`, the CI database) preloads it.
#
# User: postgres from the start, numeric (999:999) so a runtime can tell it is not root. Started as
# root, the base's entrypoint would only chown the data folder and drop to postgres through gosu; the
# compose files mount a named volume, which Docker creates with the owner of /var/lib/postgresql
# (postgres), so there is nothing to chown. A host folder mounted there must belong to uid 999.
#
# gosu: the base's entrypoint calls gosu only when it starts as root, which this image never does, so
# the binary is removed (the base's gosu 1.19 is built with a Go whose standard library carries CVEs
# the release gate refuses). `docker run -u 0` on this image is not supported.
#
# CVE note: PostgreSQL 18.7 (the base digest, built 2026-11-12) carries the fix for CVE-2026-6460 that
# TensorChord's image lacks. The release scans this image with Trivy like every other published image.
ARG BASE=pgvector/pgvector:0.8.7-pg18-trixie@sha256:ab49524d18df7200b74ac9a475e1db6297fc1eb57da4c214c63d10ecc4b754fa

FROM ${BASE} AS vchord
SHELL ["/bin/bash", "-o", "pipefail", "-c"]
ARG VCHORD_VERSION=1.5.0
ARG VCHORD_SHA256=35f311f4015b82d8f375dbb93bbe6137c75618a69bb08bfcc019226c182ed99d
ADD https://github.com/pgsty/vchord/releases/download/${VCHORD_VERSION}/postgresql-18-vchord_${VCHORD_VERSION}-1_amd64.deb /tmp/vchord.deb
RUN echo "${VCHORD_SHA256}  /tmp/vchord.deb" | sha256sum -c - \
    && mkdir /out \
    && dpkg-deb -x /tmp/vchord.deb /out \
    && test -f /out/usr/lib/postgresql/18/lib/vchord.so \
    && test -f /out/usr/share/postgresql/18/extension/vchord.control

FROM ${BASE}
ARG VCHORD_VERSION=1.5.0
# Cache key for the OS package upgrade below: a release build passes a new value
# (`--build-arg OS_PACKAGES_REFRESH=<date>`), so a warm build cache re-runs the upgrade; the default
# keeps a plain build cached.
ARG OS_PACKAGES_REFRESH=initial
SHELL ["/bin/bash", "-o", "pipefail", "-c"]
# The base configures the pgdg apt repository, which carries newer builds of the server and of libpq (even
# libpq 19) than the pinned digest. A plain `apt-get upgrade` would replace the PostgreSQL build vchord was
# built against and add the new files in a second layer (+137 MB). Every package installed from pgdg is put
# on hold first (https://manpages.debian.org/trixie/apt/apt-mark.8.en.html: held packages are not
# upgraded), so the upgrade applies only the Debian security fixes (libc, openssl, krb5, zstd, zlib).
# locales and libc-l10n are data only, but they are upgraded with libc6 (about 20 MB more in the layer):
# scanners report glibc's CVEs on every package built from its source.
RUN echo "OS packages refresh: ${OS_PACKAGES_REFRESH}" \
    && dpkg-query -W -f='${Package} ${Version}\n' | awk '$2 ~ /pgdg/ {print $1}' | xargs -r apt-mark hold \
    && apt-mark showhold | grep -qx postgresql-18 \
    && apt-get update && apt-get upgrade -y --no-install-recommends \
    && rm -rf /var/lib/apt/lists/* /var/cache/debconf/*-old /var/log/apt /var/log/dpkg.log /var/log/alternatives.log \
    && apt-get clean \
    && rm /usr/local/bin/gosu
COPY --from=vchord /out/usr/lib/postgresql/18/lib/ /usr/lib/postgresql/18/lib/
COPY --from=vchord /out/usr/share/postgresql/18/extension/ /usr/share/postgresql/18/extension/
RUN sed -i "s/^#shared_preload_libraries = ''/shared_preload_libraries = 'vchord'/" \
        /usr/share/postgresql/postgresql.conf.sample \
    && grep -q "^shared_preload_libraries = 'vchord'" /usr/share/postgresql/postgresql.conf.sample

LABEL org.opencontainers.image.title="openspeakers-postgres" \
      org.opencontainers.image.description="PostgreSQL 18 with pgvector 0.8.7 and VectorChord (pgsty/vchord) ${VCHORD_VERSION}" \
      org.opencontainers.image.licenses="AGPL-3.0-or-later" \
      org.opencontainers.image.source="https://github.com/pgsty/vchord/tree/${VCHORD_VERSION}"

USER 999:999
