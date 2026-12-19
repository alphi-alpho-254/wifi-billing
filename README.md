# Wi-Fi Billing Hotspot

A Windows-hosted captive portal for selling Wi-Fi access with M-Pesa, voucher codes, and timed sessions. The portal runs on a Windows Mobile Hotspot and uses Flask, SQLite, and WinDivert to manage client access.

> **Platform:** Windows 10/11 with administrator access. This project depends on Windows networking and firewall features and does not run as a hotspot server on Linux or macOS.

## Features

- Captive portal page with paid packages and a one-time free trial per device.
- M-Pesa STK Push integration through PayHero.
- Manual payment verification from forwarded M-Pesa SMS messages.
- Voucher creation, redemption, and session management in an admin dashboard.
- Live subscriber Wi-Fi status in the admin dashboard, refreshed from Windows Mobile Hotspot client data.
- Timed access sessions backed by a local SQLite database.
- Windows Mobile Hotspot startup and Windows Firewall setup.

## Packages

| Access time | Price |
| --- | ---: |
| 1 hour | Ksh 5 |
| 6 hours | Ksh 10 |
| 10 hours | Ksh 15 |
| 24 hours | Ksh 25 |
| 1 week | Ksh 120 |
| 2 weeks | Ksh 190 |
| 30 days | Ksh 250 |

## Requirements

- Windows 10 or 11 with Mobile Hotspot available and configured.
- Python 3.10 or newer.
- Administrator access to configure the hotspot and firewall.
- PayHero credentials and an externally reachable callback URL for STK Push payments.

## Setup

1. Clone this repository and open PowerShell in the project directory.
2. Install the Python dependencies:

   ```powershell
   python -m pip install -r requirements.txt
   ```

3. Create your local configuration file and edit it with your own values:

   ```powershell
   Copy-Item local_config.example.py local_config.py
   notepad local_config.py
   ```

   Set the PayHero channel and authorization token, ngrok domain, owner contact details, a strong admin password, and a long random SMS webhook token. Keep `local_config.py` private; Git ignores it.

4. Open PowerShell as Administrator, change to the project directory, and start the app:

   ```powershell
   python portal.py
   ```

The startup script turns on Windows Mobile Hotspot. The portal is served at `http://192.168.137.1/` and the admin dashboard is at `http://192.168.137.1/admin`.

## Configuration

`local_config.py` is intentionally local and excluded from Git. Start with [`local_config.example.py`](local_config.example.py). Never put live credentials, SMS tokens, or payment credentials in the example file or commit them to the repository.

The local database is `hotspot.db`. It stores vouchers, payment records, trials, and active sessions, and is excluded from Git as well.

## Troubleshooting

- **The hotspot does not start:** confirm Mobile Hotspot is configured in Windows and that the app is running in an Administrator PowerShell window.
- **A device connects but the portal does not open:** open `http://192.168.137.1` on that device. Automatic captive portal popups depend on the device operating system and its DNS, VPN, and private DNS settings.
- **STK Push does not arrive:** check the PayHero settings and callback URL in `local_config.py`, then review the app console for gateway responses.
- **A client cannot be identified:** reconnect the device to the hotspot and try again after it receives an IPv4 address in the `192.168.137.0/24` network.
- **Live status shows Unknown:** the Windows tethering client snapshot is unavailable or stale. Restart the app and confirm Windows Mobile Hotspot is still on.

## Repository notes

This repository contains the application source and setup examples. It does not include customer records, payment history, local credentials, or a software license. Add a license only if you choose the terms under which others may reuse the code.
