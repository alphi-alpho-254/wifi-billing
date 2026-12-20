import os
import json
import sqlite3
import subprocess
import threading
import time
import re
import random
import string
import secrets
import signal
import socketserver
from datetime import datetime
from flask import Flask, request, render_template, redirect, session, jsonify
from dnslib import DNSRecord, DNSHeader, RR, A, QTYPE
import pydivert
import requests

try:
    from local_config import (
        ADMIN_PASSWORD,
        NGROK_DOMAIN,
        OWNER_NAME,
        OWNER_PHONE,
        PAYHERO_AUTH_TOKEN,
        PAYHERO_CHANNEL_ID,
        SMS_SECRET_TOKEN,
    )
except ImportError:
    PAYHERO_CHANNEL_ID = int(os.environ.get("PAYHERO_CHANNEL_ID", "16808"))
    PAYHERO_AUTH_TOKEN = os.environ.get("PAYHERO_AUTH_TOKEN", "")
    NGROK_DOMAIN = os.environ.get("NGROK_DOMAIN", "")
    OWNER_PHONE = os.environ.get("OWNER_PHONE", "")
    OWNER_NAME = os.environ.get("OWNER_NAME", "Hotspot Owner")
    ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "")
    SMS_SECRET_TOKEN = os.environ.get("SMS_SECRET_TOKEN", "")

NGROK_CALLBACK_URL = "https://" + NGROK_DOMAIN + "/stk_callback"

HOTSPOT_IP = "192.168.137." + "1"
SUBNET = "192.168.137." + "0/24"
UPSTREAM_DNS = ("8.8.8." + "8", 53)

PACKAGES = [
    {"name": "1 Hour", "minutes": 60, "price": 5},
    {"name": "6 Hours", "minutes": 360, "price": 10},
    {"name": "10 Hours", "minutes": 600, "price": 15},
    {"name": "24 Hours", "minutes": 1440, "price": 25},
    {"name": "1 Week", "minutes": 10080, "price": 120},
    {"name": "2 Weeks", "minutes": 20160, "price": 190},
    {"name": "1 Month (30 Days)", "minutes": 43200, "price": 250},
]



AUTHENTICATED_IPS = set()
AUTH_LOCK = threading.Lock()
HOTSPOT_CLIENT_MACS = set()
HOTSPOT_PRESENCE_LOCK = threading.Lock()
HOTSPOT_PRESENCE_LAST_SUCCESS = 0.0


def normalize_mac(mac):
    return re.sub(r"[:-]", "", mac or "").lower()


def refresh_hotspot_presence():
    global HOTSPOT_CLIENT_MACS, HOTSPOT_PRESENCE_LAST_SUCCESS
    script_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "get_hotspot_clients.ps1")
    while True:
        try:
            output = subprocess.check_output(
                ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", script_path],
                timeout=10,
                stderr=subprocess.DEVNULL,
            )
            clients = json.loads(output.decode("utf-8-sig"))
            if not isinstance(clients, list) or not all(isinstance(mac, str) for mac in clients):
                raise ValueError("Unexpected tethering client response")
            current_macs = {normalize_mac(mac) for mac in clients if normalize_mac(mac)}
            with HOTSPOT_PRESENCE_LOCK:
                HOTSPOT_CLIENT_MACS = current_macs
                HOTSPOT_PRESENCE_LAST_SUCCESS = time.time()
        except Exception:
            # Keep the last snapshot, but the admin UI will mark it Unknown once stale.
            pass
        time.sleep(5)


def get_hotspot_presence():
    with HOTSPOT_PRESENCE_LOCK:
        is_fresh = HOTSPOT_PRESENCE_LAST_SUCCESS and time.time() - HOTSPOT_PRESENCE_LAST_SUCCESS <= 15
        return is_fresh, set(HOTSPOT_CLIENT_MACS)

app = Flask(__name__)
app.secret_key = secrets.token_hex(32)

def get_db():
    conn = sqlite3.connect("hotspot.db", timeout=10)
    conn.execute("PRAGMA busy_timeout = 10000")
    return conn


def package_for_payment(amount, minutes):
    return next((pkg for pkg in PACKAGES
                 if pkg["price"] == amount and pkg["minutes"] == minutes), None)

