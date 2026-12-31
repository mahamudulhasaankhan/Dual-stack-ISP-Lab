#!/usr/bin/env python3
"""
Dual-Stack_LAB Auto-Configurator for PNetLab & EVE-NG
Hosted at: https://lab.mahamudul.me/setup.py

Usage (on your PNetLab or EVE-NG server SSH terminal while the lab is running):
    curl -sL https://lab.mahamudul.me/setup.py | python3

What it does (Zero external dependencies - pure Python 3 stdlib):
  1. Auto-discovers running node console ports via PNetLab/EVE-NG local API.
  2. On all 38 MikroTik CHR routers:
       - Logs in with default admin (blank password)
       - Creates user: lab / pass: Dual-Stack (group=full)
       - Re-logins as lab / Dual-Stack and safely REMOVES default admin user
       - Sets /system identity
       - On RouterOS v6 (8 nodes): enables ipv6 package and triggers reboot
       - Applies base IPv4 (/30) & IPv6 (/126) P2P, IXP LAN & OOB MGMT IPs
       - Leaves all routing protocols (IS-IS, MPLS, BGP, OSPF, RTBH) untouched
  3. On all 7 Cisco IOL L2 switches:
       - Sets hostname, username lab privilege 15 secret Dual-Stack, VTY local login, wr mem
"""

import argparse
import getpass
import http.cookiejar
import json
import re
import socket
import ssl
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

# ==============================================================================
# Credentials & Settings
# ==============================================================================
NEW_USER = "lab"
NEW_PASS = "Dual-Stack"
DEFAULT_LAB_PATHS = [
    "/Dual-Stack_LAB.unl",
    "/Shared/Dual-Stack_LAB.unl",
]

ROSV6_NODES = {
    "ISP2-ROSv6", "ISP3-ROSv6", "ISP4-ROSv6", "ISP5-ROSv6",
    "FNA-SP-ROSv6", "META-CF-PNI", "GGC-SP-ROSv6", "INTERNAL-IX",
}

CISCO_IOL_SWITCHES = {
    "OFFLOAD-SW1", "OFFLOAD-SW2",
    "IXP1-SW-BDIX", "IXP2-SW-NIX",
    "OLT1-SW", "OLT2-SW",
    "NOC-SW",
}

# ==============================================================================
# Base Interface IPv4 / IPv6 Configs (matched 100% to lab.mahamudul.me)
# Format: "NODE-NAME": [ (interface_name, ipv4_cidr_or_None, ipv6_cidr_or_None, comment), ... ]
# ==============================================================================
OOB_MGMT_V4 = {
    "ISP4-ROSv6": "10.100.100.5/24",   "ISP5-ROSv6": "10.100.100.2/24",
    "TRANSIT1-SMW": "10.100.100.3/24", "TRANSIT2-ITC": "10.100.100.4/24",
    "IIG1-ROSv7": "10.100.100.11/24",  "IIG2-ROSv7": "10.100.100.12/24",
    "IIG3-ROSv7": "10.100.100.13/24",  "IIG-GW1-ROSv7": "10.100.100.21/24",
    "IIG-GW2-ROSv7": "10.100.100.22/24", "CORE1-ROSv7": "10.100.100.31/24",
    "CORE2-ROSv7": "10.100.100.32/24", "RR1-ROSv7": "10.100.100.41/24",
    "RR2-ROSv7": "10.100.100.42/24",   "AGGR1-ROSv7": "10.100.100.51/24",
    "AGGR2-ROSv7": "10.100.100.52/24", "CDN1-FNA-ROSv7": "10.100.100.61/24",
    "CDN2-GGC-ROSv7": "10.100.100.62/24", "PNI-RT1-ROSv7": "10.100.100.63/24",
    "PNI-RT2-ROSv7": "10.100.100.64/24", "IX-RT1-ROSv7-BDIX": "10.100.100.65/24",
    "IX-RT2-ROSv7-NIX": "10.100.100.66/24", "FNA-SP-ROSv6": "10.100.100.71/24",
    "GGC-SP-ROSv6": "10.100.100.72/24", "META-CF-PNI": "10.100.100.73/24",
    "INTERNAL-IX": "10.100.100.74/24", "ISP2-ROSv6": "10.100.100.75/24",
    "ISP3-ROSv6": "10.100.100.76/24",  "DMZ-FW-ROSv7": "10.100.100.81/24",
    "POP1-ROSv7": "10.100.100.91/24",  "POP2-ROSv7": "10.100.100.92/24",
    "BNG1-ROSv7": "10.100.100.101/24", "BNG2-ROSv7": "10.100.100.102/24",
    "CUST3-ROSv7": "10.100.100.111/24", "CUST1-ROSv7": "10.100.100.112/24",
    "CUST2-ROSv7": "10.100.100.113/24", "ONU1-CPE1-ROSv7": "10.100.100.121/24",
    "ONU2-CPE2-ROSv7": "10.100.100.122/24", "OFFICE-RT-ROSv7": "10.100.100.200/24",
}

