import os

os.makedirs("templates", exist_ok=True)
L, G = chr(60), chr(62)

portal = f"""{L}!DOCTYPE html{G}{L}html{G}{L}head{G}{L}meta name="viewport" content="width=device-width, initial-scale=1"{G}
{L}title{G}Alphi Fast Wi-Fi{L}/title{G}{L}style{G}
body{{font-family:Arial,sans-serif;background:#0f172a;color:#f8fafc;padding:18px;text-align:center;}}
.card{{background:#1e293b;max-width:420px;margin:auto;padding:22px;border-radius:14px;box-shadow:0 8px 20px rgba(0,0,0,0.4);}}
.pkg-grid{{display:grid;grid-template-columns:1fr 1fr;gap:10px;margin:14px 0;}}
.pkg{{background:#334155;padding:12px;border-radius:10px;cursor:pointer;border:2px solid transparent;transition:0.2s;}}
.pkg:last-child{{grid-column:span 2;}}
.pkg.selected{{background:#14532d;border-color:#22c55e;box-shadow:0 0 10px rgba(34,197,94,0.4);}}
.paybox{{background:#0f172a;border:1px solid #334155;padding:14px;border-radius:10px;margin:12px 0;}}
input{{width:92%;padding:12px;margin:8px 0;border-radius:8px;border:1px solid #475569;background:#0f172a;color:white;font-size:16px;text-align:center;}}
button{{width:100%;padding:13px;background:#16a34a;color:white;border:none;border-radius:8px;font-size:16px;font-weight:bold;cursor:pointer;}}
.btn-trial{{background:#f59e0b;color:#0f172a;margin-bottom:10px;}}
.btn-alt{{background:#334155;font-size:14px;padding:10px;}}
.msg{{padding:10px;border-radius:6px;margin-bottom:12px;}}.err{{background:#7f1d1d;}}.ok{{background:#14532d;}}
{L}/style{G}{L}/head{G}{L}body{G}{L}div class="card"{G}{L}h2 style="margin:0;color:#38bdf8;"{G}Alphi Fast Wi-Fi{L}/h2{G}
{L}p style="font-size:12px;color:#94a3b8;margin-top:4px;"{G}Tap a package below & enter your M-Pesa number{L}/p{G}
{{% if error %}}{L}div class="msg err"{G}{{{{ error }}}}{L}/div{G}{{% endif %}}
{{% if success %}}{L}div class="msg ok"{G}{{{{ success }}}}{L}/div{G}{{% endif %}}
{L}form method="POST" action="/trial"{G}{L}button type="submit" class="btn-trial"{G}Try 3 Minutes Free{L}/button{G}{L}/form{G}
{L}div class="pkg-grid"{G}{{% for pkg in packages %}}
{L}div class="pkg {{{{ 'selected' if loop.first else '' }}}}" onclick="selectPkg(this, {{{{ pkg.price }}}}, '{{{{ pkg.name }}}}', {{{{ pkg.minutes }}}})"{G}
{L}b style="color:#4ade80;font-size:18px;"{G}Ksh {{{{ pkg.price }}}}{L}/b{G}{L}br{G}{L}small{G}{{{{ pkg.name }}}}{L}/small{G}{L}/div{G}{{% endfor %}}{L}/div{G}
{L}div class="paybox"{G}
{L}div style="font-size:13px;color:#94a3b8;"{G}Selected: {L}b id="sel_label" style="color:#4ade80;"{G}1 Hour — Ksh 5{L}/b{G}{L}/div{G}
{L}form method="POST" action="/stk_push"{G}
{L}input type="hidden" name="minutes" id="sel_mins" value="60"{G}
{L}input type="hidden" name="amount" id="sel_price" value="5"{G}
{L}input type="tel" name="phone" placeholder="Enter M-Pesa Phone (07XXXXXXXX)" required{G}
{L}button type="submit" id="pay_btn"{G}Pay Ksh 5 (M-Pesa PIN Prompt){L}/button{G}{L}/form{G}{L}/div{G}
{L}div class="paybox" style="margin-top:14px;"{G}
{L}div style="font-size:12px;color:#94a3b8;margin-bottom:4px;"{G}Have a Voucher Code or Already Paid via M-Pesa?{L}/div{G}
{L}form method="POST" action="/verify"{G}
{L}input type="text" name="code_or_phone" placeholder="Enter Voucher or M-Pesa Code" required{G}
{L}button type="submit" class="btn-alt"{G}Connect With Code{L}/button{G}{L}/form{G}{L}/div{G}
{L}script{G}
function selectPkg(el, price, name, mins) {{
    document.querySelectorAll('.pkg').forEach(p => p.classList.remove('selected'));
    el.classList.add('selected');
    document.getElementById('sel_label').innerText = name + ' — Ksh ' + price;
    document.getElementById('sel_mins').value = mins;
    document.getElementById('sel_price').value = price;
    document.getElementById('pay_btn').innerText = 'Pay Ksh ' + price + ' (M-Pesa PIN Prompt)';
}}
{{% if waiting_ref %}}
setInterval(function() {{
    fetch('/check_stk?ref={{{{ waiting_ref }}}}')
        .then(r => r.json())
        .then(d => {{ if (d.paid) window.location.href = '/'; }});
}}, 3000);
{{% endif %}}
{L}/script{G}{L}/div{G}{L}/body{G}{L}/html{G}"""

with open("templates/portal.html", "w", encoding="utf-8") as f:
    f.write(portal)
print("[+] Updated portal.html with PayHero STK Push UI!")
