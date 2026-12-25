#!/usr/bin/env python3
"""Deploy-time build: move the big inline app script out of index.html into app.js.

Why: an inline script is re-parsed and re-compiled on every visit. A separate,
cached .js file lets the browser keep its compiled code, so repeat opens are much
faster, and the page shell/loading screen can paint before the app code arrives.
index.html in the repo stays the single source of truth; this only changes what is
published. Usage: build_site.py <index.html> <out_dir>
"""
import hashlib, os, re, sys

src, out = sys.argv[1], sys.argv[2]
html = open(src, encoding="utf-8").read()

LOADER = r"""<script>
(function(){
var DB="sfd",ST="k",enc=new TextEncoder();
function idb(){return new Promise(function(res,rej){var r=indexedDB.open(DB,1);r.onupgradeneeded=function(){r.result.createObjectStore(ST);};r.onsuccess=function(){res(r.result);};r.onerror=function(){rej(r.error);};});}
function getK(){return idb().then(function(d){return new Promise(function(res){var q=d.transaction(ST).objectStore(ST).get("key");q.onsuccess=function(){res(q.result||null);};q.onerror=function(){res(null);};});}).catch(function(){return null;});}
function putK(k){return idb().then(function(d){return new Promise(function(res){var t=d.transaction(ST,"readwrite");t.objectStore(ST).put(k,"key");t.oncomplete=function(){res();};t.onerror=function(){res();};});}).catch(function(){});}
window.__sfdForget=function(){try{indexedDB.deleteDatabase(DB);}catch(e){}};
function dec(key,buf){var u=new Uint8Array(buf);return crypto.subtle.decrypt({name:"AES-GCM",iv:u.slice(0,12)},key,u.slice(12));}
function derive(pass){return crypto.subtle.importKey("raw",enc.encode(pass),"PBKDF2",false,["deriveKey"]).then(function(b){return crypto.subtle.deriveKey({name:"PBKDF2",salt:enc.encode("shah-family-dashboard-v1"),iterations:600000,hash:"SHA-256"},b,{name:"AES-GCM",length:256},false,["decrypt"]);});}
function run(plain){if(window.__sfdOrig)document.getElementById("loading").innerHTML=window.__sfdOrig;var s=document.createElement("script");s.text=new TextDecoder().decode(plain);document.head.appendChild(s);window.__sfdBoot();}
function ready(){return new Promise(function(r){if(document.readyState!=="loading")r();else document.addEventListener("DOMContentLoaded",r);});}
function prompt(buf,note){
 var L=document.getElementById("loading");
 if(!window.__sfdOrig)window.__sfdOrig=L.innerHTML;
 L.innerHTML='<div style="font-size:44px">&#128274;</div><div style="font-size:15px;font-weight:700;color:#e8eaf0">Shah Family Wealth</div><form id="sfdf" style="display:flex;flex-direction:column;gap:10px;width:min(300px,86vw)"><input id="sfdp" type="password" autocomplete="current-password" placeholder="Passphrase" autofocus style="padding:12px;border-radius:10px;border:1px solid #2a3560;background:#0d1330;color:#e8eaf0;font-size:16px"/><button type="submit" style="padding:12px;border-radius:10px;border:0;background:#2f5bd8;color:#fff;font-weight:700;font-size:15px">Unlock</button><div id="sfde" style="min-height:16px;font-size:12px;color:#f87171"></div></form>';
 if(note)document.getElementById("sfde").textContent=note;
 document.getElementById("sfdf").onsubmit=function(e){e.preventDefault();var btn=e.target.querySelector("button");btn.disabled=true;btn.textContent="Unlocking\u2026";var pass=document.getElementById("sfdp").value;
  derive(pass).then(function(k){return dec(k,buf).then(function(p){putK(k);run(p);});}).catch(function(){btn.disabled=false;btn.textContent="Unlock";document.getElementById("sfde").textContent="Wrong passphrase";});};
}
Promise.all([fetch("app.enc?v=__VER__").then(function(r){if(!r.ok)throw new Error("load");return r.arrayBuffer();}),ready()]).then(function(a){var buf=a[0];
 return getK().then(function(k){if(!k)return prompt(buf);return dec(k,buf).then(run).catch(function(){window.__sfdForget();prompt(buf,"Passphrase changed - enter it again");});});
}).catch(function(){showError("Could not load the app. Check your connection and refresh.");});
})();
</script>"""

m = re.search(r'<script type="text/plain" id="jsx">(.*?)</script>', html, re.S)
if not m:
    sys.exit("jsx block not found - leaving index.html as is")
code = m.group(1)
ver = hashlib.sha1(code.encode("utf-8")).hexdigest()[:10]

app = ("try{(function(){" + code + "\n})();}catch(e){window.__appErr=(e&&e.message)||String(e);}\n")
# safe size trim (whitespace + syntax only, no renaming); if esbuild is unavailable the plain file is used
import subprocess, tempfile
try:
    tmp = os.path.join(out, "_app_raw.js")
    open(tmp, "w", encoding="utf-8").write(app)
    r = subprocess.run(["npx", "--yes", "esbuild@0.21.5", tmp, "--minify-whitespace", "--minify-syntax", "--target=es2019", "--log-level=error"], capture_output=True, text=True, timeout=120)
    if r.returncode == 0 and len(r.stdout) > 1000 and "__appErr" in r.stdout:
        app = r.stdout
    os.remove(tmp)
except Exception:
    pass
PASS = os.environ.get("SFD_PASSPHRASE", "").strip()
if PASS:
    # Encrypted mode: the app code (which contains all family data) is published only as AES-GCM ciphertext.
    # The key comes from the passphrase (PBKDF2-SHA256, 600k rounds) and is never written to the site.
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    key = hashlib.pbkdf2_hmac("sha256", PASS.encode("utf-8"), b"shah-family-dashboard-v1", 600000, 32)
    iv = os.urandom(12)
    blob = iv + AESGCM(key).encrypt(iv, app.encode("utf-8"), None)
    open(os.path.join(out, "app.enc"), "wb").write(blob)
    ver = hashlib.sha1(blob).hexdigest()[:10]
else:
    open(os.path.join(out, "app.js"), "w", encoding="utf-8").write(app)

old_boot = "var compiled = document.getElementById('jsx').textContent;\n    try { (new Function(compiled))(); }\n    catch(e) { throw new Error('Runtime: '+e.message); }\n"
if old_boot not in html:
    sys.exit("bootstrap snippet not found")
html = html.replace(old_boot, "if (window.__appErr) throw new Error('Runtime: '+window.__appErr);\n")
html = html.replace(m.group(0), "")
tag = '<script src="app.js?v=%s" defer></script>' % ver
if PASS:
    boot_a = "document.addEventListener('DOMContentLoaded', function() {"
    boot_b = "  } catch(e) { showError(e.message); }\n});"
    if boot_a not in html or boot_b not in html:
        sys.exit("bootstrap wrapper not found")
    html = html.replace(boot_a, "window.__sfdBoot = function() {", 1).replace(boot_b, "  } catch(e) { showError(e.message); }\n};", 1)
    tag = LOADER.replace("__VER__", ver)
# run right after ReactDOM (both deferred, so order is preserved), before DOMContentLoaded fires
anchor = '<script src="vendor/react-dom.production.min.js" defer></script>'
if anchor not in html:
    sys.exit("react-dom tag not found")
html = html.replace(anchor, anchor + "\n" + tag)
open(os.path.join(out, "index.html"), "w", encoding="utf-8").write(html)
print("built app.js", len(app), "bytes, index.html", len(html), "bytes, v=" + ver)
