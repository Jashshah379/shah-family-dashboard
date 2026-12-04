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

m = re.search(r'<script type="text/plain" id="jsx">(.*?)</script>', html, re.S)
if not m:
    sys.exit("jsx block not found - leaving index.html as is")
code = m.group(1)
ver = hashlib.sha1(code.encode("utf-8")).hexdigest()[:10]

app = ("try{(function(){" + code + "\n})();}catch(e){window.__appErr=(e&&e.message)||String(e);}\n")
open(os.path.join(out, "app.js"), "w", encoding="utf-8").write(app)

old_boot = "var compiled = document.getElementById('jsx').textContent;\n    try { (new Function(compiled))(); }\n    catch(e) { throw new Error('Runtime: '+e.message); }\n"
if old_boot not in html:
    sys.exit("bootstrap snippet not found")
html = html.replace(old_boot, "if (window.__appErr) throw new Error('Runtime: '+window.__appErr);\n")
html = html.replace(m.group(0), "")
tag = '<script src="app.js?v=%s" defer></script>' % ver
# run right after ReactDOM (both deferred, so order is preserved), before DOMContentLoaded fires
anchor = '<script src="https://unpkg.com/react-dom@18.2.0/umd/react-dom.production.min.js" defer></script>'
if anchor not in html:
    sys.exit("react-dom tag not found")
html = html.replace(anchor, anchor + "\n" + tag)
open(os.path.join(out, "index.html"), "w", encoding="utf-8").write(html)
print("built app.js", len(app), "bytes, index.html", len(html), "bytes, v=" + ver)
