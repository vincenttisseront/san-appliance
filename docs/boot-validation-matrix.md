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

Commands:

```bash
sudo python3 live/boot-validation/fixtures.py
PYTHONPATH=live24/tui python3 -m unittest live24.tui.tests.test_boot_validation -v
sudo live/boot-validation.sh
```

The runner pins the ISO SHA-256 from `SAN_ISO_SHA256` or from `dist/san-appliance-live-24.04-amd64.iso.sha256`. It refuses to boot if the pin is missing or does not match the ISO bytes.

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

Hashes from the Batch A fixture build on this branch:

| Fixture | Bytes | SHA-256 |
| --- | --- | --- |
| blank-511 | 535822336 | `6a28ee8f7006a08e2dcf3b74eb16c45203e3abed63c8a985dc44bd3d3fec9d85` |
| blank-512 | 536870912 | `9acca8e8c22201155389f65abbf6bc9723edc7384ead80503839f49dcc56d767` |
| blank-513 | 537919488 | `a3e2acbb469e4e59dde406f912e754c933c1ac0fb0092a3634d61d5073309c0c` |
| gpt-513 | 537919488 | `23fb2365000ed10bde61ca40f7dd2374dd33ab4d6bda79b4830589c9f902c35f` |
| mounted-513 | 537919488 | `e3131f6451a715955ccced5d250c54be409536487429141fa6ae330ffa00e640` |
| sanconf-truncated-chosen | 536870912 | `32b8c5524c7dbce0a8aadf2811cf07e347f8a9f53944975adc776eaa104fcc17` |
| sanconf-version-1 | 536870912 | `97f4519c3192fbd276b909cf40a0cd2206a89f37017e3e8214ca569cc366feb1` |
| sanconf-serial-mismatch | 536870912 | `1fef320a35c2a34d5648fdba1b3c15b67637a1e2d80a5fc0496244966a991890` |
| sanconf-invalid-exports | 536870912 | `116e5e2c9ca03bdaf9dbcaa69ac2807cf7f337e0cc0d2137722cc16480b464c7` |

The mounted-disk fixture is a GPT disk with an ext4 partition labeled `SANMOUNT`. Mounting that partition is a later guest step. Batch A does not boot that fixture.

## 24.04 live matrix

| Behavior | Level | Batch A result |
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
| GPT whole disk refused by `export_refusal` | unit | failed: `export_refusal` returned `None` |
| Automatic format of a blank disk of at least 512 MiB | code | QEMU scenario B `blocked` |
| 511 MiB blank disk remains unchanged across an ISO boot | unknown | QEMU scenario A `blocked` |
| Diagnostic mode leaves a 512 MiB blank disk unchanged | unknown | QEMU scenario C `blocked` |
| GPT-partitioned disk remains unchanged across an ISO boot | unknown | QEMU scenario D `blocked` |
| Duplicate `SANCONF` labels | code | not changed in this batch; still unknown |
| Invalid SANCONF guest refusal | code | fixtures exist; guest scenarios `not-run` |
| Mounted disk unchanged across an ISO boot | unknown | fixture exists; guest scenario `not-run` |
| Missing iSCSI initiator creates no export | unit | unit passed; guest scenario `not-run` |
| Optional service failure leaves iSCSI restored | unknown | not in Batch A |
| WebUI loopback, roles, lockout, HTTPS | unit | Node unit tests passed; guest validation `blocked` |
| WebUI one-time serial password | code | guest login `blocked` |
| TUI curses screens | unknown | not driven |
| Hardware boot | unknown | not-run |

## Batch A QEMU scenarios

Host: QEMU emulator version 8.2.2 (Debian 1:8.2.2+ds-0ubuntu1.20). No `/dev/kvm`. No ISO was present.

ISO rebuild was not performed. `live/doctor.sh` stopped because the pinned `noble-updates` InRelease hash `10dc47ad967e0513d877e0d55621c7393568894c4dbba1049232251630cb43c7` no longer matches the archive hash `d71ab8f05fcdcf799ad9cc912e53a48c7aff0557624df08172f614b6bbfab26c`. Batch A does not change that pin.

