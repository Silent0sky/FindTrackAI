"""ONVIF discovery + minimal SOAP client (no external ONVIF dependency).

- discover_onvif_cameras(): WS-Discovery Probe over UDP multicast (works only
  when the network permits multicast - caller must surface that limitation).
- onvif_get_stream_uri(): SOAP GetStreamUri with WS-UsernameToken digest auth.
- onvif_get_device_info(): SOAP GetDeviceInformation.

Only to be used with cameras the operator is authorized to manage.
"""
import base64
import os
import re
import socket
import uuid
from datetime import datetime, timezone

SOAP_NS = "http://www.w3.org/2003/05/soap-envelope"
WSSE_NS = "http://docs.oasis-open.org/wss/2004/01/oasis-200401-wss-wssecurity-secext-1.0.xsd"
PW_DIGEST = ("http://docs.oasis-open.org/wss/2004/01/oasis-200401-wss-username-token-profile-1.0"
             "#PasswordDigest")
MEDIA_NS = "http://www.onvif.org/ver10/media/wsdl"
DEV_NS = "http://www.onvif.org/ver10/device/wsdl"
SCHEMA_NS = "http://www.w3.org/2001/XMLSchema-instance"


# ------------------------------------------------------------------ discovery
def discover_onvif_cameras(timeout=3.5):
    """WS-Discovery Probe. Returns list of {name, xaddr, urn, scopes}."""
    msg_id = uuid.uuid4().urn
    probe = f"""<?xml version="1.0" encoding="UTF-8"?>
<e:Envelope xmlns:e="{SOAP_NS}"
    xmlns:w="http://schemas.xmlsoap.org/ws/2004/08/addressing"
    xmlns:d="http://schemas.xmlsoap.org/ws/2005/04/discovery"
    xmlns:dn="http://www.onvif.org/ver10/network/wsdl">
  <e:Header>
    <w:MessageID>{msg_id}</w:MessageID>
    <w:To urn:schemas-xmlsoap-org:ws:2005:04:discovery>urn:schemas-xmlsoap-org:ws:2005:04:discovery</w:To>
    <w:Action>http://schemas.xmlsoap.org/ws/2005/04/discovery/Probe</w:Action>
  </e:Header>
  <e:Body>
    <d:Probe>
      <d:Types>dn:NetworkVideoTransmitter</d:Types>
    </d:Probe>
  </e:Body>
</e:Envelope>"""

    found, seen = [], set()
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
    sock.settimeout(timeout)
    try:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.sendto(probe.encode("utf-8"), ("239.255.255.250", 3702))
        deadline = datetime.now(timezone.utc).timestamp() + timeout
        while datetime.now(timezone.utc).timestamp() < deadline:
            try:
                data, addr = sock.recvfrom(65535)
            except socket.timeout:
                break
            text = data.decode("utf-8", "ignore")
            xaddr = _first(text, r"<d:XAddrs[^>]*>([^<]+)</d:XAddrs>")
            urn = _first(text, r"<a:Address[^>]*>([^<]+)</a:Address>") or \
                _first(text, r"<w:Address[^>]*>([^<]+)</w:Address>")
            scopes = _first(text, r"<d:Scopes[^>]*>([^<]+)</d:Scopes>") or ""
            name = _first(scopes, r"Name/([^ ]+)") or addr[0]
            key = xaddr or urn or str(addr)
            if key in seen:
                continue
            seen.add(key)
            found.append({"name": name, "xaddr": xaddr or "", "urn": urn or "",
                          "ip": addr[0], "scopes": scopes})
    except OSError:
        pass
    finally:
        sock.close()
    return found


# ------------------------------------------------------------------ SOAP auth
def _wsse_header(user, pwd):
    nonce = os.urandom(16)
    created = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    import hashlib
    digest = base64.b64encode(hashlib.sha1(nonce + created.encode() + pwd.encode()).digest()).decode()
    nonce_b64 = base64.b64encode(nonce).decode()
    return f"""<wsse:Security xmlns:wsse="{WSSE_NS}">
  <wsse:UsernameToken>
    <wsse:Username>{_esc(user)}</wsse:Username>
    <wsse:Password Type="{PW_DIGEST}">{digest}</wsse:Password>
    <wsse:Nonce EncodingType="http://docs.oasis-open.org/wss/2004/01/oasis-200401-wss-soap-message-security-1.0#Base64Binary">{nonce_b64}</wsse:Nonce>
    <wsu:Created xmlns:wsu="http://docs.oasis-open.org/wss/2004/01/oasis-200401-wss-wssecurity-utility-1.0.xsd">{created}</wsu:Created>
  </wsse:UsernameToken>
</wsse:Security>"""


