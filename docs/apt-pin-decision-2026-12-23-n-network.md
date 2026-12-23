# APT pin decision — scenario N network bootstrap — 2026-12-23

The corrected 24.04 live ISO needs a rebuild. `live/doctor.sh` refused the rebuild because the `noble-updates` and `noble-security` InRelease hashes changed after the layout-fix decision.

This decision does not rewrite `live/apt-pins.sha256`. `live/doctor.sh` accepts a changed InRelease only when `live/apt-decisions.txt` names the suite, the new SHA-256, and a reason.

The pin guarantees only that the signed `InRelease` file matches an accepted hash, and that the `Packages.gz` object named by that file matches the hash inside it. It does not make the ISO bit-reproducible.

## noble-updates

| Field | Value |
| --- | --- |
| Original pin | `10dc47ad967e0513d877e0d55621c7393568894c4dbba1049232251630cb43c7` |
| Previous accepted hash | `875843909b377ac761941d64800ea34ef3dc05e0377a9daa82181854ef6378f9` |
| New hash, accepted | `9e53b1ed09678b837984182ec140b43eeeb4546bebe09aa121a0bb30f4e383e6` |
| Source | `http://archive.ubuntu.com/ubuntu/dists/noble-updates/InRelease` |
| Archive identity | Origin Ubuntu, Label Ubuntu, Suite noble-updates, Codename noble, Date Wed, 23 Dec 2026 04:58:30 UTC |
| Signature | `gpgv` against `/usr/share/keyrings/ubuntu-archive-keyring.gpg` succeeded |
| Packages.gz named by the new InRelease | `daca5590afb10df380724ce3e285003a47c014c5fbf77e2580dc3ed040e33fc2` |
| Newest 6.8 generic image in that Packages.gz | `6.8.0-163.163` |
| Date of decision | 2026-12-23 |
| Reason | The live updates archive moved after the layout-fix decision. The new file is signed by the Ubuntu archive key. The network-bootstrap fix needs a current 24.04 ISO, and `doctor.sh` refuses an undocumented hash change. |

## noble-security

| Field | Value |
| --- | --- |
| Original pin | `a3849ffa5d069c5a6cc929dc55e1fd946aff6e3da4f97d88f20059b6b7d6d203` |
| Previous accepted hash | `ff9e1241bebf5834c5f3d95151af9322a4fbc83b32f45408f868751b5bdd79f7` |
| New hash, accepted | `26e8add414cb94d7d439617a3cadcd5e0825ce97753b4c77f84980415e347793` |
| Source | `http://security.ubuntu.com/ubuntu/dists/noble-security/InRelease` |
| Archive identity | Origin Ubuntu, Label Ubuntu, Suite noble-security, Codename noble, Date Wed, 23 Dec 2026 04:56:21 UTC |
| Signature | `gpgv` against `/usr/share/keyrings/ubuntu-archive-keyring.gpg` succeeded |
| Packages.gz named by the new InRelease | `ee5add4a14185b359e528a52db75cd58b70be94bdc19f8d0bee0db9df892da25` |
| Newest 6.8 generic image in that Packages.gz | `6.8.0-155.155` |
| Date of decision | 2026-12-23 |
| Reason | The live security archive moved after the layout-fix decision. The new file is signed by the Ubuntu archive key. The network-bootstrap fix needs a current 24.04 ISO, and `doctor.sh` refuses an undocumented hash change. |

`noble` remains `cdb2f31d809f589719a53c6ad15f255b27569c4059542ada282aaa21b8e164b0`.
`live/rootfs/usr/share/san/kernel-pin` is `6.8.0-163.163`, matching the newest 6.8 image in the accepted archives.