IXP_LAN_IPS = {
    "IX-RT1-ROSv7-BDIX": [("ether1", "10.70.0.10/24", "2001:db8:70::10/64", "BDIX IXP LAN")],
    "ISP2-ROSv6":        [("ether1", "10.70.0.20/24", "2001:db8:70::20/64", "BDIX IXP LAN"),
                          ("ether4", "10.80.0.20/24", "2001:db8:80::20/64", "NIX IXP LAN")],
    "ISP3-ROSv6":        [("ether1", "10.80.0.30/24", "2001:db8:80::30/64", "NIX IXP LAN"),
                          ("ether5", "10.70.0.30/24", "2001:db8:70::30/64", "BDIX IXP LAN")],
    "IX-RT2-ROSv7-NIX":  [("ether1", "10.80.0.10/24", "2001:db8:80::10/64", "NIX IXP LAN")],
    "DMZ-FW-ROSv7":      [("ether3", "10.10.0.65/26", "2001:db8:10:d::1/64", "DMZ GW - LG-VM"),
                          ("ether4", "10.10.0.65/26", "2001:db8:10:d::1/64", "DMZ GW - DNS-NTP"),
                          ("ether5", "10.10.0.65/26", "2001:db8:10:d::1/64", "DMZ GW - AAA-RADIUS")],
}

