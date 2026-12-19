# Wi-Fi Billing Hotspot

A Windows-hosted captive portal for Wi-Fi access, package payments, vouchers, and session management.

## Setup

1. Install Python 3 and the dependencies with `python -m pip install -r requirements.txt`.
2. Copy `local_config.example.py` to `local_config.py` and enter your PayHero, ngrok, and owner settings. Keep `local_config.py` private; it is excluded from Git.
3. Open PowerShell as Administrator and run `python portal.py`.

The application uses Windows Mobile Hotspot, Windows Firewall, and WinDivert. Run it on Windows with administrator permissions. Keep the hotspot enabled while the portal is in use.
