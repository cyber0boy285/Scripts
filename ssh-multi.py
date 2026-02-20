#!/usr/bin/env python3
import argparse
import subprocess
import shutil
import sys
import os
import time
import socket

# ----------------------
# Check & install missing packages
# ----------------------
required_packages = ["paramiko", "pyperclip"]
for pkg in required_packages:
    try:
        __import__(pkg)
    except ImportError:
        print(f"[!] Package '{pkg}' not found. Installing...")
        subprocess.check_call([sys.executable, "-m", "pip", "install", pkg])

import paramiko
import pyperclip

# ----------------------
# Attempt SSH login using Paramiko
# ----------------------
def attempt_ssh(ip, port, username, password, timeout=5):
    try:
        client = paramiko.SSHClient()
        client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
        client.connect(
            hostname=ip,
            port=port,
            username=username,
            password=password,
            timeout=timeout,
            banner_timeout=timeout,
            auth_timeout=timeout
        )
        client.close()
        return True
    except (paramiko.AuthenticationException, paramiko.SSHException, socket.error):
        return False

# ----------------------
# Launch xterm + sshpass for GUI SSH
# ----------------------
def launch_xterm_for_host(host_line):
    try:
        ip_port, creds = host_line.split()
        ip, port = ip_port.split(":")
        username, password = creds.split("@")
        port = int(port)
    except ValueError:
        print("[!] Invalid host line format.")
        return

    try:
        pyperclip.copy(password)
        print(f"[+] SSH password for {username}@{ip} copied to clipboard.")
    except Exception as e:
        print(f"[!] Failed to copy password: {e}")

    ssh_cmd = (
        f"sshpass -p '{password}' ssh "
        f"-o StrictHostKeyChecking=no "
        f"-o UserKnownHostsFile=/dev/null "
        f"-p {port} {username}@{ip}; exec bash"
    )

    terminal = shutil.which("xterm")
    if not terminal:
        print("[!] xterm not found. Please install xterm.")
        return

    subprocess.Popen([terminal, "-hold", "-e", f"bash -c \"{ssh_cmd}\""])
    time.sleep(0.2)

# ----------------------
# List active hosts
# ----------------------
def list_active_hosts(file):
    if not os.path.exists(file):
        print("[!] Active hosts file not found.")
        return []
    with open(file, "r") as f:
        hosts = [line.strip() for line in f if line.strip()]
    for i, host in enumerate(hosts, 1):
        print(f"{i}. {host}")
    return hosts

# ----------------------
# Scan hosts for active SSH
# ----------------------
def scan_active_hosts(input_file, output_file):
    active_hosts = []
    with open(input_file, "r") as infile:
        lines = [l.strip() for l in infile if l.strip()]

    for line in lines:
        try:
            target, creds = line.split()
            ip, port = target.split(":")
            username, password = creds.split("@")
            port = int(port)
        except ValueError:
            print(f"[!] Skipping invalid line: {line}")
            continue

        print(f"[*] Checking {ip}:{port} ({username})")
        if attempt_ssh(ip, port, username, password):
            print(f"[+] SUCCESS: {line}")
            active_hosts.append(line)
        else:
            print(f"[-] Failed: {ip}:{port}")

    if active_hosts:
        with open(output_file, "w") as outfile:
            for host in active_hosts:
                outfile.write(host + "\n")
        print(f"\n[+] Active hosts saved to {output_file}")
    else:
        print("\n[!] No active hosts found.")

# ----------------------
# Network scan using nmap and update input file
# ----------------------
def scan_network_and_update_input(network_cidr, input_file, replace_existing=False, nmap_args=""):
    nmap_cmd = ["nmap", "-n", "-p", "22", "--open", "-oG", "-", network_cidr] + nmap_args.split()
    try:
        result = subprocess.run(nmap_cmd, capture_output=True, text=True, check=True)
    except FileNotFoundError:
        print("[!] nmap not found. Please install nmap.")
        return
    except subprocess.CalledProcessError as e:
        print("[!] nmap error:", e)
        return

    hosts_found = []
    for line in result.stdout.splitlines():
        if line.startswith("Host:"):
            parts = line.split()
            if len(parts) >= 2:
                ip = parts[1]
                hosts_found.append(ip)

    # Remove duplicates while preserving order
    hosts_found = list(dict.fromkeys(hosts_found))

    if not hosts_found:
        print("[!] No hosts with port 22 found.")
        return
        
    print(f"[+] Found {len(hosts_found)} hosts with SSH open:")
    for ip in hosts_found:
        print("   -", ip)

    # Ask once for username/password
    username = input("Enter default SSH username for all hosts: ").strip()
    password = input("Enter default SSH password for all hosts: ").strip()

    new_lines = [f"{ip}:22 {username}@{password}" for ip in hosts_found]

    mode = "w" if replace_existing else "a"
    action = "replaced" if replace_existing else "appended"
    print(f"[+] {action.capitalize()} input file: {input_file}")

    with open(input_file, mode) as f:
        for line in new_lines:
            f.write(line + "\n")

    print(f"[+] {len(new_lines)} hosts added to {input_file}.")

# ----------------------
# Interactive session launcher
# ----------------------
def manage_sessions(active_file):
    while True:
        print("\n=== SSH Multi-Session Manager ===")
        print("1. List active hosts")
        print("2. Launch SSH session for selected host")
        print("3. Exit")

        choice = input("Select option: ").strip()

        if choice == "1":
            list_active_hosts(active_file)
        elif choice == "2":
            hosts = list_active_hosts(active_file)
            if not hosts:
                continue
            sel = input("Enter host number to launch: ").strip()
            if sel.isdigit() and 1 <= int(sel) <= len(hosts):
                launch_xterm_for_host(hosts[int(sel) - 1])
            else:
                print("Invalid selection.")
        elif choice == "3":
            break
        else:
            print("Invalid choice.")

# ----------------------
# Main
# ----------------------
def main():
    parser = argparse.ArgumentParser(
        description="SSH Multi-Session Manager with automated package checks",
        epilog="""Example usage:
  python3 ssh_manager.py -i hosts.txt -o active_hosts.txt --scan
  python3 ssh_manager.py -i hosts.txt -o active_hosts.txt --network-scan 172.22.0.0/24
"""
    )
    parser.add_argument("-i", "--input", required=True, help="Input file with ip:port username@password")
    parser.add_argument("-o", "--output", required=True, help="Output file for active hosts")
    parser.add_argument("-s", "--scan", action="store_true", help="Scan input file for active SSH hosts")
    parser.add_argument("-n", "--network-scan", help="Scan network CIDR (e.g., 192.168.1.0/24) for SSH (port 22)")
    parser.add_argument("--nmap-args", default="", help="Extra arguments for nmap scan")
    parser.add_argument("--replace-input", action="store_true", help="Replace input file instead of appending when network scanning")

    args = parser.parse_args()

    if args.network_scan:
        scan_network_and_update_input(args.network_scan, args.input, replace_existing=args.replace_input, nmap_args=args.nmap_args)

    if args.scan:
        scan_active_hosts(args.input, args.output)

    manage_sessions(args.output)

if __name__ == "__main__":
    main()