def _soap_call(device_url, body, user="", pwd="", timeout=6):
    envelope = f"""<?xml version="1.0" encoding="UTF-8"?>
<s:Envelope xmlns:s="{SOAP_NS}" xmlns:a="http://www.w3.org/2005/08/addressing">
  <s:Header>
    <a:Action>{body['action']}</a:Action>
    {_wsse_header(user, pwd) if user else ''}
  </s:Header>
  <s:Body>{body['xml']}</s:Body>
</s:Envelope>"""
    import urllib.request
    req = urllib.request.Request(device_url, data=envelope.encode("utf-8"), method="POST",
                                 headers={"Content-Type": f'application/soap+xml; charset=utf-8; action="{body["action"]}"'})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read().decode("utf-8", "ignore")


def _esc(s):
    return (s or "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _first(text, pattern):
    m = re.search(pattern, text)
    return m.group(1).strip() if m else ""


def _service_url(device_url, service):
    """Move an http device URL to its /onvif-{service} endpoint."""
    base = device_url.split("?")[0].rstrip("/")
    if "/onvif" in base:
        base = base[: base.index("/onvif")]
    return f"{base}/onvif-{service}"


# ------------------------------------------------------------------ public
def onvif_get_device_info(device_url, user, pwd):
    xml = f'<GetDeviceInformation xmlns="{DEV_NS}"/>'
    text = _soap_call(_service_url(device_url, "device"),
                      {"action": f"{DEV_NS}GetDeviceInformation", "xml": xml}, user, pwd)
    return {
        "manufacturer": _first(text, r"<tds:Manufacturer>([^<]*)<") or _first(text, r":Manufacturer>([^<]*)<"),
        "model": _first(text, r":Model>([^<]*)<"),
        "firmware": _first(text, r":FirmwareVersion>([^<]*)<"),
        "serial": _first(text, r":SerialNumber>([^<]*)<"),
    }


def onvif_get_stream_uri(device_url, user, pwd, profile_token="000"):
    """GetStreamUri via ONVIF media service. Returns (stream_uri, error)."""
    xml = f"""<GetStreamUri xmlns="{MEDIA_NS}">
  <StreamSetup xmlns="http://www.onvif.org/ver10/schema">
    <Stream>RTP-Unicast</Stream>
    <Transport><Protocol>RTSP</Protocol></Transport>
  </StreamSetup>
  <ProfileToken>{_esc(profile_token)}</ProfileToken>
</GetStreamUri>"""
    try:
        text = _soap_call(_service_url(device_url, "media"),
                          {"action": f"{MEDIA_NS}GetStreamUri", "xml": xml}, user, pwd)
        uri = _first(text, r"<tt:Uri>([^<]+)</tt:Uri>") or _first(text, r":Uri>([^<]+)<")
        if not uri:
            return "", "camera returned no stream URI (unsupported profile or auth failure)"
        return uri, ""
    except Exception as exc:
        return "", f"ONVIF request failed: {exc}"


def onvif_list_profiles(device_url, user, pwd):
    xml = f'<GetProfiles xmlns="{MEDIA_NS}"/>'
    try:
        text = _soap_call(_service_url(device_url, "media"),
                          {"action": f"{MEDIA_NS}GetProfiles", "xml": xml}, user, pwd)
        tokens = re.findall(r"tokens=\"([^\"]+)\"", text)
        return tokens[:8], ""
    except Exception as exc:
        return [], f"ONVIF profiles unavailable: {exc}"


def rtsp_url_from_onvif(uri, user, pwd):
    """Strip credentials from ONVIF URI and re-add our own."""
    import urllib.parse
    parts = urllib.parse.urlsplit(uri)
    netloc = parts.hostname or ""
    if parts.port:
        netloc += f":{parts.port}"
    cred = urllib.parse.quote(user or "", safe="")
    if pwd:
        cred += ":" + urllib.parse.quote(pwd, safe="")
    if cred:
        netloc = cred + "@" + netloc
    return urllib.parse.urlunsplit(("rtsp", netloc, parts.path, parts.query, ""))
