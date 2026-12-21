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

## APT pin decision

The decision is in `docs/apt-pin-decision-2026-12-21.md`. `live/apt-pins.sha256` was not rewritten.

| Suite | Previous hash | Accepted hash | Decision |
| --- | --- | --- | --- |
| noble | `cdb2f31d809f589719a53c6ad15f255b27569c4059542ada282aaa21b8e164b0` | unchanged | no new decision line |
| noble-updates | `10dc47ad967e0513d877e0d55621c7393568894c4dbba1049232251630cb43c7` | `d71ab8f05fcdcf799ad9cc912e53a48c7aff0557624df08172f614b6bbfab26c` | accepted in `live/apt-decisions.txt` |
| noble-security | `a3849ffa5d069c5a6cc929dc55e1fd946aff6e3da4f97d88f20059b6b7d6d203` | `df87ee63b43c05b0f26fb0ed088a37e9b7e927ee667d4c3934e399ded20470f5` | accepted in `live/apt-decisions.txt` |

The previous `noble-updates` and `noble-security` InRelease files were obtained from the Ubuntu snapshot `20261127T150000Z`. The pin guarantees the signed InRelease hash and the `Packages.gz` object named by that file. It does not make the ISO bit-reproducible.

`live/rootfs/usr/share/san/kernel-pin` is `6.8.0-155.155`, matching the newest 6.8 image in the accepted archives.

## ISO

| Field | Value |
| --- | --- |
| Path | `dist/san-appliance-live-24.04-amd64.iso` |
| SHA-256 | `316a0d3f3a7c83bc5a45d856f54c5e686b95b51f51a9d518d1b5ee4eae854db0` |
| Kernel | `6.8.0-155-generic` |
| Built at | 2026-12-21T09:54:38Z |
| Bit-reproducible | false |
| Host QEMU | QEMU emulator version 8.2.2 (Debian 1:8.2.2+ds-0ubuntu1.20) |
| Acceleration | TCG; `/dev/kvm` was absent |

The ISO contains the Batch B `export_refusal` checks. The image metadata records `git_dirty: true` because the ISO was built from the uncommitted Batch B tree on top of Batch A commit `f431fe7`.

## 24.04 live matrix

| Behavior | Level | Batch B result |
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
| Duplicate `SANCONF` labels | code | not changed in this batch; still unknown |
| Invalid SANCONF guest refusal | code | fixtures exist; guest scenarios `not-run` |
| Mounted disk unchanged across an ISO boot | unknown | fixture exists; guest scenario `not-run` |
| Missing iSCSI initiator creates no export | unit | unit passed; guest scenario `not-run` |
| Optional service failure leaves iSCSI restored | unknown | not in Batch B |
| WebUI loopback, roles, lockout, HTTPS | unit | Node unit tests were not re-run in Batch B; guest validation `blocked` |
| WebUI one-time serial password | code | guest WebUI login `blocked` |
| TUI curses screens | unknown | not driven |
| Hardware boot | unknown | not-run |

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

## Export safety

Batch A confirmed that `export_refusal` accepted a GPT whole disk. Batch B changes automatic export selection so a disk is accepted only when the annotated probe shows a blank signature and a blank or absent partition table. GPT, DOS/MBR, filesystems, mounted or active devices, holders, partition devices, boot devices, unreadable signatures, and missing partition-table probes are refused. The automatic path still requires a `/dev/disk/by-id/` identifier.

The manual export path remains `safety.refusal_reason` / `plan_export` / `assert_usable`. That path still accepts known GPT and DOS tables.

`test_gpt_whole_disk_must_not_be_exportable` now passes. The assertion was not weakened.

## Unit tests and environment failures

`PYTHONPATH=live24/tui python3 -m unittest live24.tui.tests.test_boot_validation -v` passed 21 tests.

`PYTHONPATH=live24/tui python3 -m unittest discover -s live24/tui/tests -v` ran 169 tests. 10 failures or errors remain, all because `fio` is absent on this host:

- `test_release.ReleaseTests` apply-path errors and `test_boot_script_applies_the_standin_and_keeps_iscsi_data`: `banc fio refusé`
- `test_evolve.ReleaseBootTests.test_newer_release_and_image_fallback`: release not applied after `banc fio refusé`
- `test_fabric.FabricTests.test_real_fio_bench_passes`: fio bench did not pass

Those fio failures are environment failures. Batch B does not change fio behavior.

## 26.04 installer track

| Behavior | Level | Result |
| --- | --- | --- |
| Default installer menu does not write a disk | code | not-run |
| `san.install=1` writes the first empty disk | code | not-run |
| 24.04 `SANCONF` auto-format, diagnostic mask, and live restore chain | unknown | not applicable to this track |
| 26.04 QEMU boot of the current tree | unknown | not-run |
| Hardware | unknown | not-run |

Batch B does not start `image/` and does not reuse 24.04 serial markers for the installer.

## WebUI guest validation

WebUI roles, lockout, HTTPS, and session behavior stay outside this batch. Batch B serial login was a read-only storage inspection. WebUI guest validation is `blocked`, not `passed`.

## Tests not run

- Invalid SANCONF guest boots
- Mounted-disk guest boot
- Missing-initiator guest boot
- Optional-unit failure guest boot
- WebUI guest login, lockout, and unlock
- TUI curses screens
- 26.04 installer boot
- Hardware tests

## Recommended Batch C

1. Keep duplicate `SANCONF` handling as its own change, with a guest fixture of two labeled disks.
2. Boot the invalid SANCONF fixtures and the mounted-disk fixture.
3. Add a missing-initiator guest boot if export creation still needs QEMU evidence beyond the unit test.
4. Leave WebUI guest validation blocked until a dedicated WebUI login scenario is in scope.
5. Keep the 26.04 installer on a separate harness.
6. Re-run the fio-dependent unit tests on a host that has `fio`, without treating those host failures as boot-path regressions.