# P2P links matching DATA_EDGES order in index.html: (src_name, src_if, dst_name, dst_if, desc)
P2P_EDGES = [
    ("ISP4-ROSv6", "ether1", "TRANSIT1-SMW", "ether1", "ISP4<->TR1"),
    ("ISP5-ROSv6", "ether1", "TRANSIT2-ITC", "ether1", "ISP5<->TR2"),
    ("TRANSIT1-SMW", "ether2", "TRANSIT2-ITC", "ether2", "TR1<->TR2"),
    ("TRANSIT1-SMW", "ether3", "IIG1-ROSv7", "ether1", "TR1<->IIG1"),
    ("TRANSIT1-SMW", "ether4", "IIG2-ROSv7", "ether1", "TR1<->IIG2"),
    ("TRANSIT2-ITC", "ether3", "IIG2-ROSv7", "ether2", "TR2<->IIG2"),
    ("TRANSIT2-ITC", "ether4", "IIG3-ROSv7", "ether1", "TR2<->IIG3"),
    ("IIG1-ROSv7", "ether2", "IIG2-ROSv7", "ether3", "IIG1<->IIG2"),
    ("IIG2-ROSv7", "ether4", "IIG3-ROSv7", "ether2", "IIG2<->IIG3"),
    ("IIG1-ROSv7", "ether3", "IIG-GW1-ROSv7", "ether1", "IIG1<->IIG-GW1"),
    ("IIG1-ROSv7", "ether4", "IIG-GW2-ROSv7", "ether1", "IIG1<->IIG-GW2"),
    ("IIG2-ROSv7", "ether5", "IIG-GW1-ROSv7", "ether2", "IIG2<->IIG-GW1"),
    ("IIG2-ROSv7", "ether6", "IIG-GW2-ROSv7", "ether2", "IIG2<->IIG-GW2"),
    ("IIG3-ROSv7", "ether3", "IIG-GW1-ROSv7", "ether3", "IIG3<->IIG-GW1"),
    ("IIG3-ROSv7", "ether4", "IIG-GW2-ROSv7", "ether3", "IIG3<->IIG-GW2"),
    ("IIG-GW1-ROSv7", "ether4", "IIG-GW2-ROSv7", "ether4", "IIG-GW1<->IIG-GW2"),
    ("IIG-GW1-ROSv7", "ether5", "CORE1-ROSv7", "ether1", "IIG-GW1<->CORE1"),
    ("IIG-GW1-ROSv7", "ether6", "CORE2-ROSv7", "ether1", "IIG-GW1<->CORE2"),
    ("IIG-GW2-ROSv7", "ether5", "CORE1-ROSv7", "ether2", "IIG-GW2<->CORE1"),
    ("IIG-GW2-ROSv7", "ether6", "CORE2-ROSv7", "ether2", "IIG-GW2<->CORE2"),
    ("CORE1-ROSv7", "ether3", "CORE2-ROSv7", "ether3", "CORE1<->CORE2"),
    ("CORE1-ROSv7", "ether4", "AGGR1-ROSv7", "ether1", "CORE1<->AGGR1"),
    ("CORE1-ROSv7", "ether5", "AGGR2-ROSv7", "ether1", "CORE1<->AGGR2"),
    ("CORE2-ROSv7", "ether4", "AGGR1-ROSv7", "ether2", "CORE2<->AGGR1"),
    ("CORE2-ROSv7", "ether5", "AGGR2-ROSv7", "ether2", "CORE2<->AGGR2"),
    ("AGGR1-ROSv7", "ether3", "AGGR2-ROSv7", "ether3", "AGGR1<->AGGR2"),
    ("RR1-ROSv7", "ether1", "CORE1-ROSv7", "ether6", "RR1<->CORE1"),
    ("RR1-ROSv7", "ether2", "AGGR1-ROSv7", "ether4", "RR1<->AGGR1"),
    ("RR2-ROSv7", "ether1", "CORE2-ROSv7", "ether6", "RR2<->CORE2"),
    ("RR2-ROSv7", "ether2", "AGGR2-ROSv7", "ether4", "RR2<->AGGR2"),
    ("AGGR1-ROSv7", "ether7", "DMZ-FW-ROSv7", "ether1", "AGGR1<->DMZ-FW"),
    ("AGGR2-ROSv7", "ether7", "DMZ-FW-ROSv7", "ether2", "AGGR2<->DMZ-FW"),
    ("OFFICE-RT-ROSv7", "ether1", "AGGR1-ROSv7", "ether8", "OFFICE-RT<->AGGR1"),
    ("OFFICE-RT-ROSv7", "ether4", "AGGR2-ROSv7", "ether8", "OFFICE-RT<->AGGR2"),
    ("FNA-SP-ROSv6", "ether1", "CDN1-FNA-ROSv7", "ether1", "FNA-SP<->CDN1"),
    ("META-CF-PNI", "ether1", "PNI-RT1-ROSv7", "ether1", "META-CF<->PNI1"),
    ("ISP2-ROSv6", "ether2", "PNI-RT1-ROSv7", "ether2", "ISP2<->PNI1"),
    ("ISP2-ROSv6", "ether3", "IIG1-ROSv7", "ether5", "ISP2<->IIG1"),
    ("GGC-SP-ROSv6", "ether1", "CDN2-GGC-ROSv7", "ether1", "GGC-SP<->CDN2"),
    ("INTERNAL-IX", "ether1", "PNI-RT2-ROSv7", "ether1", "INT-IX<->PNI2"),
    ("ISP3-ROSv6", "ether2", "PNI-RT2-ROSv7", "ether2", "ISP3<->PNI2"),
    ("ISP3-ROSv6", "ether3", "IIG2-ROSv7", "ether7", "ISP3<->IIG2"),
    ("ISP3-ROSv6", "ether4", "IIG3-ROSv7", "ether5", "ISP3<->IIG3"),
    ("POP1-ROSv7", "ether3", "POP2-ROSv7", "ether3", "POP1<->POP2"),
    ("BNG1-ROSv7", "ether3", "BNG2-ROSv7", "ether3", "BNG1<->BNG2"),
    ("POP1-ROSv7", "ether4", "CUST3-ROSv7", "ether1", "POP1<->CUST3"),
    ("ISP2-ROSv6", "ether5", "CUST3-ROSv7", "ether2", "ISP2<->CUST3"),
    ("POP1-ROSv7", "ether5", "CUST1-ROSv7", "ether1", "POP1<->CUST1"),
    ("POP2-ROSv7", "ether4", "CUST1-ROSv7", "ether2", "POP2<->CUST1"),
    ("POP2-ROSv7", "ether5", "CUST2-ROSv7", "ether1", "POP2<->CUST2"),
]


