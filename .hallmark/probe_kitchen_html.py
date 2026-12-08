"""Fetch the live kitchen pages as a signed-in cook and print what came back.

The dev server keeps its template engine in memory, so this is how a stale
screen shows up: the bytes that arrive are not the bytes on disk.
"""

import http.cookiejar
import re
import urllib.parse
import urllib.request

BASE = "http://127.0.0.1:8417"

cj = http.cookiejar.CookieJar()
opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))

login = opener.open(f"{BASE}/accounts/login/").read().decode()
token = re.search(r'name="csrfmiddlewaretoken" value="([^"]+)"', login).group(1)
payload = urllib.parse.urlencode(
    {
        "username": "chef2",
        "password": "messdemo",
        "csrfmiddlewaretoken": token,
        "next": "/kitchen/",
    }
).encode()
opener.open(urllib.request.Request(f"{BASE}/accounts/login/", data=payload))

for path in ("/kitchen/", "/kitchen/actuals/6470/"):
    body = opener.open(BASE + path).read().decode()
    print(f"--- {path}  {len(body)} bytes")
    for marker in ("k-meter", "k-stop", "k-day", "k-services", "k-rows", "portion-rows", "k-dish-art"):
        print(f"    {marker}: {marker in body}")
    print("    head:", body[:200].replace("\n", " ")[:200])

dashboard = opener.open(BASE + "/kitchen/").read().decode()
print("--- the live marker")
print("    is-live:", dashboard.count("is-live"))
print("    k-line--next:", dashboard.count("k-line--next"))
for marker in re.findall(r'<li class="k-meal[^"]*"', dashboard):
    print("   ", marker)

