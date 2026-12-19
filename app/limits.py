"""Safety limits, so a public demo cannot use up the free Gemini quota or be taken over by one visitor.

  MAX_CALL_SECONDS     longest call (she says goodbye politely when it is over)
  MAX_ACTIVE_CALLS     calls at the same time
  MAX_CALLS_PER_HOUR   calls one visitor (one address) may start in an hour
  MAX_CALLS_PER_DAY    calls all visitors together may start in 24 hours
  MAX_CHATS_PER_MINUTE messages one visitor may send to the text chat in a minute

Each number can be changed in .env, for example VANI_MAX_ACTIVE_CALLS=3.
Behind a proxy (for example a Cloudflare link) every visitor seems to come from the same address.
Put TRUST_PROXY=1 in .env only when a proxy is really in front, so the real visitor address is read from its headers.
"""
import ipaddress
import os
import time

from dotenv import load_dotenv

load_dotenv()
if os.getenv("VERCEL"):
    if not os.getenv("TRUST_PROXY"):
        os.environ["TRUST_PROXY"] = "1"     # Vercel is the proxy in front of us


def _number(name, default):
    try:
        return max(1, int(os.getenv(name, default)))
    except ValueError:
        return default


MAX_CALL_SECONDS = _number("VANI_MAX_CALL_SECONDS", 270 if os.getenv("VERCEL") else 300)
MAX_ACTIVE_CALLS = _number("VANI_MAX_ACTIVE_CALLS", 2)
MAX_CALLS_PER_HOUR = _number("VANI_MAX_CALLS_PER_HOUR", 6)
MAX_CALLS_PER_DAY = _number("VANI_MAX_CALLS_PER_DAY", 150)
MAX_CHATS_PER_MINUTE = _number("VANI_MAX_CHATS_PER_MINUTE", 12)

TIME_UP = "I am sorry, our time for this call is over. Please call again, or ask the admission office for more help. Goodbye!"
BUSY = "All our lines are busy right now. Please try again in a few minutes."
TOO_MANY_FROM_YOU = "You have made several calls in the last hour. Please try again a little later."
DAY_FULL = "We have reached today's limit for demo calls. Please try again tomorrow."


def now():
    return time.time()                      # a function, so tests can replace the clock


_active = 0
_starts = {}                                # address -> times of the calls it started in the last hour
_day = []                                   # times of all calls started in the last 24 hours
_chats = {}                                 # address -> times of its chat messages in the last minute


def reset():
    global _active
    _active = 0
    _starts.clear()
    _day.clear()
    _chats.clear()


def client_ip(connection):
    """The visitor's address. Works for a normal request and for a WebSocket."""
    peer = connection.client.host if getattr(connection, "client", None) else "unknown"
    if os.getenv("TRUST_PROXY", "").strip().lower() not in ("1", "true", "yes"):
        return peer
    headers = connection.headers
    for value in (headers.get("cf-connecting-ip", ""), headers.get("x-forwarded-for", "").split(",")[0]):
        value = value.strip()
        try:
            return str(ipaddress.ip_address(value))
        except ValueError:
            continue                        # empty or not an address: never trust it
    return peer


def try_start(address):
    """Ask to start a call. Returns (True, "") and counts it, or (False, what to tell the visitor)."""
    global _active
    t = now()
    _day[:] = [x for x in _day if t - x < 86400]
    recent = [x for x in _starts.get(address, []) if t - x < 3600]
    if len(_day) >= MAX_CALLS_PER_DAY:
        return False, DAY_FULL
    if len(recent) >= MAX_CALLS_PER_HOUR:
        _starts[address] = recent
        return False, TOO_MANY_FROM_YOU
    if _active >= MAX_ACTIVE_CALLS:
        _starts[address] = recent
        return False, BUSY
    recent.append(t)
    _starts[address] = recent
    _day.append(t)
    _active += 1
    if len(_starts) > 500:                  # forget old addresses so the list cannot grow without end
        for key in [k for k, v in _starts.items() if not any(t - x < 3600 for x in v)]:
            _starts.pop(key, None)
    return True, ""


def finish():
    """A call that was allowed has ended."""
    global _active
    _active = max(0, _active - 1)


def allow_chat(address):
    """One text-chat message. False when the visitor sends too many in a minute."""
    t = now()
    recent = [x for x in _chats.get(address, []) if t - x < 60]
    if len(recent) >= MAX_CHATS_PER_MINUTE:
        _chats[address] = recent
        return False
    recent.append(t)
    _chats[address] = recent
    if len(_chats) > 500:
        for key in [k for k, v in _chats.items() if not any(t - x < 60 for x in v)]:
            _chats.pop(key, None)
    return True
