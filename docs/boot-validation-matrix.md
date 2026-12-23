# Boot validation matrix

This document records OpenSAN boot-validation evidence. It does not treat an implementation as a validation.

Commit under audit: `22ee906864dafae7778858f0a357cfc40120701f`.

The Ubuntu 24.04 live ISO and the Ubuntu 26.04 installer image are separate tracks. A result on one track is not evidence for the other.

## Evidence levels

| Level | Meaning |
| --- | --- |
| code | The behavior is present in the tree. No test of that behavior was found, or the only evidence is the source. |
| unit | A unit test exercised the behavior without booting the ISO. |
| QEMU | A guest boot of the ISO executed the path and the recorded hashes or serial markers support the result. |
| hardware | A physical machine executed the path. |
| unknown | The current tree does not establish the result. |

Allowed scenario results: `passed`, `failed`, `blocked`, `not-run`.

A missing ISO, a refused serial login, or an unbuilt image is `blocked` or `not-run`. It is not `passed`.

## Batch A scope

Batch A adds fixtures, unit tests, a pinned QEMU runner, and this matrix. It does not change production boot code, systemd dependencies, `export_refusal`, or duplicate `SANCONF` handling.

## Batch B scope

Batch B records an APT pin decision, fixes automatic `export_refusal`, rebuilds the 24.04 live ISO, and runs QEMU scenarios A–D. It does not change duplicate `SANCONF` handling, WebUI guest login tests, fio behavior, or the 26.04 installer track.

## Batch C scope

Batch C starts from the Batch B tree. It enumerates every `LABEL=SANCONF` device, refuses every candidate when more than one label is present, rebuilds the 24.04 live ISO, and runs QEMU scenarios A–L. It does not change WebUI behavior, the 26.04 installer track, hardware tests, automatic blank-disk formatting rules from Batch B, or iSCSI restoration except where an ambiguous `SANCONF` set must not be selected.

Commands:

```bash
sudo python3 live/boot-validation/fixtures.py
PYTHONPATH=live24/tui python3 -m unittest live24.tui.tests.test_sanconf live24.tui.tests.test_boot_validation -v
sudo live/boot-validation.sh
```

Commands:

```bash
sudo python3 live/boot-validation/fixtures.py
PYTHONPATH=live24/tui python3 -m unittest live24.tui.tests.test_boot_validation -v
sudo live/boot-validation.sh
```

The runner pins the ISO SHA-256 from `live/boot-validation/iso.sha256`, `SAN_ISO_SHA256`, or `dist/san-appliance-live-24.04-amd64.iso.sha256`. It refuses to boot if the pin is missing, if those pins disagree, or if the ISO bytes do not match the pin.

QEMU is started with `-boot order=d` so the live ISO is the boot device. A first scenario D attempt without that flag stopped in SeaBIOS at `Booting from Hard Disk...` and never reached the live guest. That attempt is not a passed scenario. The GPT disk hash stayed unchanged during the hang.

## Fixture sizes

| Fixture | Bytes |
| --- | --- |
| blank 511 MiB | 535822336 |
| blank 512 MiB | 536870912 |
| blank 513 MiB | 537919488 |
| GPT-partitioned disk | 537919488 |
| mounted-disk image | 537919488 |
| invalid SANCONF disks | 536870912 |

Blank-disk SHA-256 values are stable because those images are zeros. GPT, mounted, and `mkfs.ext4` fixtures receive a new filesystem or partition UUID on each build, so their SHA-256 values change when the fixtures are rebuilt. The runner writes the hashes of the current build to `dist/boot-validation/fixtures/manifest.json`.

Hashes from the Batch B fixture build used by the QEMU run:

| Fixture | Bytes | SHA-256 |
| --- | --- | --- |
| blank-511 | 535822336 | `6a28ee8f7006a08e2dcf3b74eb16c45203e3abed63c8a985dc44bd3d3fec9d85` |
| blank-512 | 536870912 | `9acca8e8c22201155389f65abbf6bc9723edc7384ead80503839f49dcc56d767` |
| blank-513 | 537919488 | recorded in the fixture manifest |
| gpt-513 | 537919488 | `1f715b8d41a64e758a030d0a984b933e1f40b0d459af249cb6949bd9abdb25d9` |

The mounted-disk fixture is a GPT disk with an ext4 partition labeled `SANMOUNT`. Mounting that partition is a later guest step. Batch B does not boot that fixture.

Hashes from the Batch C fixture build used by the QEMU run:

