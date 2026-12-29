IMAGE := flux-builder
# ISO target adalah amd64. Di Mac Apple Silicon build berjalan lewat emulasi (lambat).
PLATFORM := linux/amd64

.PHONY: iso builder shell test smoke deb install-test boot-installed clean

builder:
	docker build --platform $(PLATFORM) -t $(IMAGE) build/

iso: builder
	docker run --rm --privileged --platform $(PLATFORM) -v $(PWD):/flux $(IMAGE)

shell: builder
	docker run --rm -it --privileged --platform $(PLATFORM) -v $(PWD):/flux --entrypoint bash $(IMAGE)

test:
	cd cli && PYTHONPATH=. python3 -m unittest discover -s tests -v

# Uji setiap perintah flux di rootfs Ubuntu 24.04 + paket Fluxa OS (Docker, TANPA membangun ISO)
smoke:
	docker build --platform $(PLATFORM) -f tests/rootfs/Dockerfile -t flux-rootfs .
	docker run --rm --platform $(PLATFORM) --cap-add NET_ADMIN --cap-add NET_RAW flux-rootfs

# Instalasi SUNGGUHAN ke disk virtual (BIOS + UEFI) di container privileged, lalu periksa hasilnya.
# Hasil: out/fluxa-bios.img dan out/fluxa-uefi.img (disk raw yang bisa di-boot). Tidak membangun ISO.
install-test:
	@if [ "$$(uname)" = Darwin ] && [ -z "$$FORCE" ]; then \
	  echo "install-test memakai loop device di container privileged; di Docker Desktop macOS ini membuat VM Docker crash."; \
	  echo "Jalankan di Linux (CI menjalankannya otomatis), atau FORCE=1 make install-test bila yakin."; exit 1; fi
	docker build --platform $(PLATFORM) -f tests/rootfs/Dockerfile -t flux-rootfs .
	docker build --platform $(PLATFORM) -f tests/install/Dockerfile -t flux-install-test .
	mkdir -p out
	docker run --rm --privileged --platform $(PLATFORM) -v /work -v $(PWD)/out:/out flux-install-test bios /out
	docker run --rm --privileged --platform $(PLATFORM) -v /work -v $(PWD)/out:/out flux-install-test uefi /out

# Boot disk hasil install-test di QEMU sampai login, lalu jalankan flux (butuh qemu-system-x86_64)
boot-installed:
	python3 tests/boot_installed.py out/fluxa-bios.img bios
	python3 tests/boot_installed.py out/fluxa-uefi.img uefi

# Paket .deb CLI flux (dibangun di container Ubuntu 24.04): out/flux_<versi>_all.deb
deb:
	docker run --rm --platform $(PLATFORM) -v $(PWD):/src -w /src ubuntu:24.04 packaging/build-deb.sh /src/out

clean:
	rm -rf out