def init_db():
    conn = get_db()
    c = conn.cursor()
    c.execute("CREATE TABLE IF NOT EXISTS sessions (mac TEXT PRIMARY KEY, ip TEXT, package TEXT, expiry REAL)")
    c.execute("CREATE TABLE IF NOT EXISTS vouchers (code TEXT PRIMARY KEY, minutes INTEGER, price INTEGER DEFAULT 0, used INTEGER DEFAULT 0)")
    c.execute("CREATE TABLE IF NOT EXISTS mpesa_sms (mpesa_code TEXT PRIMARY KEY, sender_phone TEXT, amount INTEGER, minutes INTEGER, used INTEGER DEFAULT 0, received_at TEXT)")
    c.execute("CREATE TABLE IF NOT EXISTS transactions (id INTEGER PRIMARY KEY AUTOINCREMENT, phone TEXT, mac TEXT, amount INTEGER, minutes INTEGER, ref_code TEXT, created_at TEXT)")
    c.execute("CREATE TABLE IF NOT EXISTS trials (mac TEXT PRIMARY KEY, used_at TEXT)")
    c.execute("CREATE TABLE IF NOT EXISTS stk_requests (ref TEXT PRIMARY KEY, mac TEXT, ip TEXT, amount INTEGER, minutes INTEGER, status TEXT DEFAULT 'PENDING', reason TEXT DEFAULT '')")
    try:
        c.execute("ALTER TABLE stk_requests ADD COLUMN reason TEXT DEFAULT ''")
    except Exception:
        pass
    conn.commit()
    conn.close()
def get_mac_from_ip(ip):
    if ip in (HOTSPOT_IP, "127.0.0.1"):
        return "ADMIN-PC"
    try:
        output = subprocess.check_output(["arp", "-a", ip], timeout=2).decode(errors="ignore")
        match = re.search(r"([0-9a-fA-F]{2}[-:]){5}[0-9a-fA-F]{2}", output)
        if match:
            return match.group(0).replace("-", ":").lower()
    except Exception:
        pass
    return None

def setup_base_firewall():
    for name in ["Hotspot_Failsafe_Block", "Hotspot_Block_All", "Hotspot_Allow_Portal", "Hotspot_Allow_DNS", "Hotspot_Allow_Router_Webhook"]:
        subprocess.run(f'netsh advfirewall firewall delete rule name="{name}"', shell=True, stderr=subprocess.DEVNULL, stdout=subprocess.DEVNULL)
    subprocess.run(f'netsh advfirewall firewall add rule name="Hotspot_Allow_Portal" dir=in action=allow protocol=TCP localport=80 remoteip={SUBNET} profile=any', shell=True, stdout=subprocess.DEVNULL)
    subprocess.run(f'netsh advfirewall firewall add rule name="Hotspot_Allow_DNS" dir=in action=allow protocol=UDP localport=53 remoteip={SUBNET} profile=any', shell=True, stdout=subprocess.DEVNULL)
    subprocess.run('netsh advfirewall firewall add rule name="Hotspot_Allow_Router_Webhook" dir=in action=allow protocol=TCP localport=80 remoteip=192.168.100.0/24 profile=any', shell=True, stdout=subprocess.DEVNULL)

def grant_access(ip, mac, minutes, pkg_name):
    expiry = time.time() + (minutes * 60)
    conn = get_db()
    c = conn.cursor()
    c.execute("INSERT OR REPLACE INTO sessions (mac, ip, package, expiry) VALUES (?, ?, ?, ?)", (mac, ip, pkg_name, expiry))
    conn.commit()
    conn.close()
    with AUTH_LOCK:
        AUTHENTICATED_IPS.add(ip)
    print(f"[+] GRANTED: {mac} ({ip}) -> {pkg_name} ({minutes} mins)")

def is_authenticated(mac):
    if not mac:
        return False
    conn = get_db()
    c = conn.cursor()
    c.execute("SELECT expiry FROM sessions WHERE mac = ?", (mac,))
    row = c.fetchone()
    conn.close()
    return bool(row and row[0] > time.time())

def refresh_auth_cache():
    global AUTHENTICATED_IPS
    while True:
        try:
            arp_out = subprocess.check_output(["arp", "-a"], timeout=3).decode(errors="ignore")
            mac_to_ip = {}
            for line in arp_out.splitlines():
                m = re.search(r"(192\.168\.137\.\d+)\s+(([0-9a-fA-F]{2}[-:]){5}[0-9a-fA-F]{2})", line)
                if m:
                    mac_to_ip[m.group(2).replace("-", ":").lower()] = m.group(1)
            conn = get_db()
            c = conn.cursor()
            c.execute("SELECT mac, ip FROM sessions WHERE expiry > ?", (time.time(),))
            new_ips = set()
            for mac, saved_ip in c.fetchall():
                current_ip = mac_to_ip.get(mac, saved_ip)
                new_ips.add(current_ip)
                if current_ip != saved_ip:
                    c.execute("UPDATE sessions SET ip = ? WHERE mac = ?", (current_ip, mac))
            conn.commit()
            conn.close()
            with AUTH_LOCK:
                AUTHENTICATED_IPS = new_ips
        except Exception:
            pass
        time.sleep(2)