| Fixture | Bytes | SHA-256 |
| --- | --- | --- |
| blank-511 | 535822336 | `6a28ee8f7006a08e2dcf3b74eb16c45203e3abed63c8a985dc44bd3d3fec9d85` |
| blank-512 | 536870912 | `9acca8e8c22201155389f65abbf6bc9723edc7384ead80503839f49dcc56d767` |
| gpt-513 | 537919488 | `d0e305f90ff9c5d85fe1a400dbcb525b8c224e083169a447d70ee60696be3b10` |
| mounted-513 | 537919488 | `2f8d5ee20a384775c79dc01121285dc82f24a5f95dbedf44dfe6f982a89e1068` |
| sanconf-valid-a | 536870912 | `f68384ff1c0249693b739c485c6dc8b6e31cfbf4f8a159a0ecfd2d0c962d1a00` |
| sanconf-valid-b | 536870912 | `ef684a2c5b27b9acb2e881b9645415ce9403014242a0e050df18ae9204fdb46d` |
| sanconf-missing-label | 536870912 | `d92c27cd69ae925230c478d7dcb1448118ab9f11a450d1baef7c5ba6df0f0795` |
| sanconf-truncated-chosen | 536870912 | `7c88cfd46905a6fcce53e9ed97672a29d84bdf4eead89540e3bfb4c5983f9dcb` |
| sanconf-version-1 | 536870912 | `f1795e77cbf2d13c338b0591a128a9e9e20d87fb1df60de0959bce2702d6a2d5` |
| sanconf-serial-mismatch | 536870912 | `3330fe213fc058ef3c4e3a9f3b365a318d791af3af45ce08088e2bbcef74a941` |
| sanconf-invalid-exports | 536870912 | `979faf70caa35a9e7de0d6b58d51b6c7ed396b9bca182283171cd632aeab0001` |

## APT pin decision

The decision is in `docs/apt-pin-decision-2026-12-21.md`. `live/apt-pins.sha256` was not rewritten.

| Suite | Previous hash | Accepted hash | Decision |
| --- | --- | --- | --- |
| noble | `cdb2f31d809f589719a53c6ad15f255b27569c4059542ada282aaa21b8e164b0` | unchanged | no new decision line |
| noble-updates | `10dc47ad967e0513d877e0d55621c7393568894c4dbba1049232251630cb43c7` | `d71ab8f05fcdcf799ad9cc912e53a48c7aff0557624df08172f614b6bbfab26c` | accepted in `live/apt-decisions.txt` |
| noble-security | `a3849ffa5d069c5a6cc929dc55e1fd946aff6e3da4f97d88f20059b6b7d6d203` | `df87ee63b43c05b0f26fb0ed088a37e9b7e927ee667d4c3934e399ded20470f5` | accepted in `live/apt-decisions.txt` |

The previous `noble-updates` and `noble-security` InRelease files were obtained from the Ubuntu snapshot `20261127T150000Z`. The pin guarantees the signed InRelease hash and the `Packages.gz` object named by that file. It does not make the ISO bit-reproducible.

`live/rootfs/usr/share/san/kernel-pin` is `6.8.0-155.155`, matching the newest 6.8 image in the accepted archives.

Batch C recorded a later `noble-security` decision in `docs/apt-pin-decision-2026-12-21-batch-c.md`. `live/apt-pins.sha256` was still not rewritten. The accepted `noble-security` hash is `3956a6dcea5b9a641cc7452c0a7618001ffd1c299f52ca9b03dfe90568f790d2`. `noble` and `noble-updates` stayed at the Batch B hashes. The kernel pin stayed `6.8.0-155.155`.

## ISO

Batch B ISO, used by Batch B scenarios A–D:

| Field | Value |
| --- | --- |
| Path | `dist/san-appliance-live-24.04-amd64.iso` |
| SHA-256 | `316a0d3f3a7c83bc5a45d856f54c5e686b95b51f51a9d518d1b5ee4eae854db0` |
| Kernel | `6.8.0-155-generic` |
| Built at | 2026-12-21T09:54:38Z |
| Bit-reproducible | false |
| Host QEMU | QEMU emulator version 8.2.2 (Debian 1:8.2.2+ds-0ubuntu1.20) |
| Acceleration | TCG; `/dev/kvm` was absent |

The Batch B ISO contains the Batch B `export_refusal` checks. The image metadata records `git_dirty: true` because the ISO was built from the uncommitted Batch B tree on top of Batch A commit `f431fe7`.

Batch C ISO, used by Batch C scenarios A–L:

| Field | Value |
| --- | --- |
| Path | `dist/san-appliance-live-24.04-amd64.iso` |
| SHA-256 | `f09bd917b3ab08e8568ec9f8a3a3183b08f1a91cbe9e71a7068f6562bd425d0b` |
| Kernel | `6.8.0-155-generic` |
| Built at | 2026-12-21T13:20:31Z |
| Bit-reproducible | false |
| Host QEMU | QEMU emulator version 8.2.2 (Debian 1:8.2.2+ds-0ubuntu1.20) |
| Acceleration | TCG; `/dev/kvm` was absent |

The Batch C ISO contains `sanconf.py` and `san-fixture-mount`. The image metadata records `git_commit` `e0b01f5aa0e9e7274fad92b4d5b206770d201e0c` and `git_dirty: true` because the ISO was built from the uncommitted Batch C tree on top of Batch B.

## 24.04 live matrix