def _clean_if_suffix(desc: str, is_src: bool = True) -> str:
    """Turn 'ISP4<->TR1' into 'to-TR1' (for src) or 'to-ISP4' (for dst)."""
    if "<->" in desc:
        a, b = desc.split("<->", 1)
        peer = b if is_src else a
        return f"to-{re.sub(r'[^A-Za-z0-9-]+', '-', peer).strip('-')}"
    return re.sub(r"[^A-Za-z0-9-]+", "-", desc).strip("-")


def build_mikrotik_ip_map():
    """Returns dict[node_name] -> list of (default_if, new_if_name, v4, v6, comment)."""
    ip_map = {}
    for name, v4 in OOB_MGMT_V4.items():
        octet = v4.split("/")[0].split(".")[-1]
        ip_map.setdefault(name, []).append(
            ("ether12", "ether12-OOB-MGMT", v4, f"2001:db8:100::{octet}/64", "OOB MGMT pnet1")
        )
    for name, items in IXP_LAN_IPS.items():
        for ifname, v4, v6, desc in items:
            suffix = _clean_if_suffix(desc)
            if suffix.startswith("DMZ-GW-"):
                suffix = "DMZ-" + suffix[len("DMZ-GW-"):].lstrip("-")
            elif suffix == "BDIX-IXP-LAN":
                suffix = "BDIX-IXP"
            elif suffix == "NIX-IXP-LAN":
                suffix = "NIX-IXP"
            suffix = re.sub(r"-+", "-", suffix)
            ip_map.setdefault(name, []).append(
                (ifname, f"{ifname}-{suffix}", v4, v6, desc)
            )
    for idx, (s, sif, t, tif, desc) in enumerate(P2P_EDGES, start=1):
        ip_map.setdefault(s, []).append(
            (sif, f"{sif}-{_clean_if_suffix(desc, True)}", f"10.10.{idx}.1/30", f"2001:db8:10:{idx}::1/126", desc)
        )
        ip_map.setdefault(t, []).append(
            (tif, f"{tif}-{_clean_if_suffix(desc, False)}", f"10.10.{idx}.2/30", f"2001:db8:10:{idx}::2/126", desc)
        )
    return ip_map


# ==============================================================================
# Lightweight Pure-Socket Telnet Client (works on Python 3.8 through 3.13+)
# ==============================================================================
class SimpleTelnet:
    IAC, DONT, DO, WONT, WILL = 255, 254, 253, 252, 251

    def __init__(self, host: str, port: int, timeout: float = 8.0):
        self.sock = socket.create_connection((host, port), timeout=timeout)
        self.sock.settimeout(timeout)
        self.buf = b""

    def close(self):
        try:
            self.sock.close()
        except OSError:
            pass

    def _strip_iac(self, data: bytes) -> bytes:
        out = bytearray()
        i = 0
        n = len(data)
        while i < n:
            b = data[i]
            if b == self.IAC and i + 1 < n:
                cmd = data[i + 1]
                if cmd in (self.DO, self.DONT, self.WILL, self.WONT) and i + 2 < n:
                    opt = data[i + 2]
                    # Politely refuse negotiation options
                    if cmd == self.DO:
                        self.sock.sendall(bytes([self.IAC, self.WONT, opt]))
                    elif cmd == self.WILL:
                        self.sock.sendall(bytes([self.IAC, self.DONT, opt]))
                    i += 3
                    continue
                elif cmd == self.IAC:
                    out.append(self.IAC)
                    i += 2
                    continue
                i += 2
                continue
            out.append(b)
            i += 1
        return bytes(out)

    def read_some(self, wait: float = 0.4) -> str:
        self.sock.settimeout(wait)
        chunks = []
        end = time.time() + wait
        while time.time() < end:
            try:
                data = self.sock.recv(4096)
                if not data:
                    break
                chunks.append(self._strip_iac(data))
            except socket.timeout:
                break
        return b"".join(chunks).decode("utf-8", errors="ignore")

    def read_until(self, patterns, timeout: float = 10.0) -> str:
        deadline = time.time() + timeout
        out = ""
        regexes = [re.compile(p, re.I) for p in patterns]
        while time.time() < deadline:
            chunk = self.read_some(0.3)
            if chunk:
                out += chunk
                if any(rx.search(out) for rx in regexes):
                    return out
        return out

    def send(self, line: str):
        self.sock.sendall((line + "\r\n").encode("utf-8"))


