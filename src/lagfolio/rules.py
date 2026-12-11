import hashlib
import json
import re


class Reject(ValueError):
    def __init__(self, code, message, status=409, detail=None):
        super().__init__(message)
        self.code = code
        self.status = status
        self.detail = detail


def fields(body, required, optional=()):
    if (
        not isinstance(body, dict)
        or not set(required) <= body.keys()
        or set(body) - set(required) - set(optional)
    ):
        raise Reject("shape", "Missing or unexpected fields", 400)
    return body


def slug(value, name):
    if not isinstance(value, str) or not re.fullmatch(
        r"[a-zA-Z0-9][a-zA-Z0-9_.-]{0,47}", value
    ):
        raise Reject("identity", f"Invalid {name}", 400)
    return value


def integer(value, name, low=-(10**9), high=10**9):
    if type(value) is not int or not low <= value <= high:
        raise Reject("integer", f"Invalid {name}", 400)
    return value


def listing(value, name, limit=4096):
    if not isinstance(value, list) or len(value) > limit:
        raise Reject("list", f"Invalid {name}", 400)
    return value


def span(value, name, low=-(10**9), high=10**9):
    pair = listing(value, name, 2)
    if len(pair) != 2:
        raise Reject("span", f"{name} requires two endpoints", 400)
    first, last = (integer(item, name, low, high) for item in pair)
    if first > last:
        raise Reject("span", f"{name} has reversed endpoints", 400)
    return [first, last]


def encode(value):
    return json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False
    )


def stamp(value):
    return hashlib.sha256(encode(value).encode()).hexdigest()


def token(value, name):
    if not isinstance(value, str) or not re.fullmatch(r"[0-9a-f]{64}", value):
        raise Reject("stamp", f"Invalid {name}", 400)
    return value
