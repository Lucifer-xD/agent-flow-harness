"""The browser tool's DevTools actions (afh/engine/tools/browser.py): the request or the function the user asks for."""

from __future__ import annotations

import asyncio

import pytest

from afh.engine.tools import browser as br
from afh.engine.tools.files import ToolError

APP_JS = ("var boot=1;\n"
          "function signRequest(url,key){var h=hmac(key,url);if(h){return {sig:h,at:Date.now()}}return null}\n"
          "const API_BASE='https://shop.test/api';var done=signRequest(API_BASE,'k');\n")


class Page(br.Tab):
    def __init__(self):
        super().__init__()
        self.bodies = {"1": '{"items": [1, 2], "token": "tok_live_abc"}', "2": "<html>hello</html>"}

    async def send(self, method, params=None, timeout=30):
        params = params or {}
        if method == "Network.getResponseBody":
            rid = params["requestId"]
            if rid == "3":
                return {"body": "iVBORw0KGgo=", "base64Encoded": True}
            if rid not in self.bodies:
                raise ToolError("Browser: No resource with given identifier found")
            return {"body": self.bodies[rid], "base64Encoded": False}
        if method == "Network.getRequestPostData":
            return {"postData": '{"cart": "c_42", "qty": 2}'}
        if method == "Page.getResourceTree":
            return {"frameTree": {"frame": {"id": "F", "url": "https://shop.test/"},
                                  "resources": [{"url": "https://shop.test/app.js", "type": "Script"}, {"url": "https://shop.test/logo.png", "type": "Image"},
                                                {"url": "https://shop.test/style.css", "type": "Stylesheet"}]}}
        if method == "Page.getResourceContent":
            url = params["url"]
            if url.endswith("logo.png"):
                return {"content": "AAAA", "base64Encoded": True}
            return {"content": APP_JS if url.endswith("app.js") else "body{color:red}" if url.endswith(".css") else "<html><script src=app.js></script></html>"}
        if method == "Network.getCookies":
            return {"cookies": [{"name": "sid", "value": "s" * 400, "domain": "shop.test", "path": "/", "httpOnly": True, "secure": True}]}
        if method == "Runtime.evaluate":
            expr = params["expression"]
            if "localStorage" in expr:
                return {"result": {"value": {"local": {"theme": "dark"}, "session": {}}}}
            if expr == "location.href":
                return {"result": {"value": "https://shop.test/"}}
            return {"result": {"value": {"t": "Shop", "u": "https://shop.test/"}}}
        return {}


def page_with_requests() -> Page:
    p = Page()
    p._event("Network.requestWillBeSent", {"requestId": "1", "type": "Fetch", "timestamp": 1.0,
                                           "request": {"url": "https://shop.test/api/cart?x=1", "method": "POST", "headers": {"content-type": "application/json", "x-o'k": "1"}, "hasPostData": True}})
    p._event("Network.responseReceived", {"requestId": "1", "type": "Fetch", "response": {"status": 200, "statusText": "OK", "mimeType": "application/json", "headers": {"x-id": "9"}}})
    p._event("Network.requestWillBeSent", {"requestId": "2", "type": "Document", "timestamp": 1.1, "request": {"url": "https://shop.test/", "method": "GET", "headers": {}}})
    p._event("Network.responseReceived", {"requestId": "2", "type": "Document", "response": {"status": 200, "mimeType": "text/html", "headers": {}}})
    p._event("Network.requestWillBeSent", {"requestId": "3", "type": "Image", "timestamp": 1.2, "request": {"url": "https://shop.test/logo.png", "method": "GET", "headers": {}}})
    p._event("Network.responseReceived", {"requestId": "3", "type": "Image", "response": {"status": 200, "mimeType": "image/png", "headers": {}}})
    return p


def test_one_request_in_full_with_its_body_and_a_curl_line():
    tool, p = br.BrowserTool(), page_with_requests()
    text = asyncio.run(tool._network(p, {"url": "api/cart"})).text
    assert "POST https://shop.test/api/cart?x=1" in text and "Status: 200 OK" in text
    assert 'Request body:\n{"cart": "c_42", "qty": 2}' in text
    assert 'Response body (42 characters):\n{"items": [1, 2], "token": "tok_live_abc"}' in text
    assert "As cURL:\ncurl 'https://shop.test/api/cart?x=1' \\\n  -H 'content-type: application/json' \\\n  -H 'x-o'\\''k: 1' \\\n  --data-raw '{\"cart\": \"c_42\", \"qty\": 2}'" in text
    rest = asyncio.run(tool._network(p, {"url": "api/cart", "offset": 27})).text
    assert 'Response body (42 characters, from 27):\n"tok_live_abc"}' in rest
    assert "binary" in asyncio.run(tool._network(p, {"url": "logo.png"})).text  # a picture has no text to show


def test_find_tells_which_request_returned_a_value():
    tool, p = br.BrowserTool(), page_with_requests()
    hit = asyncio.run(tool._network(p, {"find": "tok_live"})).text
    assert "api/cart" in hit and "in the response, at character" in hit and "tok_live_abc" in hit and "shop.test/ " not in hit
    sent = asyncio.run(tool._network(p, {"find": "c_42"})).text
    assert "in the request body" in sent
    none = asyncio.run(tool._network(p, {"find": "nowhere-to-be-found"}))
    assert not none.is_error and "No recorded request or response holds" in none.text
    with pytest.raises(ToolError, match="doesn't compile"):
        asyncio.run(tool._network(p, {"find": "/(/"}))


def test_find_in_sources_returns_the_function_whole():
    tool, p = br.BrowserTool(), Page()
    out = asyncio.run(tool._sources(p, {"find": "function signRequest"})).text
    assert "https://shop.test/app.js — at character 12:" in out
    assert "function signRequest(url,key){var h=hmac(key,url);if(h){return {sig:h,at:Date.now()}}return null}" in out
    assert "const API_BASE" not in out.split("signRequest(url,key)")[1].split("─")[0]  # the function, not the rest of the file
    line = asyncio.run(tool._sources(p, {"find": "/api_base/i"})).text  # a regular expression, any case; a plain statement gives its line
    assert "const API_BASE='https://shop.test/api';" in line
    assert "is in none of the 3 files" in asyncio.run(tool._sources(p, {"find": "notInAnyFile"})).text  # the picture is not searched
    whole = asyncio.run(tool._sources(p, {"url": "app.js"})).text
    assert whole.startswith(f"https://shop.test/app.js (Script, {len(APP_JS)} characters):") and "signRequest" in whole
    part = asyncio.run(tool._sources(p, {"url": "app.js", "offset": 12})).text
    assert ", from 12):\n\nfunction signRequest" in part


def test_storage_shows_cookies_and_what_the_page_keeps():
    tool, p = br.BrowserTool(), Page()
    out = asyncio.run(tool._storage(p)).text
    assert "Cookies (1):" in out and "sid = " + "s" * 300 + "… (400 characters)" in out and "HttpOnly; Secure" in out
    assert "Local storage (1):\n  theme = dark" in out and "Session storage (0):\n  (none)" in out
    assert "storage" in br.ACTIONS and "find" in br.BrowserTool.spec.parameters["properties"]