| Scenario | Result | ISO SHA-256 | Pre-boot SHA-256 | Post-boot SHA-256 | Serial log |
| --- | --- | --- | --- | --- | --- |
| A. 511 MiB blank disk remains unchanged | blocked | none | `6a28ee8f7006a08e2dcf3b74eb16c45203e3abed63c8a985dc44bd3d3fec9d85` | none | `dist/boot-validation/blank-511-unchanged/serial.log` |
| B. 512 MiB blank disk receives SANCONF | blocked | none | `9acca8e8c22201155389f65abbf6bc9723edc7384ead80503839f49dcc56d767` | none | `dist/boot-validation/blank-512-receives-sanconf/serial.log` |
| C. diagnostic mode with a 512 MiB blank disk leaves it unchanged | blocked | none | `9acca8e8c22201155389f65abbf6bc9723edc7384ead80503839f49dcc56d767` | none | `dist/boot-validation/diagnostic-512-unchanged/serial.log` |
| D. GPT-partitioned disk remains unchanged | blocked | none | `23fb2365000ed10bde61ca40f7dd2374dd33ab4d6bda79b4830589c9f902c35f` | none | `dist/boot-validation/gpt-partitioned-unchanged/serial.log` |

The QEMU command is recorded only after a boot starts. These four scenarios did not start QEMU, so the command field is empty and the result is `blocked`.

If a later run of scenario B finds that the 512 MiB disk was not formatted, the next batch must fix the boot path. That observation was not made here, because the ISO boot did not run.

## Confirmed safety defect

`export_refusal` accepts a whole disk whose signature and partition table are GPT, provided the disk is large enough, unmounted, inactive, and not a boot disk. `format_refusal` rejects the same disk as `disque non vierge`.

`test_gpt_whole_disk_must_not_be_exportable` fails on this branch. Production `export_refusal` was left unchanged, as required for Batch A.

Scenario D would show whether a guest boot writes that GPT disk. Scenario D is `blocked`, so the guest write is still unknown. The unit failure is already a confirmed export-safety defect.

## 26.04 installer track

| Behavior | Level | Result |
| --- | --- | --- |
| Default installer menu does not write a disk | code | not-run |
| `san.install=1` writes the first empty disk | code | not-run |
| 24.04 `SANCONF` auto-format, diagnostic mask, and live restore chain | unknown | not applicable to this track |
| 26.04 QEMU boot of the current tree | unknown | not-run |
| Hardware | unknown | not-run |

Batch A does not start `image/` and does not reuse 24.04 serial markers for the installer.

## WebUI guest validation

WebUI roles, lockout, HTTPS, and session behavior have Node unit coverage. Batch A does not log in on the serial console. The one-time serial password was not used. WebUI guest validation is `blocked`, not `passed`.

## Tests not run

- ISO build
- QEMU scenarios A–D guest boots
- Invalid SANCONF guest boots
- Mounted-disk guest boot
- Missing-initiator guest boot
- Optional-unit failure guest boot
- WebUI guest login, lockout, and unlock
- TUI curses screens
- 26.04 installer boot
- Hardware tests

## Recommended Batch B

1. Record an explicit APT pin decision if the archive hash is accepted, then build the 24.04 ISO and pin its SHA-256.
2. Run QEMU scenarios A–D on that ISO and keep the pre-boot and post-boot hashes.
3. If scenario B does not create `SANCONF` on the 512 MiB disk, stop and fix the boot path before any new feature.
4. Fix `export_refusal` so a GPT or DOS whole disk cannot be selected for export, then re-run the failing unit test and scenario D.
5. Keep duplicate `SANCONF` handling as its own change, with a guest fixture of two labeled disks.
6. Leave WebUI guest validation blocked until serial login with the one-time password succeeds.
7. Keep the 26.04 installer on a separate harness.
