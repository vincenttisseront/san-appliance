# APT pin decision — Batch C — 2026-12-21

Batch C needs a rebuilt Ubuntu 24.04 live ISO because the boot path now enumerates every `SANCONF` device. `live/doctor.sh` refused the rebuild because the `noble-security` InRelease hash changed again after the Batch B decision.

This decision does not rewrite `live/apt-pins.sha256`. `live/doctor.sh` accepts a changed InRelease only when `live/apt-decisions.txt` names the suite, the new SHA-256, and a reason.

The pin guarantees only that the signed `InRelease` file matches an accepted hash, and that the `Packages.gz` object named by that file matches the hash inside it. It does not make the ISO bit-reproducible.

## noble-security

| Field | Value |
| --- | --- |
| Original pin | `a3849ffa5d069c5a6cc929dc55e1fd946aff6e3da4f97d88f20059b6b7d6d203` |
| Previous accepted hash | `df87ee63b43c05b0f26fb0ed088a37e9b7e927ee667d4c3934e399ded20470f5` |
| New hash, accepted | `3956a6dcea5b9a641cc7452c0a7618001ffd1c299f52ca9b03dfe90568f790d2` |
| Source | `http://security.ubuntu.com/ubuntu/dists/noble-security/InRelease` |
| Archive identity | Origin Ubuntu, Label Ubuntu, Suite noble-security, Codename noble, Date Mon, 21 Dec 2026 12:50:36 UTC |
| Signature | `gpgv` against `/usr/share/keyrings/ubuntu-archive-keyring.gpg` succeeded |
| Packages.gz named by the new InRelease | `6c9338682a821a7c37d58d93ed37df6deec98a32c548002b8a38d6f579efd7a4` |
| Newest 6.8 generic image in that Packages.gz | `6.8.0-155.155` |
| Date of decision | 2026-12-21 |
| Reason | The live security archive moved after the Batch B decision. The new file is signed by the Ubuntu archive key. Batch C needs a current 24.04 ISO, and `doctor.sh` refuses an undocumented hash change. |

`noble` remains `cdb2f31d809f589719a53c6ad15f255b27569c4059542ada282aaa21b8e164b0`. `noble-updates` remains the Batch B accepted hash `d71ab8f05fcdcf799ad9cc912e53a48c7aff0557624df08172f614b6bbfab26c`.

The kernel pin stays `6.8.0-155.155`.

## What this decision does not do

- It does not rewrite `live/apt-pins.sha256`.
- It does not claim that a rebuilt ISO will match the Batch B ISO hash.
- It does not cover the Ubuntu 26.04 installer track.
