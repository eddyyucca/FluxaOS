# Lingkungan uji instalasi SUNGGUHAN: rootfs Fluxa OS + kernel, berperan sebagai "sesi live" (/rofs).
# Dipakai tests/install_loop.sh (make install-test). Tidak membangun ISO.
FROM flux-rootfs
RUN apt-get update && apt-get install -y --no-install-recommends linux-image-generic initramfs-tools \
 && rm -rf /var/lib/apt/lists/*
COPY tests/install_loop.sh /usr/local/sbin/flux-install-test
RUN chmod +x /usr/local/sbin/flux-install-test
ENTRYPOINT ["/usr/local/sbin/flux-install-test"]
