# APT pin decision — 2026-12-21

This decision lets the Ubuntu 24.04 live ISO build proceed after `live/doctor.sh` refused the current archive signatures. It does not replace the hashes in `live/apt-pins.sha256`. `live/doctor.sh` accepts a changed InRelease only when `live/apt-decisions.txt` names the suite, the new SHA-256, and a reason.

The pin guarantees only that the signed `InRelease` file matches an accepted hash, and that the `Packages.gz` object named by that file matches the hash inside it. It does not make the ISO bit-reproducible. Package contents can still differ if a later rebuild sees another accepted archive, and the ISO build itself is already documented as not bit-reproducible.

## noble

| Field | Value |
| --- | --- |
| Previous hash | `cdb2f31d809f589719a53c6ad15f255b27569c4059542ada282aaa21b8e164b0` |
| Current hash | `cdb2f31d809f589719a53c6ad15f255b27569c4059542ada282aaa21b8e164b0` |
| Decision | unchanged; no new decision line |
| Source | `http://archive.ubuntu.com/ubuntu/dists/noble/InRelease` |
| Archive identity | Origin Ubuntu, Suite noble, Date Thu, 25 Apr 2024 15:10:33 UTC |
| Signature | `gpgv` against `/usr/share/keyrings/ubuntu-archive-keyring.gpg` succeeded |
| Date of inspection | 2026-12-21 |

## noble-updates

| Field | Value |
| --- | --- |
| Previous hash | `10dc47ad967e0513d877e0d55621c7393568894c4dbba1049232251630cb43c7` |
| New hash, accepted | `d71ab8f05fcdcf799ad9cc912e53a48c7aff0557624df08172f614b6bbfab26c` |
| Source | `http://archive.ubuntu.com/ubuntu/dists/noble-updates/InRelease` |
| Archive identity | Origin Ubuntu, Label Ubuntu, Suite noble-updates, Codename noble, Date Sun, 20 Dec 2026 15:45:18 UTC |
| HTTP Last-Modified | Sun, 20 Dec 2026 15:46:02 GMT |
| Signature | `gpgv` against the Ubuntu archive keyring succeeded |
| Packages.gz named by the new InRelease | `40227448c0f63198635d0fd69678b18ecce4922119bb1183e0d02f61c743ad0f` |
| Newest 6.8 generic image in that Packages.gz | `6.8.0-155.155` |
| Date of decision | 2026-12-21 |
| Reason | The live archive moved after the pin recorded on 2026-11-27. The new file is signed by the Ubuntu archive key. Batch B needs a current 24.04 ISO, and `doctor.sh` refuses an undocumented hash change. |

The previous `noble-updates` InRelease was obtained from Ubuntu snapshot `https://snapshot.ubuntu.com/ubuntu/20261127T150000Z/dists/noble-updates/InRelease`. Its SHA-256 is the previous pin `10dc47ad967e0513d877e0d55621c7393568894c4dbba1049232251630cb43c7`. `gpgv` accepted that snapshot. Its Date is Fri, 27 Nov 2026 6:17:14 UTC. The `Packages.gz` named by that old file is `478fa07f243a3c3d46f8db24cf9f9f7e92f568833aaa203a421aebf51e0fd408`, and the newest 6.8 generic image in it is `6.8.0-151.151`.

The old archive was obtained. This decision does not claim that the live `archive.ubuntu.com` URL still serves the previous file.

## noble-security

| Field | Value |
| --- | --- |
| Previous hash | `a3849ffa5d069c5a6cc929dc55e1fd946aff6e3da4f97d88f20059b6b7d6d203` |
| New hash, accepted | `df87ee63b43c05b0f26fb0ed088a37e9b7e927ee667d4c3934e399ded20470f5` |
| Source | `http://security.ubuntu.com/ubuntu/dists/noble-security/InRelease` |
| Archive identity | Origin Ubuntu, Label Ubuntu, Suite noble-security, Codename noble, Date Sun, 20 Dec 2026 15:44:32 UTC |
| Signature | `gpgv` against the Ubuntu archive keyring succeeded |
| Packages.gz named by the new InRelease | `4b101684a4cd41d27f0e8f4c53ded34791feafea6107d2246f226e23224c76c3` |
| Newest 6.8 generic image in that Packages.gz | `6.8.0-155.155` |
| Date of decision | 2026-12-21 |
| Reason | `doctor.sh` checks `noble-security` as well as `noble-updates`. The security InRelease hash also changed after the 2026-11-27 pin. The new file is signed by the Ubuntu archive key. |

The previous `noble-security` InRelease was obtained from `https://snapshot.ubuntu.com/ubuntu/20261127T150000Z/dists/noble-security/InRelease`. Its SHA-256 is the previous pin `a3849ffa5d069c5a6cc929dc55e1fd946aff6e3da4f97d88f20059b6b7d6d203`. `gpgv` accepted that snapshot. Its Date is Fri, 27 Nov 2026 4:37:40 UTC. The `Packages.gz` named by that old file is `d0eda781df4f6750c02d0157fa68baf3507fe1da876c5f7bd2c1d4f8c149e7f6`.

## Kernel pin consequence

`live/doctor.sh` requires `live/rootfs/usr/share/san/kernel-pin` to equal the newest 6.8 generic image in the accepted `noble-updates` and `noble-security` archives. After this APT decision, that image is `6.8.0-155.155`. The previous kernel pin was `6.8.0-151.151`, which matched the 2026-11-27 `noble-updates` snapshot. The kernel pin is updated to `6.8.0-155.155` so the ISO build can pass `doctor.sh`. Unit tests that pass an explicit `6.8.0-151.151` pin argument are left unchanged.

## What this decision does not do

- It does not rewrite `live/apt-pins.sha256`.
- It does not claim that a rebuilt ISO will match any earlier ISO hash.
- It does not cover the Ubuntu 26.04 installer track.