| Behavior | Level | Batch C result |
| --- | --- | --- |
| `format_refusal` rejects exactly 511 MiB | unit | passed |
| `format_refusal` accepts exactly 512 MiB and 513 MiB blank disks | unit | passed |
| Boot disk refusal | unit | passed |
| Mounted disk refusal | unit | passed |
| Holder and active refusal | unit | passed |
| Partition-device refusal | unit | passed |
| GPT and DOS signature refusal for format | unit | passed |
| `pick_data_disk` chooses the largest eligible blank disk | unit | passed |
| `ensure_recorded` with an empty initiator list creates no export | unit | passed |
| GPT whole disk refused by `export_refusal` | unit | passed |
| DOS/MBR whole disk refused by `export_refusal` | unit | passed |
| Filesystem, unreadable signature, missing partition-table probe refused by `export_refusal` | unit | passed |
| Automatic format of a blank disk of at least 512 MiB | QEMU | scenario B passed |
| 511 MiB blank disk remains unchanged across an ISO boot | QEMU | scenario A passed |
| Diagnostic mode leaves a 512 MiB blank disk unchanged | QEMU | scenario C passed |
| GPT-partitioned disk remains unchanged across an ISO boot | QEMU | scenario D passed |
| Zero `SANCONF` candidates | unit | passed |
| One `SANCONF` candidate continues identity validation | unit | passed |
| Two `SANCONF` candidates are ambiguous and none is selected | unit | passed |
| One valid and one invalid `SANCONF` candidate remain ambiguous | unit | passed |
| Duplicate labels with different serials | unit | passed |
| Duplicate labels with identical metadata | unit | passed |
| Duplicate `SANCONF` labels refuse every candidate | QEMU | scenario E passed |
| Truncated `chosen.json` enters diagnostic and is not accepted | QEMU | scenario F passed |
| `chosen.json` version 1 enters diagnostic and is not accepted | QEMU | scenario G passed |
| Serial mismatch enters diagnostic and is not accepted | QEMU | scenario H passed |
| Invalid `exports.json` is accepted as a medium, then diagnostic, no export | QEMU | scenario I passed |
| Missing `SANCONF` label is absent, not diagnostic | QEMU | scenario J passed |
| Mounted disk unchanged across an ISO boot | QEMU | scenario K passed |
| Missing iSCSI initiator creates no export | QEMU | scenario L passed on the layout-fix ISO: data-disk hash unchanged, no export |
| Missing initiator leaves a new layout pending | unit | passed |
| Recorded layout is left for restore without an initiator | unit | passed |
| Seen initiator still records a new layout | unit | passed |
| Configured export restored without a client, then initiator reconnect | QEMU | scenario M passed |
| Optional service failure leaves iSCSI restored | unknown | not in Batch C |
| WebUI loopback, roles, lockout, HTTPS | unit | Node unit tests were not re-run in Batch C; guest validation `blocked` |
| WebUI one-time serial password | code | guest WebUI login `blocked` |
| TUI curses screens | unknown | not driven |
| Hardware boot | unknown | not-run |
| Initiator-present first automatic export | QEMU | historical scenario N `blocked` on ISO `9b8762a0…`; N2 `passed` on ISO `b4584036…` |

## Batch B QEMU scenarios

ISO SHA-256 for every scenario: `316a0d3f3a7c83bc5a45d856f54c5e686b95b51f51a9d518d1b5ee4eae854db0`.

Serial login was used only to read LIO, mdadm, LVM, and LUKS state. The one-time password is redacted in the stored serial logs. That login is not WebUI guest validation.

| Scenario | Result | Pre-boot SHA-256 | Post-boot SHA-256 | SANCONF | Serial log |
| --- | --- | --- | --- | --- | --- |
| A. 511 MiB blank disk remains unchanged | passed | `6a28ee8f7006a08e2dcf3b74eb16c45203e3abed63c8a985dc44bd3d3fec9d85` | `6a28ee8f7006a08e2dcf3b74eb16c45203e3abed63c8a985dc44bd3d3fec9d85` | absent | `dist/boot-validation/blank-511-unchanged/serial.log` |
| B. 512 MiB blank disk receives SANCONF | passed | `9acca8e8c22201155389f65abbf6bc9723edc7384ead80503839f49dcc56d767` | `df55f88f24a22449eecbeff88b9981f64f8e505f51962c6fa16e70ba0e441808` | ext4 label `SANCONF`, `chosen.json` version 2 | `dist/boot-validation/blank-512-receives-sanconf/serial.log` |
| C. diagnostic mode with a 512 MiB blank disk leaves it unchanged | passed | `9acca8e8c22201155389f65abbf6bc9723edc7384ead80503839f49dcc56d767` | `9acca8e8c22201155389f65abbf6bc9723edc7384ead80503839f49dcc56d767` | absent | `dist/boot-validation/diagnostic-512-unchanged/serial.log` |
| D. GPT-partitioned disk remains unchanged | passed | `1f715b8d41a64e758a030d0a984b933e1f40b0d459af249cb6949bd9abdb25d9` | `1f715b8d41a64e758a030d0a984b933e1f40b0d459af249cb6949bd9abdb25d9` | absent | `dist/boot-validation/gpt-partitioned-unchanged/serial.log` |

Scenario B guest `lsblk` showed `vda` as `ext4` labeled `SANCONF`. `chosen.json` names `/dev/disk/by-id/virtio-blank512`, serial `blank512`, size `536870912`.

Scenario D guest `lsblk` showed `vda` with partition `vda1`. Serial output included `aucun disque de données libre` and `aucun support de conf choisi : rien n'est exporté`. Guest LIO target list was `none`. `target_core_mod` was absent.

Across A–D, guest `/proc/mdstat` had no active arrays, `pvs` printed no volumes, and no LUKS mapping was present. Scenario C's stored `lvm` field also contains unrelated `san-portal-follow` serial lines; the guest disk listing still showed a blank `vda`.