# ==============================================================================
# MikroTik RouterOS Provisioning
# ==============================================================================
def ros_login(host: str, port: int, user: str, password: str):
    tn = SimpleTelnet(host, port, timeout=8.0)
    tn.send("")
    buf = tn.read_until([r"login:", r"\]\s*>", r"password:"], timeout=8.0)
    if re.search(r"\]\s*>", buf):
        return tn, True
    if re.search(r"login:", buf, re.I):
        tn.send(user)
        buf2 = tn.read_until([r"password:", r"\]\s*>", r"login failed", r"do you want to see"], timeout=8.0)
        if re.search(r"password:", buf2, re.I):
            tn.send(password)
            buf3 = tn.read_until([r"\]\s*>", r"do you want to see", r"login failed", r"new password", r"login:"], timeout=8.0)
            if re.search(r"do you want to see", buf3, re.I):
                tn.send("n")
                buf3 = tn.read_until([r"\]\s*>", r"new password"], timeout=6.0)
            if re.search(r"new password", buf3, re.I):
                # Force-change prompt on first ROSv7 boot -> set NEW_PASS
                tn.send(NEW_PASS)
                tn.read_until([r"repeat new password"], timeout=5.0)
                tn.send(NEW_PASS)
                buf3 = tn.read_until([r"\]\s*>"], timeout=6.0)
            if re.search(r"\]\s*>", buf3):
                return tn, True
        elif re.search(r"do you want to see", buf2, re.I):
            tn.send("n")
            tn.read_until([r"\]\s*>"], timeout=5.0)
            return tn, True
        elif re.search(r"\]\s*>", buf2):
            return tn, True
    tn.close()
    return None, False