def build_spoofed_dns(raw_dns):
    req = DNSRecord.parse(raw_dns)
    reply = DNSRecord(DNSHeader(id=req.header.id, qr=1, aa=1, ra=1), q=req.q)
    if req.q.qtype == QTYPE.A:
        reply.add_answer(RR(str(req.q.qname), QTYPE.A, rdata=A(HOTSPOT_IP), ttl=5))
    return reply.pack()

def packet_filter_worker():
    flt = (
        "ip and ("
        "(ip.SrcAddr >= 192.168.137.2 and ip.SrcAddr <= 192.168.137.254) or "
        "(ip.DstAddr >= 192.168.137.2 and ip.DstAddr <= 192.168.137.254)"
        ")"
    )
    print("[*] Kernel NAT + Inline DNS Interceptor active...")
    with pydivert.WinDivert(flt, layer=pydivert.Layer.NETWORK_FORWARD) as w:
        for packet in w:
            src = packet.src_addr
            dst = packet.dst_addr
            with AUTH_LOCK:
                allowed = (src in AUTHENTICATED_IPS) or (dst in AUTHENTICATED_IPS)
            if allowed:
                w.send(packet)
                continue
            if packet.udp and packet.dst_port == 53 and src.startswith("192.168.137.") and packet.payload:
                try:
                    ans = build_spoofed_dns(bytes(packet.payload))
                    packet.src_addr, packet.dst_addr = dst, src
                    packet.src_port, packet.dst_port = 53, packet.src_port
                    packet.payload = ans
                    packet.direction = pydivert.Direction.INBOUND
                    packet.recalculate_checksums()
                    w.send(packet)
                except Exception:
                    pass
                continue
            if packet.udp and packet.dst_port == 443:
                continue
            if packet.tcp and not packet.tcp.rst and src.startswith("192.168.137."):
                packet.src_addr, packet.dst_addr = dst, src
                packet.src_port, packet.dst_port = packet.dst_port, packet.src_port
                packet.tcp.seq_num, packet.tcp.ack_num = (
                    packet.tcp.ack_num,
                    (packet.tcp.seq_num + max(len(packet.payload), 1)) & 0xFFFFFFFF,
                )
                packet.tcp.rst = True
                packet.tcp.ack = True
                packet.tcp.syn = False
                packet.tcp.fin = False
                packet.tcp.psh = False
                packet.payload = b""
                packet.direction = pydivert.Direction.INBOUND
                packet.recalculate_checksums()
                w.send(packet)

def local_dns_interceptor():
    flt = "inbound and udp and udp.DstPort == 53 and ip.SrcAddr >= 192.168.137.2 and ip.SrcAddr <= 192.168.137.254"
    with pydivert.WinDivert(flt, layer=pydivert.Layer.NETWORK) as w:
        for packet in w:
            src = packet.src_addr
            with AUTH_LOCK:
                allowed = src in AUTHENTICATED_IPS
            if allowed or not packet.payload:
                w.send(packet)
                continue
            try:
                ans = build_spoofed_dns(bytes(packet.payload))
                packet.src_addr, packet.dst_addr = packet.dst_addr, src
                packet.src_port, packet.dst_port = 53, packet.src_port
                packet.payload = ans
                packet.direction = pydivert.Direction.OUTBOUND
                packet.recalculate_checksums()
                w.send(packet)
            except Exception:
                w.send(packet)

def start_dns_server():
    print("[*] Inline DNS handled inside WinDivert (no port 53 conflict).")

def session_watchdog():
    while True:
        try:
            conn = get_db()
            c = conn.cursor()
            c.execute("SELECT mac, ip FROM sessions WHERE expiry <= ?", (time.time(),))
            for mac, ip in c.fetchall():
                print(f"[-] EXPIRED: {mac} ({ip}) disconnected.")
                with AUTH_LOCK:
                    AUTHENTICATED_IPS.discard(ip)
                c.execute("DELETE FROM sessions WHERE mac = ?", (mac,))
            conn.commit()
            conn.close()
        except Exception:
            pass
        time.sleep(1)