QEMU commands:

```text
qemu-system-x86_64 -machine pc,accel=kvm:tcg -cpu max -m 2048 -smp 2 -display none -no-reboot -boot order=d -cdrom /agent/repos/san-appliance/dist/san-appliance-live-24.04-amd64.iso -drive file=/agent/repos/san-appliance/dist/boot-validation/blank-511-unchanged/disk.raw,if=none,id=blank511,format=raw,cache=writethrough -device virtio-blk-pci,drive=blank511,serial=blank511,addr=0x5 -netdev user,id=admin,restrict=on,net=192.168.10.0/24 -device virtio-net-pci,netdev=admin,mac=52:54:00:aa:00:01,addr=0x3 -netdev user,id=stor,restrict=on,net=10.1.0.0/24 -device virtio-net-pci,netdev=stor,mac=52:54:00:aa:00:02,addr=0x4 -serial tcp:127.0.0.1:4811,server=on,wait=off -monitor tcp:127.0.0.1:4812,server=on,wait=off
```

Scenario B used the same command with `blank-512-receives-sanconf/disk.raw`, serial `blank512`, and ports 4821/4822. Scenario C used `diagnostic-512-unchanged/disk.raw`, serial `blank512`, and ports 4831/4832. Scenario D used `gpt-partitioned-unchanged/disk.raw`, serial `gpt513`, and ports 4841/4842.

## Batch C QEMU scenarios

ISO SHA-256 for every Batch C scenario: `f09bd917b3ab08e8568ec9f8a3a3183b08f1a91cbe9e71a7068f6562bd425d0b`.

Serial login was used only to read LIO, mdadm, LVM, LUKS, mode, medium state, mounts, and alerts. The one-time password is redacted in the stored serial logs. That login is not WebUI guest validation.

| Scenario | Result | Diagnostic | Medium accepted | Export | Serial log |
| --- | --- | --- | --- | --- | --- |
| A. 511 MiB blank disk remains unchanged | passed | no | no | none | `dist/boot-validation/blank-511-unchanged/serial.log` |
| B. 512 MiB blank disk receives SANCONF | passed | not inspected | not inspected | not inspected | `dist/boot-validation/blank-512-receives-sanconf/serial.log` |
| C. diagnostic mode with a 512 MiB blank disk leaves it unchanged | passed | yes | no | none | `dist/boot-validation/diagnostic-512-unchanged/serial.log` |
| D. GPT-partitioned disk remains unchanged | passed | not inspected | not inspected | not inspected | `dist/boot-validation/gpt-partitioned-unchanged/serial.log` |
| E. two valid SANCONF disks are ambiguous | passed | no | no | none | `dist/boot-validation/duplicate-sanconf-ambiguous/serial.log` |
| F. truncated `chosen.json` | passed | yes | no | none | `dist/boot-validation/sanconf-truncated-chosen/serial.log` |
| G. `chosen.json` version 1 | passed | yes | no | none | `dist/boot-validation/sanconf-version-1/serial.log` |
| H. serial mismatch | passed | yes | no | none | `dist/boot-validation/sanconf-serial-mismatch/serial.log` |
| I. invalid `exports.json` | passed | yes | yes, then diagnostic | none | `dist/boot-validation/sanconf-invalid-exports/serial.log` |
| J. missing SANCONF label | passed | no | no | none | `dist/boot-validation/sanconf-missing-label/serial.log` |
| K. mounted 513 MiB disk remains unchanged | passed | no | no | none | `dist/boot-validation/mounted-disk-unchanged/serial.log` |
| L. valid medium, no initiator | failed | no | yes | none | `dist/boot-validation/missing-initiator-no-export/serial.log` |

Scenario A–D hashes on the Batch C ISO:

| Scenario | Pre-boot SHA-256 | Post-boot SHA-256 |
| --- | --- | --- |
| A | `6a28ee8f7006a08e2dcf3b74eb16c45203e3abed63c8a985dc44bd3d3fec9d85` | same |
| B | `9acca8e8c22201155389f65abbf6bc9723edc7384ead80503839f49dcc56d767` | `e751408a3d987371a223f437eeba8085ed7f0b7c158294de820d91c4af34cf87` |
| C | `9acca8e8c22201155389f65abbf6bc9723edc7384ead80503839f49dcc56d767` | same |
| D | `d0e305f90ff9c5d85fe1a400dbcb525b8c224e083169a447d70ee60696be3b10` | same |

Scenario E attached `sanconf-valid-a` with serial `sancona` and `sanconf-valid-b` with serial `sanconb`. Both hashes stayed unchanged. Guest medium state was `ambiguous`. Serial output included `plusieurs supports étiquetés SANCONF` with both paths, by-id names, and serials. Neither disk was mounted. LIO was `none`. `target_core_mod` was absent. Mode stayed `live`.

Scenarios F, G, and H left the fixture hash unchanged, entered diagnostic, refused the medium, and created no export. Scenario F reason: `support de conf illisible`. Scenario G reason: `version de support refusée`. Scenario H reason: `support de conf : série différente`.