def configure_mikrotik(name: str, host: str, port: int, ip_entries, minimal: bool):
    # Step 1: Login as lab first (idempotent); fallback to default admin (blank)
    tn, ok = ros_login(host, port, NEW_USER, NEW_PASS)
    logged_in_as_lab = ok
    if not ok:
        tn, ok = ros_login(host, port, "admin", "")
    if not ok:
        # Try admin with NEW_PASS (in case first boot already changed admin password)
        tn, ok = ros_login(host, port, "admin", NEW_PASS)
    if not ok or tn is None:
        return "FAILED (login failed - check node boot state)"

    try:
        if not logged_in_as_lab:
            # Step 2: Create lab / Dual-Stack user (full group)
            tn.send(f'/user add name={NEW_USER} password="{NEW_PASS}" group=full')
            tn.read_until([r"\]\s*>"], timeout=5.0)
            tn.send(f'/user set [find name={NEW_USER}] password="{NEW_PASS}" group=full')
            tn.read_until([r"\]\s*>"], timeout=5.0)
            tn.close()
            time.sleep(0.4)

            # Step 3: Re-login as lab / Dual-Stack BEFORE removing default admin!
            tn, ok = ros_login(host, port, NEW_USER, NEW_PASS)
            if not ok or tn is None:
                return "FAILED (could not re-login as lab; admin NOT removed)"

        # Step 4: Remove default admin user safely (only when logged in as lab!)
        tn.send('/user remove [find name=admin]')
        tn.read_until([r"\]\s*>"], timeout=5.0)

        # Step 5: Set identity
        tn.send(f'/system identity set name="{name}"')
        tn.read_until([r"\]\s*>"], timeout=5.0)

        # Step 6: On RouterOS v6, enable ipv6 package if disabled
        rebooted = False
        if name in ROSV6_NODES:
            tn.send('/system package print where name="ipv6"')
            pkg_out = tn.read_until([r"\]\s*>"], timeout=6.0)
            if re.search(r"\bX\b.*ipv6|ipv6.*\bX\b", pkg_out, re.I) or "disabled" in pkg_out.lower():
                tn.send('/system package enable ipv6')
                tn.read_until([r"\]\s*>"], timeout=5.0)
                tn.send('/system reboot')
                time.sleep(0.3)
                tn.send('y')
                rebooted = True
                return "OK + REBOOTING (ROSv6 ipv6 enabled - re-run once booted for IPv6 IPs)"

        # Step 7: Rename interfaces using default-name (idempotent!) & apply base IPv4/IPv6
        if not minimal and ip_entries:
            for default_if, new_if, v4, v6, desc in ip_entries:
                tn.send(f'/interface ethernet set [find default-name="{default_if}"] name="{new_if}" comment="{desc}"')
                tn.read_until([r"\]\s*>"], timeout=4.0)
                if v4:
                    tn.send(f'/ip address add address={v4} interface="{new_if}" comment="{desc}"')
                    tn.read_until([r"\]\s*>"], timeout=4.0)
                if v6:
                    tn.send(f'/ipv6 address add address={v6} interface="{new_if}" advertise=no comment="{desc}"')
                    tn.read_until([r"\]\s*>"], timeout=4.0)

        return "OK (admin removed, user=lab)" if not rebooted else "OK"
    finally:
        if tn:
            tn.close()


# ==============================================================================
# Cisco IOL L2 Switch Provisioning
# ==============================================================================
def configure_cisco_iol(name: str, host: str, port: int):
    tn = SimpleTelnet(host, port, timeout=8.0)
    try:
        tn.send("")
        buf = tn.read_until([r"\[yes/no\]", r"Username:", r"Password:", r"[>#]"], timeout=8.0)
        if re.search(r"\[yes/no\]", buf, re.I):
            tn.send("no")
            buf = tn.read_until([r"RETURN", r"[>#]"], timeout=10.0)
            tn.send("")
            buf = tn.read_until([r"[>#]"], timeout=6.0)
        if re.search(r"Username:", buf, re.I):
            tn.send(NEW_USER)
            tn.read_until([r"Password:"], timeout=5.0)
            tn.send(NEW_PASS)
            buf = tn.read_until([r"[>#]"], timeout=6.0)
        if re.search(r">\s*$", buf):
            tn.send("enable")
            buf2 = tn.read_until([r"Password:", r"#"], timeout=5.0)
            if re.search(r"Password:", buf2, re.I):
                tn.send(NEW_PASS)
                tn.read_until([r"#"], timeout=5.0)

        cmds = [
            "configure terminal",
            f"hostname {name}",
            f"username {NEW_USER} privilege 15 secret {NEW_PASS}",
            "no ip domain-lookup",
            "line vty 0 4",
            "login local",
            "transport input ssh telnet",
            "exit",
            "end",
            "write memory",
        ]
        for c in cmds:
            tn.send(c)
            tn.read_until([r"\(config[^)]*\)#", r"#", r"\[OK\]"], timeout=5.0)
        return "OK (hostname + user=lab priv 15)"
    except Exception as exc:
        return f"FAILED ({exc})"
    finally:
        tn.close()


