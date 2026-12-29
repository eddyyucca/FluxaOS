# Rootfs uji Fluxa OS: paket dari config/package-lists + konfigurasi + paket flux .deb, TANPA live-build/ISO.
# Dipakai `make smoke` untuk membuktikan setiap perintah flux berjalan di lingkungan seperti sistem asli.
FROM --platform=linux/amd64 ubuntu:24.04
ENV DEBIAN_FRONTEND=noninteractive
COPY config/package-lists/flux.list.chroot /tmp/flux.list
RUN apt-get update \
 && grep -v -E '^\s*(#|$)' /tmp/flux.list > /tmp/pkgs \
 && xargs -a /tmp/pkgs apt-get install -y --no-install-recommends \
 && rm -rf /var/lib/apt/lists/*
COPY config/includes.chroot/ /
COPY VERSION LICENSE /src/
COPY cli/flux /src/cli/flux
COPY packaging /src/packaging
RUN /src/packaging/build-deb.sh /tmp/deb && dpkg -i /tmp/deb/flux_*_all.deb \
 && chmod +x /etc/update-motd.d/00-flux \
 && printf '\n# Fluxa OS\n[ -r /etc/profile.d/flux.sh ] && . /etc/profile.d/flux.sh\n' >> /etc/bash.bashrc \
 && useradd -m -s /bin/zsh -G sudo fluxa
COPY tests/smoke.sh /usr/local/sbin/flux-smoke
RUN chmod +x /usr/local/sbin/flux-smoke
CMD ["/usr/local/sbin/flux-smoke"]