Scenario I accepted the medium because `chosen.json` and identity were valid, mounted it read-write, then entered diagnostic because `exports.json` was unreadable. The fixture hash changed from `979faf70caa35a9e7de0d6b58d51b6c7ed396b9bca182283171cd632aeab0001` to `242b6ff9d6ba3a8d567d66ef15777f942fc967492fb78468380a496aa5aa9f10`. LIO stayed `none`.

Scenario J treated the unlabeled ext4 disk as absent: `aucun support étiqueté SANCONF`. Diagnostic was not entered. The hash stayed unchanged. Auto-boot refused the disk as `disque non vierge`.

Scenario K booted the fixture-mount GRUB entry. Serial output included `san-fixture: mounted /dev/vda1 on /mnt/san-fixture`. The whole-disk hash stayed `2f8d5ee20a384775c79dc01121285dc82f24a5f95dbedf44dfe6f982a89e1068`. No `SANCONF` label was written. The refusal was `disque occupé`. No export was created.

Scenario L accepted `sanconf-valid-a` and recorded `export en attente : aucun initiateur vu`. LIO was `none` and `target_core_mod` was absent. The accepted medium hash changed because it was mounted read-write. The blank data disk hash changed from `9acca8e8c22201155389f65abbf6bc9723edc7384ead80503839f49dcc56d767` to `d1bb4214435a85b8fa3d84b0dbaf32997b11c6ccb7155717b7555165cb32e775` and became an LVM2 member of `sanvg`. That data-disk mutation is why L failed. Batch C did not change automatic LVM layout.

## Layout decision and first LVM write

The failed L boot on ISO `f09bd917b3ab08e8568ec9f8a3a3183b08f1a91cbe9e71a7068f6562bd425d0b` showed two different units.

`san-auto-boot` only plans layout counts. It does not pass `create_layout`, so it does not write LVM.

`san-auto-layout` calls `ensure_recorded`. That function decides a new layout and writes `raid.json` and `lvm.json`. `_auto_layout` then runs `layout_commands`: `pvcreate`, `vgcreate`, and `lvcreate`. That is the first LVM write, and it is automatic creation of a new layout.

`san-raid` only assembles arrays already recorded in `raid.json`. On L it assembled nothing.

`san-lvm` only activates groups already recorded in `lvm.json`. On the failed L boot it activated `sanvg` after `san-auto-layout` had already created it.

`san-restore-boot` restores iSCSI from an existing `exports.json`. On L it skipped because `exports.json` was absent. Restoration of an existing layout is a different path from automatic creation.

The layout-fix keeps a new layout pending when the medium is accepted, both layout files are absent, and no initiator has been seen. It does not write `raid.json` or `lvm.json`, so `san-raid` and `san-lvm` have nothing to assemble or activate. An already recorded layout is left in place for restore. `san-restore-boot` has no new global guard.

## Layout-fix ISO

| Field | Value |
| --- | --- |
| Path | `dist/san-appliance-live-24.04-amd64.iso` |
| SHA-256 | `9b8762a050dafcc62a887cb46a9ece5c057a2e950a513a5eceb1457f29244e5e` |
| Kernel | `6.8.0-155-generic` |
| Built at | 2026-12-21T15:58:52Z |
| Bit-reproducible | false |
| Host QEMU | QEMU emulator version 8.2.2 (Debian 1:8.2.2+ds-0ubuntu1.20) |
| Acceleration | TCG; `/dev/kvm` was absent |

The image metadata records `git_commit` `921ec9242be96972c77bfb4261f6905ce42bde58` and `git_dirty: true` because the ISO was built from the uncommitted layout-fix tree on top of Batch C. `live/apt-pins.sha256` was not rewritten. The later `noble-updates` and `noble-security` hashes are recorded in `docs/apt-pin-decision-2026-12-21-batch-c-lvm.md`.

## Layout-fix QEMU scenarios

ISO SHA-256 for every scenario below: `9b8762a050dafcc62a887cb46a9ece5c057a2e950a513a5eceb1457f29244e5e`.

The L assertion was not weakened. The data disk must keep the same SHA-256, receive no `SANCONF`, no `LVM2_member`, and no `linux_raid_member`, show no PV/VG/LV and no RAID in the guest, create no LUN, and print `layout en attente : aucun initiateur vu`. The accepted `SANCONF` hash is measured separately because that medium is mounted read-write.

