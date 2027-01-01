"""Upload the fixed Nyan Bear animation for collectible gift notifications."""
import hashlib
import json
import urllib.error
import urllib.request
import uuid

PREFIX = "NYAN_TG_GIFT_V1:"
ASSET = "https://nyanwallet.ru/assets/collectibles/nyan-bear-festive.mp4"
SHA = "10fbb9075e914a093140a4b988f5d0f2a06bfe0626a7e6770c08efd414021e69"
CONFETTI_EFFECT = "5046509860389126442"
_cached = None

def animation(error_type):
    global _cached
    if _cached is None:
        try:
            with urllib.request.urlopen(ASSET, timeout=30) as response:
                data = response.read(2_000_001)
        except (OSError, ValueError):
            raise error_type("gift animation download failed") from None
        if hashlib.sha256(data).hexdigest() != SHA:
            raise error_type("gift animation checksum mismatch")
        _cached = data
    return _cached

def send_gift(token, chat_id, envelope, error_type):
    try:
        caption = json.loads(envelope[len(PREFIX):])["caption"]
        if not isinstance(caption, str) or len(caption) > 1024:
            raise ValueError()
    except (ValueError, KeyError, TypeError):
        raise error_type("invalid gift envelope", permanent=True) from None
    data = animation(error_type)
    def send(effect):
        boundary = "nyan-" + uuid.uuid4().hex
        chunks = []
        fields = {"chat_id": str(chat_id), "caption": caption}
        if effect:
            fields["message_effect_id"] = effect
        for key, value in fields.items():
            chunks.append((f"--{boundary}\r\nContent-Disposition: form-data; name=\"{key}\""
                           f"\r\n\r\n{value}\r\n").encode())
        chunks.append((f"--{boundary}\r\nContent-Disposition: form-data; name=\"animation\"; "
                       f"filename=\"nyan-bear.mp4\"\r\nContent-Type: video/mp4\r\n\r\n").encode())
        chunks.extend([data, f"\r\n--{boundary}--\r\n".encode()])
        request = urllib.request.Request(
            f"https://api.telegram.org/bot{token}/sendAnimation",
            data=b"".join(chunks), method="POST",
            headers={"Content-Type": "multipart/form-data; boundary=" + boundary})
        try:
            with urllib.request.urlopen(request, timeout=45) as response:
                result = json.loads(response.read().decode())
        except urllib.error.HTTPError as exc:
            try:
                reason = str(json.loads(exc.read().decode()).get("description") or f"HTTP {exc.code}")
            except (ValueError, UnicodeError):
                reason = f"HTTP {exc.code}"
            if effect and exc.code == 400 and "effect" in reason.lower():
                return send(None)
            raise error_type(reason, permanent=exc.code in (400, 401, 403, 404)) from None
        except (OSError, ValueError):
            raise error_type("Telegram animation request failed") from None
        if not result.get("ok"):
            raise error_type("Telegram animation rejected")
        return result.get("result", {}).get("message_id")
    return send(CONFETTI_EFFECT)