def format_remaining(seconds):
    if seconds <= 0:
        return "0 mins"
    days = int(seconds // 86400)
    hours = int((seconds % 86400) // 3600)
    mins = int((seconds % 3600) // 60)
    parts = []
    if days > 0:
        parts.append(f"{days}d")
    if hours > 0:
        parts.append(f"{hours}h")
    parts.append(f"{mins}m")
    return " ".join(parts)

def parse_mpesa_sms(text):
    code_match = re.search(r"\b([A-Z0-9]{10})\b", text.upper())
    amt_match = re.search(r"Ksh\s*([0-9,]+(?:\.[0-9]{2})?)", text, re.IGNORECASE)
    phone_match = re.search(r"\b(0[17][0-9]{8}|254[17][0-9]{8})\b", text)
    if not code_match or not amt_match:
        return None
    mpesa_code = code_match.group(1).upper()
    amount = int(float(amt_match.group(1).replace(",", "")))
    sender_phone = phone_match.group(1) if phone_match else ""
    if sender_phone.startswith("254"):
        sender_phone = "0" + sender_phone[3:]
    minutes = 0
    for pkg in sorted(PACKAGES, key=lambda x: x["price"], reverse=True):
        if amount >= pkg["price"]:
            minutes = pkg["minutes"]
            break
    if minutes == 0:
        return None
    return mpesa_code, sender_phone, amount, minutes

@app.route("/sms_webhook", methods=["POST"])
def sms_webhook():
    raw_body = request.get_data(as_text=True)
    data = request.get_json(silent=True) or request.form.to_dict()
    token = request.headers.get("X-Token") or data.get("token", "")
    if token != SMS_SECRET_TOKEN:
        return jsonify({"status": "unauthorized"}), 401
    sms_text = data.get("text") or data.get("message") or data.get("msg") or raw_body
    parsed = parse_mpesa_sms(sms_text)
    if not parsed:
        return jsonify({"status": "ignored"}), 200
    mpesa_code, sender_phone, amount, minutes = parsed
    conn = get_db()
    c = conn.cursor()
    c.execute("INSERT OR IGNORE INTO mpesa_sms (mpesa_code, sender_phone, amount, minutes, used, received_at) VALUES (?, ?, ?, ?, 0, ?)",
              (mpesa_code, sender_phone, amount, minutes, datetime.now().strftime("%Y-%m-%d %H:%M")))
    conn.commit()
    conn.close()
    print(f"[$$$] M-PESA SMS LOGGED: {mpesa_code} | Ksh {amount} from {sender_phone} -> {minutes} mins")
    return jsonify({"status": "saved", "code": mpesa_code, "minutes": minutes}), 200

@app.before_request
def intercept_external_http():
    if request.path.startswith("/admin") or request.path.startswith("/sms_webhook") or request.path.startswith("/stk_callback"):
        return None
    host = request.host.split(":")[0]
    if not host.startswith("192.168.") and host not in ("localhost", "127.0.0.1"):
        if is_authenticated(get_mac_from_ip(request.remote_addr)):
            return None
        return redirect("http://" + HOTSPOT_IP + "/", code=302)


@app.after_request
def prevent_captive_check_caching(response):
    # Captive portal probes must be re-evaluated after a device changes networks.
    response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
    response.headers["Pragma"] = "no-cache"
    response.headers["Expires"] = "0"
    return response

@app.route("/generate_204")
@app.route("/gen_204")
@app.route("/hotspot-detect.html")
@app.route("/connecttest.txt")
@app.route("/ncsi.txt")
@app.route("/redirect")
@app.route("/success.txt")
@app.route("/library/test/success.html")
@app.route("/canonical.html")
def captive_probe():
    if is_authenticated(get_mac_from_ip(request.remote_addr)):
        if request.path == "/connecttest.txt":
            return "Microsoft Connect Test", 200, {"Content-Type": "text/plain; charset=utf-8"}
        if request.path == "/ncsi.txt":
            return "Microsoft NCSI", 200, {"Content-Type": "text/plain; charset=utf-8"}
        if request.path == "/hotspot-detect.html":
            return "<HTML><HEAD><TITLE>Success</TITLE></HEAD><BODY>Success</BODY></HTML>", 200
        return "", 204
    return redirect("http://" + HOTSPOT_IP + "/", code=302)

@app.route("/")
@app.errorhandler(404)
def index(e=None):
    if request.path.startswith("/admin") or request.path.startswith("/sms_webhook") or request.path.startswith("/stk_callback"):
        return "Not Found", 404
    client_ip = request.remote_addr
    mac = get_mac_from_ip(client_ip) or "Unknown"
    conn = get_db()
    c = conn.cursor()
    c.execute("SELECT package, expiry FROM sessions WHERE mac = ? AND expiry > ?", (mac, time.time()))
    row = c.fetchone()
    conn.close()
    if row:
        with AUTH_LOCK:
            AUTHENTICATED_IPS.add(client_ip)
        rem_text = format_remaining(row[1] - time.time())
        return render_template("portal.html", mac=mac, packages=PACKAGES, owner_phone=OWNER_PHONE, owner_name=OWNER_NAME,
                               success=f"ONLINE ({row[0]}) - Time Remaining: {rem_text}", error=session.pop("error", None))
    return render_template("portal.html", mac=mac, packages=PACKAGES, owner_phone=OWNER_PHONE, owner_name=OWNER_NAME,
                           error=session.pop("error", None), success=None)

@app.route("/trial", methods=["POST"])
def free_trial():
    client_ip = request.remote_addr
    mac = get_mac_from_ip(client_ip)
    if not mac:
        session["error"] = "Could not detect device MAC. Reconnect Wi-Fi."
        return redirect("/")
    conn = get_db()
    c = conn.cursor()
    c.execute("BEGIN IMMEDIATE")
    c.execute("SELECT mac FROM trials WHERE mac = ?", (mac,))
    if c.fetchone():
        conn.close()
        session["error"] = "You have already used your 3-minute free trial. Please pay via M-Pesa."
        return redirect("/")
    c.execute("INSERT INTO trials (mac, used_at) VALUES (?, ?)", (mac, datetime.now().strftime("%Y-%m-%d %H:%M")))
    conn.commit()
    conn.close()
    grant_access(client_ip, mac, 3, "3 Mins Free Trial")
    return redirect("/")

@app.route("/verify", methods=["POST"])
def verify_payment():
    user_input = request.form.get("code_or_phone", "").strip().upper()
    client_ip = request.remote_addr
    mac = get_mac_from_ip(client_ip)
    if not mac:
        session["error"] = "Could not detect device MAC. Reconnect Wi-Fi."
        return redirect("/")
    norm_phone = user_input
    if norm_phone.startswith("+254"):
        norm_phone = "0" + norm_phone[4:]
    elif norm_phone.startswith("254") and len(norm_phone) == 12:
        norm_phone = "0" + norm_phone[3:]
    conn = get_db()
    c = conn.cursor()
    c.execute("BEGIN IMMEDIATE")
    c.execute("SELECT 1 FROM transactions WHERE ref_code = ?", (user_input,))
    if c.fetchone():
        conn.close()
        session["error"] = "This M-Pesa code or voucher has already been used."
        return redirect("/")
    c.execute("SELECT mpesa_code, sender_phone, amount, minutes FROM mpesa_sms WHERE used = 0 AND (mpesa_code = ? OR sender_phone = ?) ORDER BY rowid DESC LIMIT 1",
              (user_input, norm_phone))
    sms_row = c.fetchone()
    if sms_row:
        mpesa_code, sender_phone, amount, minutes = sms_row
        c.execute("UPDATE mpesa_sms SET used = 1 WHERE mpesa_code = ? AND used = 0", (mpesa_code,))
        if c.rowcount != 1:
            conn.rollback()
            conn.close()
            session["error"] = "This payment was just used. Please try again."
            return redirect("/")
        c.execute("INSERT INTO transactions (phone, mac, amount, minutes, ref_code, created_at) VALUES (?, ?, ?, ?, ?, ?)",
                  (sender_phone or "MPESA", mac, amount, minutes, mpesa_code, datetime.now().strftime("%Y-%m-%d %H:%M")))
        conn.commit()
        conn.close()
        grant_access(client_ip, mac, minutes, f"M-Pesa Ksh {amount} ({mpesa_code})")
        return redirect("/")
    c.execute("SELECT minutes, price, used FROM vouchers WHERE code = ?", (user_input,))
    v_row = c.fetchone()
    if v_row and v_row[2] == 0:
        minutes, price, _ = v_row
        c.execute("UPDATE vouchers SET used = 1 WHERE code = ? AND used = 0", (user_input,))
        if c.rowcount != 1:
            conn.rollback()
            conn.close()
            session["error"] = "This voucher was just used. Please try again."
            return redirect("/")
        c.execute("INSERT INTO transactions (phone, mac, amount, minutes, ref_code, created_at) VALUES (?, ?, ?, ?, ?, ?)",
                  ("VOUCHER", mac, price, minutes, user_input, datetime.now().strftime("%Y-%m-%d %H:%M")))
        conn.commit()
        conn.close()
        grant_access(client_ip, mac, minutes, f"Voucher ({user_input})")
        return redirect("/")
    conn.close()
    session["error"] = "Invalid code/phone or payment not received yet. Check and try again."
    return redirect("/")
@app.route("/stk_push", methods=["POST"])
def stk_push():
    phone = request.form.get("phone", "").replace(" ", "").replace("-", "").strip()
    try:
        amount = int(request.form.get("amount", "5"))
        minutes = int(request.form.get("minutes", "60"))
    except (TypeError, ValueError):
        session["error"] = "Choose a valid package and try again."
        return redirect("/")
    package = package_for_payment(amount, minutes)
    if not package:
        session["error"] = "Choose a valid package and try again."
        return redirect("/")
    if not re.fullmatch(r"(?:0[17]\d{8}|254[17]\d{8}|\+254[17]\d{8})", phone):
        session["error"] = "Enter a valid Kenyan M-Pesa phone number."
        return redirect("/")
    client_ip = request.remote_addr
    mac = get_mac_from_ip(client_ip)
    if not mac:
        session["error"] = "Could not detect device MAC. Reconnect Wi-Fi."
        return redirect("/")
    if phone.startswith("0"):
        phone = "254" + phone[1:]
    elif phone.startswith("+254"):
        phone = phone[1:]

    ref = "ALPHI_" + secrets.token_urlsafe(18)
    conn = get_db()
    c = conn.cursor()
    c.execute("INSERT INTO stk_requests (ref, mac, ip, amount, minutes, status, reason) VALUES (?, ?, ?, ?, ?, 'PENDING', '')",
              (ref, mac, client_ip, amount, minutes))
    conn.commit()
    conn.close()

    payload = {
        "amount": amount,
        "phone_number": phone,
        "channel_id": PAYHERO_CHANNEL_ID,
        "provider": "m-pesa",
        "external_reference": ref,
        "callback_url": NGROK_CALLBACK_URL
    }
    headers = {"Authorization": PAYHERO_AUTH_TOKEN, "Content-Type": "application/json"}
    try:
        payhero_url = "https://backend." + "payhero.co.ke" + "/api/v2/payments"
        resp = requests.post(payhero_url, json=payload, headers=headers, timeout=15)
        print(f"[PAYHERO RESPONSE] {resp.status_code}: {resp.text}")
        if resp.status_code in (200, 201):
            resp_json = resp.json()
            payhero_ref = resp_json.get("reference") or resp_json.get("CheckoutRequestID") or ""
            conn = get_db()
            c = conn.cursor()
            c.execute("UPDATE stk_requests SET reason = ? WHERE ref = ?", (payhero_ref, ref))
            conn.commit()
            conn.close()
            return render_template("portal.html", mac=mac, packages=PACKAGES, owner_phone=OWNER_PHONE, owner_name=OWNER_NAME,
                                   success=f"M-Pesa PIN prompt sent to {phone}!", error=None, waiting_ref=ref)

        else:
            session["error"] = f"PayHero error ({resp.status_code}). Check number and try again."
    except Exception:
        session["error"] = "Could not reach M-Pesa gateway. Check internet and try again."
    return redirect("/")

@app.route("/stk_callback", methods=["POST"])
def stk_callback():
    data = request.get_json(silent=True) or {}
    print(f"[STK CALLBACK] {data}")
    resp = data.get("response", data)
    if not isinstance(resp, dict):
        return jsonify({"status": "ignored"}), 400
    ref = resp.get("ExternalReference") or resp.get("external_reference", "")
    status = str(resp.get("Status") or resp.get("status", "")).upper()
    reason = resp.get("ResultDesc") or resp.get("result_desc") or "Cancelled or timed out"
    mpesa_code = resp.get("MpesaReceiptNumber") or resp.get("mpesa_receipt_number") or ref
    phone = resp.get("Phone") or resp.get("phone_number") or "MPESA"

    if ref:
        conn = get_db()
        c = conn.cursor()
        c.execute("SELECT mac, ip, amount, minutes, status FROM stk_requests WHERE ref = ?", (ref,))
        row = c.fetchone()
        if row and row[4] == "PENDING":
            mac, ip, amount, minutes, _ = row
            if status in ("SUCCESS", "COMPLETED", "0"):
                c.execute("UPDATE stk_requests SET status = 'PAID' WHERE ref = ? AND status = 'PENDING'", (ref,))
                if c.rowcount != 1:
                    conn.rollback()
                    conn.close()
                    return jsonify({"status": "ok"}), 200
                c.execute("INSERT INTO transactions (phone, mac, amount, minutes, ref_code, created_at) VALUES (?, ?, ?, ?, ?, ?)",
                          (phone, mac, amount, minutes, mpesa_code, datetime.now().strftime("%Y-%m-%d %H:%M")))
                c.execute("INSERT OR REPLACE INTO mpesa_sms (mpesa_code, sender_phone, amount, minutes, used, received_at) VALUES (?, ?, ?, ?, 1, ?)",
                          (mpesa_code, "STK-PUSH", amount, minutes, datetime.now().strftime("%Y-%m-%d %H:%M")))

                conn.commit()
                conn.close()
                grant_access(ip, mac, minutes, f"STK Ksh {amount} ({mpesa_code})")
                print(f"[$$$] STK PUSH PAID: {mpesa_code} | Ksh {amount} -> {mac} ({minutes} mins)")
            else:
                c.execute("UPDATE stk_requests SET status = 'FAILED', reason = ? WHERE ref = ?", (reason, ref))
                conn.commit()
                conn.close()
                print(f"[!] STK PUSH FAILED ({ref}): {reason}")
        else:
            conn.close()
    return jsonify({"status": "ok"}), 200

@app.route("/check_stk")
def check_stk():
    ref = request.args.get("ref", "")
    conn = get_db()
    c = conn.cursor()
    c.execute("SELECT mac, ip, amount, minutes, status, reason FROM stk_requests WHERE ref = ?", (ref,))
    row = c.fetchone()
    if not row:
        conn.close()
        return jsonify({"paid": False, "failed": False})
    mac, ip, amount, minutes, status, payhero_ref = row
    if status == "PAID":
        conn.close()
        return jsonify({"paid": True, "failed": False})
    if status == "FAILED":
        conn.close()
        return jsonify({"paid": False, "failed": True, "reason": payhero_ref or "Cancelled or timed out"})

    if payhero_ref:
        try:
            status_url = "https://backend." + "payhero.co.ke" + "/api/v2/transaction-status?reference=" + payhero_ref
            headers = {"Authorization": PAYHERO_AUTH_TOKEN}
            r = requests.get(status_url, headers=headers, timeout=5)
            if r.status_code == 200:
                d = r.json()
                st = str(d.get("status") or d.get("Status") or "").upper()
                code = d.get("mpesa_receipt_number") or d.get("MpesaReceiptNumber") or ref
                if st in ("SUCCESS", "COMPLETED"):
                    c.execute("UPDATE stk_requests SET status = 'PAID' WHERE ref = ? AND status = 'PENDING'", (ref,))
                    if c.rowcount != 1:
                        conn.close()
                        return jsonify({"paid": True, "failed": False})
                    c.execute("INSERT INTO transactions (phone, mac, amount, minutes, ref_code, created_at) VALUES (?, ?, ?, ?, ?, ?)",
                              ("STK-PUSH", mac, amount, minutes, code, datetime.now().strftime("%Y-%m-%d %H:%M")))
                    c.execute("INSERT OR REPLACE INTO mpesa_sms (mpesa_code, sender_phone, amount, minutes, used, received_at) VALUES (?, ?, ?, ?, 1, ?)",
                                (code, "STK-PUSH", amount, minutes, datetime.now().strftime("%Y-%m-%d %H:%M")))

                    conn.commit()
                    conn.close()
                    grant_access(ip, mac, minutes, f"STK Ksh {amount} ({code})")
                    print(f"[$$$] STK VERIFIED VIA API: {code} | Ksh {amount} -> {mac} ({minutes} mins)")
                    return jsonify({"paid": True, "failed": False})
                elif st in ("FAILED", "CANCELLED", "CANCELED"):
                    c.execute("UPDATE stk_requests SET status = 'FAILED', reason = ? WHERE ref = ?", ("Payment cancelled or failed.", ref))
                    conn.commit()
                    conn.close()
                    return jsonify({"paid": False, "failed": True, "reason": "Payment cancelled or failed."})
        except Exception:
            pass
    conn.close()
    return jsonify({"paid": False, "failed": False})


@app.route("/admin/presence")
def admin_presence():
    if not session.get("is_admin"):
        return jsonify({"available": False, "online_macs": []}), 401
    available, online_macs = get_hotspot_presence()
    return jsonify({"available": bool(available), "online_macs": sorted(online_macs) if available else []})


@app.route("/admin", methods=["GET", "POST"])
def admin_dashboard():
    if request.method == "POST" and request.form.get("password") == ADMIN_PASSWORD:
        session["is_admin"] = True
    if not session.get("is_admin"):
        return render_template("login.html")
    conn = get_db()
    c = conn.cursor()
    c.execute("SELECT mac, ip, package, expiry FROM sessions WHERE expiry > ?", (time.time(),))
    active_sessions = c.fetchall()
    c.execute("SELECT code, minutes, price FROM vouchers WHERE used = 0")
    vouchers = c.fetchall()
    c.execute("SELECT mpesa_code, sender_phone, amount, minutes, used, received_at FROM mpesa_sms ORDER BY rowid DESC LIMIT 15")
    recent_sms = c.fetchall()
    c.execute("SELECT SUM(amount) FROM transactions")
    revenue = c.fetchone()[0] or 0
    conn.close()
    presence_available, online_macs = get_hotspot_presence()
    active_users = [
        (*user, normalize_mac(user[0]) in online_macs if presence_available else None)
        for user in active_sessions
    ]
    return render_template("admin.html", active_users=active_users, vouchers=vouchers, recent_sms=recent_sms,
                           revenue=revenue, now=time.time(), presence_available=bool(presence_available))

@app.route("/admin/create_voucher", methods=["POST"])
def create_voucher():
    if not session.get("is_admin"):
        return redirect("/admin")
    try:
        minutes = int(request.form.get("minutes", "60"))
        count = int(request.form.get("count", "1"))
    except (TypeError, ValueError):
        return redirect("/admin")
    prices = {pkg["minutes"]: pkg["price"] for pkg in PACKAGES}
    price = prices.get(minutes)
    if price is None:
        return redirect("/admin")
    count = max(1, min(50, count))


    conn = get_db()
    c = conn.cursor()
    for _ in range(count):
        code = "".join(random.choices(string.ascii_uppercase + string.digits, k=6))
        c.execute("INSERT INTO vouchers (code, minutes, price) VALUES (?, ?, ?)", (code, minutes, price))
    conn.commit()
    conn.close()
    return redirect("/admin")

@app.route("/admin/delete_voucher", methods=["POST"])
def delete_voucher():
    if not session.get("is_admin"):
        return redirect("/admin")
    code = request.form.get("code")
    conn = get_db()
    c = conn.cursor()
    c.execute("DELETE FROM vouchers WHERE code = ?", (code,))
    conn.commit()
    conn.close()
    return redirect("/admin")

@app.route("/admin/clear_vouchers", methods=["POST"])
def clear_vouchers():
    if not session.get("is_admin"):
        return redirect("/admin")
    conn = get_db()
    c = conn.cursor()
    c.execute("DELETE FROM vouchers WHERE used = 0")
    conn.commit()
    conn.close()
    return redirect("/admin")

@app.route("/admin/kick", methods=["POST"])
def kick_user():
    if not session.get("is_admin"):
        return redirect("/admin")
    mac = request.form.get("mac")
    conn = get_db()
    c = conn.cursor()
    c.execute("SELECT ip FROM sessions WHERE mac = ?", (mac,))
    row = c.fetchone()
    if row:
        with AUTH_LOCK:
            AUTHENTICATED_IPS.discard(row[0])
    c.execute("DELETE FROM sessions WHERE mac = ?", (mac,))
    conn.commit()
    conn.close()
    return redirect("/admin")

def handle_exit(sig, frame):
    print("\n[!] Server stopping — locking hotspot & turning off Wi-Fi...")
    subprocess.run('netsh advfirewall firewall add rule name="Hotspot_Failsafe_Block" dir=out action=block remoteip=any localip=192.168.137.0/24 profile=any', shell=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    subprocess.run('net stop icssvc', shell=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    os._exit(0)

if __name__ == "__main__":
    os.chdir(os.path.dirname(os.path.abspath(__file__)))
    if os.path.exists("start_hotspot.ps1"):
        try:
            subprocess.run(
                ["powershell", "-ExecutionPolicy", "Bypass", "-File", "start_hotspot.ps1"],
                check=True,
            )
        except (OSError, subprocess.CalledProcessError) as exc:
            raise SystemExit(f"Could not start the Windows mobile hotspot: {exc}") from exc
    init_db()
    setup_base_firewall()
    signal.signal(signal.SIGINT, handle_exit)
    signal.signal(signal.SIGTERM, handle_exit)
    threading.Thread(target=refresh_auth_cache, daemon=True).start()
    threading.Thread(target=refresh_hotspot_presence, daemon=True).start()
    threading.Thread(target=packet_filter_worker, daemon=True).start()
    threading.Thread(target=local_dns_interceptor, daemon=True).start()
    threading.Thread(target=start_dns_server, daemon=True).start()
    threading.Thread(target=session_watchdog, daemon=True).start()
    print(f"[*] Captive Web Portal running on http://{HOTSPOT_IP}:80")
    print(f"[*] Admin Dashboard running on http://{HOTSPOT_IP}/admin")
    app.run(host="0.0.0.0", port=80)