| Scenario | Result | Data or fixture hash | SANCONF hash |
| --- | --- | --- | --- |
| A | passed | `6a28ee8f7006a08e2dcf3b74eb16c45203e3abed63c8a985dc44bd3d3fec9d85` unchanged | absent |
| B | passed | blank disk became SANCONF | `9acca8e8c22201155389f65abbf6bc9723edc7384ead80503839f49dcc56d767` → `e19e9a638a3319f247bb8d3f9a39d41be9e66b1835f03a2c66c0abc5e05ce686` |
| C | passed | `9acca8e8c22201155389f65abbf6bc9723edc7384ead80503839f49dcc56d767` unchanged | absent |
| D | passed | `ab3478fc8c6eb79c541c08cdfa8eb0aaadfc8d6d4386c99673685af7d60c28bf` unchanged | absent |
| E | passed | both SANCONF disks unchanged | `3cd20a3b9db45e0cc2802d7c78a369ad90d450a62d9d32ef162a59246a8279c0` and `5c50cec60394578181f55db19fe1c2631dbf43ec8517766b86eb9bc244f4b164` |
| F | passed | unchanged | `4cbfb91ab154abe4e49ce13da29277de9160ccfcf7a249745cf4dbac1c80197d` |
| G | passed | unchanged | `ef087a92844fbccf4c3ed1531276c65fc4293f3874b6987347411e7f3eed3d14` |
| H | passed | unchanged | `22e16e8c840db99de090976adf6cfc4d98d613ae7d016ae33c9a4b339a74901c` |
| I | passed | medium accepted, then diagnostic | `35f73e1026c61e22ee4cb0319ea4a8ca31364e209069c7cd4f8c20230da4240b` → `ed73b240f24a242cfc8bfbd9c04013aae0c00baeecbd0baa44760bb827267d02` |
| J | passed | unchanged | absent |
| K | passed | `ce053e88ff91b9c9ace5a49cd41707ac31d2e797f407d6118ba4837b764ea832` unchanged | absent |
| L | passed | data `9acca8e8c22201155389f65abbf6bc9723edc7384ead80503839f49dcc56d767` unchanged | `3cd20a3b9db45e0cc2802d7c78a369ad90d450a62d9d32ef162a59246a8279c0` → `af5c3c3b443d8527aecc61a990d593299d6301d78f1338fc74fa8107f2ef4922` |
| M | passed | restore-data `35a37563c4492bbf5a84ae6614be3ea44f9d129c63058f88c72df64039700401` unchanged | `9ae45418529f1566d134ef48e1f94f07a2281567716253847d7eaa4a0f78bf3a` → `b76748f5be984b3c663f515a9494bad5e881edae71b8903e794428e962ef7a64` |

Scenario L guest state: `vdb` stayed a blank disk, `pvs` printed nothing, `/proc/mdstat` had no active array, LIO was `none`, and `san-lvm` activated no group. Serial output included `layout en attente : aucun initiateur vu`.

Scenario M restored `iqn.2026-11.local.san:disk0` with no client connected at boot. `san-lvm` activated the recorded `sanvg`. A second live guest then logged in as the authorized initiator and read `OPENSAN-WITNESS-RESTORE-2026`. `san-chap-rotate` had already replaced the boot-time CHAP secret because no session was present; the runner used the current guest secret and did not store it in evidence. This restore-and-reconnect boot does not validate first automatic export with an initiator present.

## Scenario N scope

The first scenario N run started from the layout-fix tree and ISO `9b8762a050dafcc62a887cb46a9ece5c057a2e950a513a5eceb1457f29244e5e`. It did not change product boot code. The runner presents a real initiator on the storage socket before the appliance boot continues. It does not write `seen-initiators` and does not create a LUN by hand.

The later network-bootstrap lot keeps the same 24.04 live track. It applies storage addresses after an accepted `SANCONF`, even when `exports.json` is absent, then discovers initiators through the production path. Invalid or ambiguous media still do not apply storage configuration. Diagnostic mode still creates neither layout nor export. A recorded export still restores without a connected initiator. `san-restore-boot` has no global no-initiator guard.

The success criterion for N2 is that the authorized initiator writes and rereads `OPENSAN-WITNESS-FIRST-EXPORT-2026` on the automatically created LUN, and that a reboot restores the same export.

## Scenario N QEMU result

ISO SHA-256: `9b8762a050dafcc62a887cb46a9ece5c057a2e950a513a5eceb1457f29244e5e`.

| Scenario | Result | Data hash | SANCONF hash |
| --- | --- | --- | --- |
| N. first automatic export, initiator present | blocked | `9acca8e8c22201155389f65abbf6bc9723edc7384ead80503839f49dcc56d767` unchanged | `3cd20a3b9db45e0cc2802d7c78a369ad90d450a62d9d32ef162a59246a8279c0` → `27e7387d2c42c9e85a49d26e2781fd778ab4b00594b3b678eea4cdbfbddc1370` |

The appliance QEMU was paused until the initiator guest was live, logged in, addressed as `10.1.0.20/24` on the storage NIC, and probing `10.1.0.10:3260`. The initiator IQN was `iqn.2026-11.local.client:host`. Discovery recorded `iscsiadm: cannot make connection to 10.1.0.10: No route to host`. A later ping from the initiator also failed.

On the appliance, `sanconf-valid-a` was accepted. `seen-initiators` was absent. `dmesg` contained no IQN. `/run/san/auto-boot.json` recorded `"initiators": []`. Alerts included `export en attente : aucun initiateur vu` and `layout en attente : aucun initiateur vu`. `raid.json`, `lvm.json`, and `exports.json` stayed absent. Guest `pvs` printed nothing, LIO was `none`, and `target_core_mod` was absent. Both `ens3` and `ens4` were `DOWN`, and `10.1.0.10` was not present.

The stop is detection. Automatic layout creation and automatic export were not reached, so the witness write/reread was not attempted. Scenario M still does not validate this first automatic export.

On that ISO, `san-net-apply` returned without applying addresses when `exports.json` was absent. That missing storage address is the recorded precondition failure. It is not evidence that first automatic export works.

## Network-bootstrap QEMU scenarios

ISO SHA-256 for N0, N1, N2, and the re-run regressions: `b4584036c31446dfb8f8557716cf2dffa6cf37c8fc39c215efe5a1336245b2b3`.

