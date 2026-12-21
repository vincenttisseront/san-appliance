# APT pin decision — Batch C layout fix — 2026-12-21

The corrected 24.04 live ISO needs a rebuild. `live/doctor.sh` refused the rebuild because the `noble-updates` and `noble-security` InRelease hashes changed after the earlier Batch C decision.

This decision does not rewrite `live/apt-pins.sha256`. `live/doctor.sh` accepts a changed InRelease only when `live/apt-decisions.txt` names the suite, the new SHA-256, and a reason.

The pin guarantees only that the signed `InRelease` file matches an accepted hash, and that the `Packages.gz` object named by that file matches the hash inside it. It does not make the ISO bit-reproducible.

## noble-updates

| Field | Value |
| --- | --- |
| Original pin | `10dc47ad967e0513d877e0d55621c7393568894c4dbba1049232251630cb43c7` |
| Previous accepted hash | `d71ab8f05fcdcf799ad9cc912e53a48c7aff0557624df08172f614b6bbfab26c` |
| New hash, accepted | `875843909b377ac761941d64800ea34ef3dc05e0377a9daa82181854ef6378f9` |
| Source | `http://archive.ubuntu.com/ubuntu/dists/noble-updates/InRelease` |
| Archive identity | Origin Ubuntu, Label Ubuntu, Suite noble-updates, Codename noble, Date Mon, 21 Dec 2026 14:49:49 UTC |
| Signature | `gpgv` against `/usr/share/keyrings/ubuntu-archive-keyring.gpg` succeeded |
| Packages.gz named by the new InRelease | `78b664eabcba263dd0b17bf714f53440f10240edfb4d13116a67ee59be90b0b4` |
| Newest 6.8 generic image in that Packages.gz | `6.8.0-155.155` |
| Date of decision | 2026-12-21 |
| Reason | The live updates archive moved after the Batch B decision. The new file is signed by the Ubuntu archive key. The layout fix needs a current 24.04 ISO, and `doctor.sh` refuses an undocumented hash change. |

## noble-security

| Field | Value |
| --- | --- |
| Original pin | `a3849ffa5d069c5a6cc929dc55e1fd946aff6e3da4f97d88f20059b6b7d6d203` |
| Previous accepted hash | `3956a6dcea5b9a641cc7452c0a7618001ffd1c299f52ca9b03dfe90568f790d2` |
| New hash, accepted | `ff9e1241bebf5834c5f3d95151af9322a4fbc83b32f45408f868751b5bdd79f7` |
| Source | `http://security.ubuntu.com/ubuntu/dists/noble-security/InRelease` |
| Archive identity | Origin Ubuntu, Label Ubuntu, Suite noble-security, Codename noble, Date Mon, 21 Dec 2026 14:12:52 UTC |
| Signature | `gpgv` against `/usr/share/keyrings/ubuntu-archive-keyring.gpg` succeeded |
| Packages.gz named by the new InRelease | `46fe7ec3ed8f9f280255de7677c5e1af44246375a92e6eea209d2fde1b0f5898` |
| Newest 6.8 generic image in that Packages.gz | `6.8.0-155.155` |
| Date of decision | 2026-12-21 |
| Reason | The live security archive moved after the earlier Batch C decision. The new file is signed by the Ubuntu archive key. The layout fix needs a current 24.04 ISO, and `doctor.sh` refuses an undocumented hash change. |

`noble` remains `cdb2f31d809f589719a53c6ad15f255b27569c4059542ada282aaa21b8e164b0`.

The kernel pin stays `6.8.0-155.155`.

## What this decision does not do

- It does not rewrite `live/apt-pins.sha256`.
- It does not claim that a rebuilt ISO will match the previous Batch C ISO hash.
- It does not cover the Ubuntu 26.04 installer track.
