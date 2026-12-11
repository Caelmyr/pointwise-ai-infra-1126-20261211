from lagfolio.bounds.service import radius
from lagfolio.rules import Reject, fields, integer, slug, span, stamp, token

KEYS = (
    "edition",
    "run",
    "manifest",
    "evidence",
    "mode",
    "floor",
    "tracks",
    "band",
    "correction",
)


def compile_edition(run, report, name, mode, correction=None):
    if mode not in ("pair", "local"):
        raise Reject("edition-mode", "Mode must be pair or local", 400)
    return {
        "edition": name,
        "run": run["run"],
        "manifest": stamp(run),
        "evidence": report["evidence"],
        "mode": mode,
        "floor": run["overlap"] if mode == "pair" else run["window"][0],
        "tracks": [run["primary"], run["peer"]] if mode == "pair" else [run["primary"]],
        "band": report["band"] if mode == "pair" else None,
        "correction": correction,
    }


def wrapped(body):
    return dict(body, stamp=stamp(body))


def verify(body, run):
    fields(body, (*KEYS, "stamp"))
    plain = {key: body[key] for key in KEYS}
    slug(body["edition"], "edition")
    token(body["evidence"], "evidence")
    if body["stamp"] != stamp(plain):
        raise Reject("edition-stamp", "Edition checksum does not match its content")
    reference = compile_edition(
        run, body, body["edition"], body["mode"], body["correction"]
    )
    if plain != reference:
        raise Reject("edition-scope", "Edition does not match this exact run manifest")
    if type(body["floor"]) is not int:
        raise Reject("edition-floor", "An integer watermark is required")
    if body["mode"] == "pair":
        band = span(body["band"], "band")
        correction = integer(body["correction"], "correction")
        if radius(band, correction) > run["budget"]:
            raise Reject("publish-budget", "Edition exceeds the publishing tolerance")
    elif body["correction"] is not None:
        raise Reject(
            "local-correction", "Primary-only editions must not carry a peer correction"
        )
    return body