The image metadata records kernel `6.8.0-163-generic`, `git_commit` `c33c16222800fc29977e6dbe9e6802c158ade235`, and `git_dirty: true` because the ISO was built from the uncommitted network-bootstrap tree. QEMU was `8.2.2` on TCG. The ISO is not bit-reproducible.

| Scenario | Result | Data hash | SANCONF hash |
| --- | --- | --- | --- |
| N0. SANCONF accepted, network before export | passed | `9acca8e8c22201155389f65abbf6bc9723edc7384ead80503839f49dcc56d767` unchanged | `3cd20a3b9db45e0cc2802d7c78a369ad90d450a62d9d32ef162a59246a8279c0` → `a979b5f6c795c94293ebf7164645079647facd683e84c7956266b6dbfc046892` |
| N1. initiator discovery without mutation | passed | `9acca8e8c22201155389f65abbf6bc9723edc7384ead80503839f49dcc56d767` unchanged | `3cd20a3b9db45e0cc2802d7c78a369ad90d450a62d9d32ef162a59246a8279c0` → `69ee7e996d81e85982d7ac244b56226ba82ef63200177d5f2355b7cf3b9ee511` |
| N2. first automatic export, initiator present | passed | `9acca8e8c22201155389f65abbf6bc9723edc7384ead80503839f49dcc56d767` → `e397f6c514bcd52954af644cd3c30135fa21ff47b2ca3b30cffbbc683b054f32` | `3cd20a3b9db45e0cc2802d7c78a369ad90d450a62d9d32ef162a59246a8279c0` → `c8f5098d250a4ca0334e33690f05b8341cf129b03cb2c86793c97eaed14c9b8e` |
| B | passed | blank disk became SANCONF `a21044e7826a3722d81f61bfbbf82a4c3a9d27ab9dae24ded8e53fe0b81df54a` | same as data hash |
| E | passed | both SANCONF disks unchanged | `3cd20a3b9db45e0cc2802d7c78a369ad90d450a62d9d32ef162a59246a8279c0` and `5c50cec60394578181f55db19fe1c2631dbf43ec8517766b86eb9bc244f4b164` |
| F | passed | unchanged | `4cbfb91ab154abe4e49ce13da29277de9160ccfcf7a249745cf4dbac1c80197d` |
| G | passed | unchanged | `ef087a92844fbccf4c3ed1531276c65fc4293f3874b6987347411e7f3eed3d14` |
| H | passed | unchanged | `22e16e8c840db99de090976adf6cfc4d98d613ae7d016ae33c9a4b339a74901c` |
| I | passed | medium accepted, then diagnostic | `35f73e1026c61e22ee4cb0319ea4a8ca31364e209069c7cd4f8c20230da4240b` → `b2b07a136f88a8c5ff3ea969476c62dd813562ab8986de60a5d70150493a30a5` |
| K | passed | `ce053e88ff91b9c9ace5a49cd41707ac31d2e797f407d6118ba4837b764ea832` unchanged | absent |
| L | passed | data `9acca8e8c22201155389f65abbf6bc9723edc7384ead80503839f49dcc56d767` unchanged | `3cd20a3b9db45e0cc2802d7c78a369ad90d450a62d9d32ef162a59246a8279c0` → `33d858d3ebcc63b2676a8c4caa67de0497f16bba307566fbd870840d0298d9a5` |
| M | passed | restore-data `35a37563c4492bbf5a84ae6614be3ea44f9d129c63058f88c72df64039700401` unchanged | `9ae45418529f1566d134ef48e1f94f07a2281567716253847d7eaa4a0f78bf3a` → `88c3c87aa5eb666794282ebcc1790aedd02f3c52efe9b41b13d361b6a1cadc0f` |

N0: `san-net-apply` printed `support accepté`, `réseau appliqué (network.json)`, and `réseau prêt`. `ens3` received `192.168.10.10/24` and `ens4` received `10.1.0.10/24`. `san-discover` printed `découverte lancée 10.1.0.10`. `exports.json`, `raid.json`, and `lvm.json` stayed absent. LIO was `none`. The data disk hash stayed the blank-disk hash.

N1: the same network came up. `seen-initiators` and `/run/san/auto-boot.json` contained `iqn.2026-11.local.client:host`. The runner did not inject that IQN. Discovery created neither layout nor export. The data disk hash stayed unchanged. LIO was `none`.

N2: the first boot recorded the initiator and left layout pending. The next boot created `sanvg` on the data disk, wrote `raid.json`, `lvm.json`, and `exports.json`, opened the crypt mapper, and exported `iqn.2026-11.local.san:disk0`. The initiator logged in, wrote `OPENSAN-WITNESS-FIRST-EXPORT-2026`, and reread the same witness. After reboot, the same target was restored and the witness was reread again. `san-lvm` still logged `volume actif refusé` because the VG was already active from layout creation; restore itself exported the target. `san-snapshot` refused the crypt-held LV. Those alerts did not prevent login or witness reread.

L still printed `layout en attente : aucun initiateur vu` and left the data disk unchanged. M restored the recorded export with no client at boot, then the initiator reconnected and reread `OPENSAN-WITNESS-RESTORE-2026`.

