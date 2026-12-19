import os

os.makedirs("templates", exist_ok=True)
L, G = chr(60), chr(62)

admin = f"""{L}!DOCTYPE html{G}{L}html{G}{L}head{G}{L}meta charset="utf-8"{G}{L}title{G}Admin Dashboard{L}/title{G}{L}style{G}
body{{font-family:Arial;background:#0f172a;color:white;padding:20px;}}
.box{{background:#1e293b;padding:20px;border-radius:10px;margin-bottom:20px;max-width:850px;margin-left:auto;margin-right:auto;}}
table{{width:100%;border-collapse:collapse;}}th,td{{padding:10px;border-bottom:1px solid #334155;text-align:left;font-size:14px;}}
input,select,button{{padding:8px;border-radius:6px;border:none;margin-right:6px;}}
button{{background:#22c55e;color:white;font-weight:bold;cursor:pointer;}}
.presence-status{{display:inline-block;min-width:70px;padding:4px 8px;border-radius:999px;text-align:center;font-size:12px;font-weight:bold;}}
.presence-online{{background:#14532d;color:#bbf7d0;}}.presence-offline{{background:#7f1d1d;color:#fecaca;}}.presence-unknown{{background:#475569;color:#e2e8f0;}}
{L}/style{G}{L}/head{G}{L}body{G}{L}div class="box"{G}{L}h2{G}Wi-Fi Billing Admin — Alphonce Ouma (0797756026){L}/h2{G}
{L}p{G}{L}b{G}Active Users:{L}/b{G} {{{{ active_users|length }}}} | {L}b{G}Total Revenue:{L}/b{G} Ksh {{{{ revenue }}}} | {L}b{G}Unused Vouchers:{L}/b{G} {{{{ vouchers|length }}}}{L}/p{G}{L}/div{G}
{L}div class="box"{G}{L}h3{G}Recent Auto-Forwarded M-Pesa SMS{L}/h3{G}{L}table{G}{L}tr{G}{L}th{G}M-Pesa Code{L}/th{G}{L}th{G}Sender{L}/th{G}{L}th{G}Amount{L}/th{G}{L}th{G}Mins{L}/th{G}{L}th{G}Status{L}/th{G}{L}/tr{G}
{{% for s in recent_sms %}}{L}tr{G}{L}td{G}{L}b{G}{{{{ s[0] }}}}{L}/b{G}{L}/td{G}{L}td{G}{{{{ s[1] }}}}{L}/td{G}{L}td{G}Ksh {{{{ s[2] }}}}{L}/td{G}{L}td{G}{{{{ s[3] }}}}{L}/td{G}
{L}td{G}{{{{ 'USED' if s[4] else 'READY' }}}}{L}/td{G}{L}/tr{G}{{% endfor %}}{L}/table{G}{L}/div{G}
{L}div class="box"{G}{L}h3{G}Active Packages and Live Wi-Fi Status{L}/h3{G}{L}p style="color:#94a3b8;font-size:13px;"{G}Live status updates every few seconds. Paid time continues while a device is offline.{L}/p{G}{L}table{G}{L}tr{G}{L}th{G}MAC{L}/th{G}{L}th{G}IP{L}/th{G}{L}th{G}Status{L}/th{G}{L}th{G}Package{L}/th{G}{L}th{G}Mins Left{L}/th{G}{L}th{G}Action{L}/th{G}{L}/tr{G}
{{% for u in active_users %}}{L}tr{G}{L}td{G}{{{{ u[0] }}}}{L}/td{G}{L}td{G}{{{{ u[1] }}}}{L}/td{G}
{L}td{G}{L}span class="presence-status {{{{ 'presence-online' if u[4] is sameas true else ('presence-offline' if u[4] is sameas false else 'presence-unknown') }}}}" data-presence-mac="{{{{ u[0] }}}}"{G}{{{{ 'Online' if u[4] is sameas true else ('Offline' if u[4] is sameas false else 'Unknown') }}}}{L}/span{G}{L}/td{G}{L}td{G}{{{{ u[2] }}}}{L}/td{G}
{L}td{G}{{{{ ((u[3] - now) / 60)|round(1) }}}}{L}/td{G}{L}td{G}{L}form method="POST" action="/admin/kick"{G}{L}input type="hidden" name="mac" value="{{{{ u[0] }}}}"{G}{L}button type="submit" style="background:#ef4444;"{G}Kick{L}/button{G}{L}/form{G}{L}/td{G}{L}/tr{G}{{% endfor %}}{L}/table{G}{L}/div{G}
{L}div class="box"{G}{L}h3{G}Manual Backup Vouchers{L}/h3{G}{L}form method="POST" action="/admin/create_voucher" style="display:inline-block;"{G}
{L}select name="minutes"{G}{L}option value="60"{G}1 Hour (Ksh 5){L}/option{G}{L}option value="360"{G}6 Hours (Ksh 10){L}/option{G}{L}option value="600"{G}10 Hours (Ksh 15){L}/option{G}{L}option value="1440"{G}24 Hours (Ksh 25){L}/option{G}{L}option value="10080"{G}1 Week (Ksh 120){L}/option{G}{L}option value="20160"{G}2 Weeks (Ksh 190){L}/option{G}{L}option value="43200"{G}1 Month (Ksh 250){L}/option{G}{L}/select{G}
{L}input type="number" name="count" value="1" min="1" max="50" required style="width:60px;"{G}
{L}button type="submit"{G}Generate{L}/button{G}{L}/form{G}
{L}form method="POST" action="/admin/clear_vouchers" style="display:inline-block;margin-left:10px;"{G}{L}button type="submit" style="background:#ef4444;"{G}Clear All Unused{L}/button{G}{L}/form{G}
{L}br{G}{L}br{G}{L}table{G}{L}tr{G}{L}th{G}Code{L}/th{G}{L}th{G}Minutes{L}/th{G}{L}th{G}Price{L}/th{G}{L}th{G}Action{L}/th{G}{L}/tr{G}
{{% for v in vouchers %}}{L}tr{G}{L}td{G}{L}b{G}{{{{ v[0] }}}}{L}/b{G}{L}/td{G}{L}td{G}{{{{ v[1] }}}}{L}/td{G}{L}td{G}Ksh {{{{ v[2] }}}}{L}/td{G}
{L}td{G}{L}form method="POST" action="/admin/delete_voucher"{G}{L}input type="hidden" name="code" value="{{{{ v[0] }}}}"{G}{L}button type="submit" style="background:#ef4444;padding:4px 8px;font-size:12px;"{G}Delete{L}/button{G}{L}/form{G}{L}/td{G}{L}/tr{G}{{% endfor %}}{L}/table{G}{L}/div{G}
{L}script{G}
async function refreshPresence() {{
    const cells = document.querySelectorAll('[data-presence-mac]');
    try {{
        const response = await fetch('/admin/presence', {{cache: 'no-store'}});
        if (!response.ok) throw new Error('Presence unavailable');
        const data = await response.json();
        if (!data.available) throw new Error('Presence unavailable');
        const onlineMacs = new Set(data.online_macs);
        cells.forEach(cell => {{
            const mac = cell.dataset.presenceMac.replace(/[:-]/g, '').toLowerCase();
            const online = onlineMacs.has(mac);
            cell.textContent = online ? 'Online' : 'Offline';
            cell.className = 'presence-status ' + (online ? 'presence-online' : 'presence-offline');
        }});
    }} catch (_) {{
        cells.forEach(cell => {{
            cell.textContent = 'Unknown';
            cell.className = 'presence-status presence-unknown';
        }});
    }}
}}
refreshPresence();
setInterval(refreshPresence, 3000);
{L}/script{G}{L}/body{G}{L}/html{G}"""

with open("templates/admin.html", "w", encoding="utf-8") as f:
    f.write(admin)
print("[+] Updated templates/admin.html with Delete & Clear All buttons!")
