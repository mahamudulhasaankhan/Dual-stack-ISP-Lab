# Dual-Stack ISP Lab (`BD-ISP AS10`)

A production-grade, **Dual-Stack (IPv4 + IPv6) Bangladesh ISP** simulation lab designed for **PNetLab** and **EVE-NG**, paired with an interactive topology visualizer and master IP plan.

- **Live Interactive Topology:** [https://lab.mahamudul.me](https://lab.mahamudul.me)
- **Lab Import Archive:** [`Dual-Stack_LAB.zip`](Dual-Stack_LAB.zip) *(also available via the **Get Lab** button on the site)*
- **Lab Password (Web UI):** `ISP-LAB` *(zip archive has no password)*

---

## Architecture Overview

| Zone | Role | Key Devices / Protocols |
|---|---|---|
| **External Upstream & IIGs** | Dual-transit global connectivity | `ISP4/5`, `TRANSIT1-SMW`, `TRANSIT2-ITC`, `IIG1–3` (eBGP) |
| **Plane A: Core** | BGP-Free MPLS Core & out-of-path RRs | `IIG-GW1/2`, `CORE1/2`, `AGGR1/2`, `RR1/2` (IS-IS L2, MPLS/LDP, BFD) |
| **Plane B: Offload Fabric** | Cache, IX & PNI offload switching | `OFFLOAD-SW1/2` (Cisco IOL L2, 16-port) |
| **Borders, CDNs & IXPs** | Local peering & on-net cache offload | `CDN1-FNA`, `CDN2-GGC`, `PNI-RT1/2`, `IX-RT1-BDIX`, `IX-RT2-NIX`, `BIRD2` Route Servers, `ISP2/3` |
| **Access PE, BNG & FTTH** | Enterprise & broadband subscribers | `POP1/2`, `BNG1/2` (PPPoE, IPv6 PD, CGNAT, QinQ), `OLT1/2-SW`, `CUST1–3`, `ONU1/2-CPE` |
| **DMZ & Core Services** | Isolated internal services *(no `pnet0`)* | `DMZ-FW` (OSPF Area 0 to `AGGR1/2` only), `LG-VM`, `DNS-NTP-VM`, `AAA-RADIUS-VM` |
| **NOC, RTBH & Telemetry** | Automation, DDoS mitigation & monitoring | `OFFICE-RT`, `NOC-SW`, `Host-PC-VPCS`, `OPS-VM-250` (RPKI, bgpq4, ExaBGP, NetBox, Oxidized, Ansible), `MONITORING-251` (FastNetMon, Prometheus/Grafana, Smokeping, Zabbix) |

---

## Topology Stats & Required Images

- **Nodes:** `53` total (`38` MikroTik CHR + `7` Cisco IOL L2 + `7` Linux + `1` VPCS)
- **Data Links:** `97` P2P / IXP / DMZ / Access links (styled with HTML colors, dashed/Flowchart routing & labels)
- **OOB Management:** `49` links across `4` separate `pnet1` (`Cloud1`) zone clouds (`MGT-CLOUD1..4`) — Host PC: `10.100.100.1/24` | `2001:db8:100::1/64`; DMZ VMs are strictly excluded
- **Total Allocated RAM:** **`~17.8 GB`** (`18,176 MB`)

| Platform / Role | Count | Exact Image Name | RAM / Node | Total RAM |
|---|---|---|---|---|
| MikroTik RouterOS v7 CHR | `30` | `mikrotik-7.24.8` | `256 MB` | `7.5 GB` |
| MikroTik RouterOS v6 CHR | `8` | `mikrotik-6.49.24` | `256 MB` | `2.0 GB` |
| Cisco IOL L2 Switch | `7` | `i86bi_Linux-L2-AdvEnterpriseK9-M_152_May_2018.bin` | `512 MB` | `3.5 GB` |
| Linux — BIRD2 RS (`ixp1_rs`, `ixp2_rs`) | `2` | `linux-debian-12-lab` | `512 MB` | `1.0 GB` |
| Linux — DMZ (`lg_vm`, `dns_ntp`, `aaa_vm`) | `3` | `linux-debian-12-lab` | `512 MB` | `1.5 GB` |
| Linux — NOC (`ops_vm`, `obs_vm`) | `2` | `linux-debian-12-lab` | `1024 MB` | `2.0 GB` |
| Admin PC (`Host-PC-VPCS`) | `1` | `VPCS` *(built-in)* | `0 MB` | `0 GB` |

---

## Quick Start (PNetLab & EVE-NG)

1. Place your QEMU images in `/opt/unetlab/addons/qemu/` and the Cisco IOL L2 binary in `/opt/unetlab/addons/iol/bin/` matching the exact names above.
2. Download **`Dual-Stack_LAB.zip`** from this repository or via the **Get Lab** button at [lab.mahamudul.me](https://lab.mahamudul.me).
3. In the **PNetLab** or **EVE-NG** Web UI, click **Import** and upload `Dual-Stack_LAB.zip`.
4. Open the lab using password **`ISP-LAB`**. *(If you upload via CLI in EVE-NG, run `unl_wrapper -a fixpermissions`.)*
5. Ensure `pnet1` (`Cloud1`) is bridged to your management network (`10.100.100.1/24` | `2001:db8:100::1/64`) for the 4 `MGT-CLOUD` nodes.
6. Test booting 1 MikroTik, 1 Cisco IOL L2 switch, and 1 Linux VM first, then start the remaining nodes in groups of **10–12**.

### Auto-Configure Nodes (1 Command)

While your lab nodes are running, run this on your **PNetLab** or **EVE-NG** server SSH terminal:

```bash
# Pre-Check (run BEFORE starting nodes — checks RAM/images, sets Debian root=Dual-Stack, fixpermissions)
curl -sL https://lab.mahamudul.me/run-prereq | sh

# Option A — Partial (Day-0 Base Only: Identity, lab user, IPs, loopback0, VPN base)
curl -sL https://lab.mahamudul.me/run | sh

# Option B — Full ISP Stack (Phases 0–8, offline-safe, NO Docker/Grafana/Prometheus/NetBox)
curl -sL https://lab.mahamudul.me/run-full | sh

# Uninstall (DANGER: Permanently removes Dual-Stack_LAB — requires typing DELETE; keeps other labs & original images)
curl -sL https://lab.mahamudul.me/run-uninstall | sh
```

- **Compiled static Linux binary** (zero dependencies, runs on Ubuntu 18.04–24.04 PNetLab & EVE-NG, auto-deletes `/tmp/lab-setup` when finished).
- **Device Login:** `user: lab` | `pass: Dual-Stack` *(default `admin` is safely **removed** after creating `lab`)*
- Configures **all `54/54` nodes**: `39` MikroTik routers (identity, login note watermark, `etherN-to-PEER` interface renames, base IPv4/IPv6 P2P, IXP LAN, OOB MGMT on `pnet1`, `loopback0`, `Asia/Dhaka`, `MGMT-VPN-ROSv7` WireGuard, and enables `ipv6` on ROSv6) + `7` Cisco IOL L2 switches (hostname, privilege 15 `lab` user, MOTD banner, VTY local login) + `7` Debian 12 Linux VMs (serial `telnet`, hostname, `lab` user, persistent IPv4/IPv6, MOTD) + `1` VPCS (`Host-PC-VPCS`).
- Leaves routing protocols (IS-IS, MPLS, BGP, OSPF, RTBH) clean for hands-on practice. Pass `--minimal` to skip P2P IPs.

### Caution, Requirements & Required Packages

> **Before configuring IPv6 on RouterOS v6:** The `ipv6` package is **disabled (`X`) by default** on `mikrotik-6.49.24` (8 nodes). Enable it and reboot on all 8 v6 routers:
> ```routeros
> /system package enable ipv6
> /system reboot
> ```
> Also verify `mpls` and `routing` packages are enabled on v6. On **RouterOS v7** (`mikrotik-7.24.8`), IPv6/MPLS/Routing/BFD are built-in.

- **Host Specs:** Minimum **16 GB RAM** (with `UKSM=1`, `12–16 GB` Swap & `vm.swappiness=10`), **4+ vCPUs**, and **30–40 GB** free disk (`32 GB+` RAM recommended for zero-swap comfort).
- **Linux VMs (`linux-debian-12-lab`):** Uses an isolated copy so your original `linux-debian-12` image is never modified. `run-prereq` sets this up automatically, or manually run:
  ```bash
  LIBGUESTFS_BACKEND=direct virt-customize -a /opt/unetlab/addons/qemu/linux-debian-12-lab/hda.qcow2 --root-password password:Dual-Stack
  ```
- **NIC Driver:** `virtio-net-pci` is pre-set on all 45 QEMU nodes for lower CPU overhead (fallback to `e1000` only if an older image lacks virtio).
- **Running on a 16 GB Host:** Verify **UKSM** is enabled (`1`) and check swap headroom before booting in groups of **10–12**:

```bash
cat /sys/kernel/mm/uksm/run
free -h
```

---

## Interactive Web Features ([lab.mahamudul.me](https://lab.mahamudul.me))

- **Get Lab modal** — lab password with one-click copy, required image list, PNetLab & EVE-NG import steps, and direct `.zip` download
- **Master IP Plan** — IPv4/IPv6 P2P (`/30` & `/126`), loopbacks, IXP LANs, and OOB MGMT map
- **Normal vs Advanced Mode** — mode comparison and lab execution guide
- **Layer Filters** — filter by Core, Offload, IS-IS, DMZ, RTBH/FlowSpec, and OOB MGMT
- **Export** — PNG & SVG topology export

---

## Notes

- **Startup configs** are not bundled inside the `.unl` archive; use the topology and Master IP Plan on [lab.mahamudul.me](https://lab.mahamudul.me) to configure and verify step by step.
- In **EVE-NG Community**, colored zone boxes and Flowchart/dashed link attributes may fall back to default rendering depending on version; all 54 nodes and 100 + 50 port mappings work identically on both platforms.