Serial logs: `dist/boot-validation/sanconf-network-before-export/serial.log`, `dist/boot-validation/initiator-discovery-without-mutation/serial.log`, `dist/boot-validation/first-automatic-export-initiator-present/serial.log`, and `dist/boot-validation/first-export-initiator/serial.log`. These QEMU results are attached to ISO `b4584036c31446dfb8f8557716cf2dffa6cf37c8fc39c215efe5a1336245b2b3`. They are not GitHub CI and not hardware validation.

`PYTHONPATH=live24/tui python3 -m unittest live24.tui.tests.test_sanconf live24.tui.tests.test_boot_validation -v` passed 40 tests after the network-bootstrap, discovery, and crypt-held restore tests were added.

QEMU command for scenario E:

```text
qemu-system-x86_64 -machine pc,accel=kvm:tcg -cpu max -m 2048 -smp 2 -display none -no-reboot -boot order=d -cdrom /agent/repos/san-appliance/dist/san-appliance-live-24.04-amd64.iso -drive file=/agent/repos/san-appliance/dist/boot-validation/duplicate-sanconf-ambiguous/disk.raw,if=none,id=sancona,format=raw,cache=writethrough -device virtio-blk-pci,drive=sancona,serial=sancona,addr=0x5 -drive file=/agent/repos/san-appliance/dist/boot-validation/duplicate-sanconf-ambiguous/disk1.raw,if=none,id=sanconb,format=raw,cache=writethrough -device virtio-blk-pci,drive=sanconb,serial=sanconb,addr=0x6 -netdev user,id=admin,restrict=on,net=192.168.10.0/24 -device virtio-net-pci,netdev=admin,mac=52:54:00:aa:00:01,addr=0x3 -netdev user,id=stor,restrict=on,net=10.1.0.0/24 -device virtio-net-pci,netdev=stor,mac=52:54:00:aa:00:02,addr=0x4 -serial tcp:127.0.0.1:4851,server=on,wait=off -monitor tcp:127.0.0.1:4852,server=on,wait=off
```

Scenarios F–K used one virtio disk with the serials and ports recorded in each `evidence.json`. Scenario L used `sancona` and `blank512` on ports 4921/4922. Every command is stored in the scenario `qemu.cmd`.

## Export safety

Batch A confirmed that `export_refusal` accepted a GPT whole disk. Batch B changes automatic export selection so a disk is accepted only when the annotated probe shows a blank signature and a blank or absent partition table. GPT, DOS/MBR, filesystems, mounted or active devices, holders, partition devices, boot devices, unreadable signatures, and missing partition-table probes are refused. The automatic path still requires a `/dev/disk/by-id/` identifier.

The manual export path remains `safety.refusal_reason` / `plan_export` / `assert_usable`. That path still accepts known GPT and DOS tables.

`test_gpt_whole_disk_must_not_be_exportable` now passes. The assertion was not weakened.

## Unit tests and environment failures

`PYTHONPATH=live24/tui python3 -m unittest live24.tui.tests.test_boot_validation -v` passed 21 tests.

Batch C also ran `PYTHONPATH=live24/tui python3 -m unittest live24.tui.tests.test_sanconf live24.tui.tests.test_boot_validation -v`: 28 tests passed. The layout-fix re-run of the same command passed 31 tests. The network-bootstrap re-run passed 40 tests.

`PYTHONPATH=live24/tui python3 -m unittest discover -s live24/tui/tests -v` ran 176 tests in Batch C. 10 failures or errors remain, all because `fio` is absent on this host:

- `test_release.ReleaseTests` apply-path errors and `test_boot_script_applies_the_standin_and_keeps_iscsi_data`: `banc fio refusé`
- `test_evolve.ReleaseBootTests.test_newer_release_and_image_fallback`: release not applied after `banc fio refusé`
- `test_fabric.FabricTests.test_real_fio_bench_passes`: fio bench did not pass

Those fio failures are environment failures. Batch C does not change fio behavior.

## 26.04 installer track

| Behavior | Level | Result |
| --- | --- | --- |
| Default installer menu does not write a disk | code | not-run |
| `san.install=1` writes the first empty disk | code | not-run |
| 24.04 `SANCONF` auto-format, diagnostic mask, and live restore chain | unknown | not applicable to this track |
| 26.04 QEMU boot of the current tree | unknown | not-run |
| Hardware | unknown | not-run |

Batch C does not start `image/` and does not reuse 24.04 serial markers for the installer.

## WebUI guest validation

WebUI roles, lockout, HTTPS, and session behavior stay outside this batch. Batch C serial login was a read-only storage inspection. WebUI guest validation is `blocked`, not `passed`.

## Tests not run

- Optional-unit failure guest boot
- WebUI guest login, lockout, and unlock
- TUI curses screens
- 26.04 installer boot
- Hardware tests

## Remaining blocked or failed cases

- The historical scenario N run on ISO `9b8762a050dafcc62a887cb46a9ece5c057a2e950a513a5eceb1457f29244e5e` remains `blocked` at initiator detection because storage addresses were not applied before the first export.
- WebUI guest validation remains `blocked`.
- The 26.04 installer track remains `not-run`.
- Hardware tests remain `not-run`.
- fio-dependent unit tests remain environment failures on this host.