# ==============================================================================
# PNetLab / EVE-NG Local REST API Discovery
# ==============================================================================
def discover_nodes(base_url: str, ui_user: str, ui_pass: str, lab_path: str):
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    cj = http.cookiejar.CookieJar()
    opener = urllib.request.build_opener(
        urllib.request.HTTPSHandler(context=ctx),
        urllib.request.HTTPCookieProcessor(cj),
    )

    # 1. Login
    login_data = json.dumps({"username": ui_user, "password": ui_pass, "html5": "0"}).encode()
    req = urllib.request.Request(
        f"{base_url}/api/auth/login",
        data=login_data,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    opener.open(req, timeout=10)

    # 2. Try lab paths
    paths_to_try = [lab_path] if lab_path else DEFAULT_LAB_PATHS
    for lp in paths_to_try:
        enc = urllib.parse.quote(lp.lstrip("/"), safe="/")
        url = f"{base_url}/api/labs/{enc}/nodes"
        try:
            with opener.open(url, timeout=10) as resp:
                payload = json.loads(resp.read().decode("utf-8"))
                if payload.get("data"):
                    return payload["data"], lp
        except urllib.error.HTTPError:
            continue
    raise RuntimeError(f"Could not find Dual-Stack_LAB.unl in API. Tried: {paths_to_try}. Pass --lab /path/to/Dual-Stack_LAB.unl")


def parse_console_host_port(url_str: str, fallback_host: str):
    if not url_str:
        return None, None
    # e.g. telnet://127.0.0.1:32769 or telnet://:32769
    m = re.match(r"telnet://([^:]*):(\d+)", url_str)
    if not m:
        return None, None
    h = m.group(1) or fallback_host
    if h in ("0.0.0.0", ""):
        h = "127.0.0.1"
    return h, int(m.group(2))


def main():
    parser = argparse.ArgumentParser(description="Auto-configure Dual-Stack_LAB in PNetLab / EVE-NG")
    parser.add_argument("--url", default="http://127.0.0.1", help="PNetLab/EVE-NG base URL")
    parser.add_argument("--user", default="admin", help="PNetLab/EVE-NG Web UI username")
    parser.add_argument("--password", default="", help="PNetLab/EVE-NG Web UI password")
    parser.add_argument("--lab", default="", help="Lab path e.g. /Dual-Stack_LAB.unl")
    parser.add_argument("--minimal", action="store_true", help="Only set identity, user=lab (remove admin), ROSv6 ipv6")
    args = parser.parse_args()

    print("=" * 68)
    print("  Dual-Stack_LAB Auto-Configurator  (user: lab / pass: Dual-Stack)")
    print("=" * 68)

    ui_pass = args.password
    if not ui_pass:
        ui_pass = getpass.getpass(f"PNetLab/EVE-NG Web UI password for '{args.user}': ")

    nodes, used_path = discover_nodes(args.url.rstrip("/"), args.user, ui_pass, args.lab)
    print(f"Found {len(nodes)} nodes in {used_path}\n")

    parsed_host = urllib.parse.urlparse(args.url).hostname or "127.0.0.1"
    ip_map = build_mikrotik_ip_map()

    targets = []
    for nid, info in nodes.items():
        if info.get("status") != 2:
            continue
        name = info.get("name", "")
        if info.get("template") == "mikrotik" or name in CISCO_IOL_SWITCHES:
            h, p = parse_console_host_port(info.get("url", ""), parsed_host)
            if h and p:
                targets.append((name, info.get("template", ""), h, p))

    if not targets:
        print("No running MikroTik / Cisco IOL nodes found. Start your nodes first and re-run!")
        sys.exit(1)

    targets.sort(key=lambda x: x[0])
    print(f"Configuring {len(targets)} running nodes (default 'admin' will be REMOVED on MikroTik)...\n")

    ok_cnt = 0
    for idx, (name, tmpl, h, p) in enumerate(targets, start=1):
        prefix = f"[{idx:2d}/{len(targets):2d}] {name:20s} ({h}:{p}) ... "
        sys.stdout.write(prefix)
        sys.stdout.flush()
        try:
            if name in CISCO_IOL_SWITCHES or tmpl == "iol":
                res = configure_cisco_iol(name, h, p)
            else:
                res = configure_mikrotik(name, h, p, ip_map.get(name, []), args.minimal)
        except Exception as exc:
            res = f"FAILED ({exc})"
        print(res)
        if res.startswith("OK"):
            ok_cnt += 1

    print("\n" + "=" * 68)
    print(f"Done! {ok_cnt}/{len(targets)} nodes configured.")
    print(f"Login to all MikroTik & Cisco IOL nodes with -> user: {NEW_USER} | pass: {NEW_PASS}")
    print("=" * 68)


if __name__ == "__main__":
    main()
