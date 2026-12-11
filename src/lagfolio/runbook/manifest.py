from lagfolio.rules import Reject, fields, integer, listing, slug, span


def description(body):
    fields(
        body,
        ("run", "clocks", "primary", "peer", "window", "overlap", "budget", "frames"),
    )
    run = slug(body["run"], "run")
    clocks = [slug(clock, "clock") for clock in listing(body["clocks"], "clocks", 32)]
    if len(set(clocks)) != len(clocks) or len(clocks) < 2:
        raise Reject(
            "clocks", "At least two distinct clock identities are required", 400
        )
    primary, peer = body["primary"], body["peer"]
    if primary == peer or primary not in clocks or peer not in clocks:
        raise Reject("clocks", "Primary and peer must be distinct declared clocks", 400)
    window = span(body["window"], "window", 0)
    overlap = integer(body["overlap"], "overlap", *window)
    budget = integer(body["budget"], "budget", 0, 10000)
    frames = normalize_frames(body["frames"], window, overlap, primary, peer)
    return dict(
        run=run,
        clocks=sorted(clocks),
        primary=primary,
        peer=peer,
        window=window,
        overlap=overlap,
        budget=budget,
        frames=frames,
    )


def datum(value):
    fields(value, ("counter", "trace"))
    label = value["trace"]
    if not isinstance(label, str) or not label or len(label) > 200:
        raise Reject("trace", "Trace text must be nonempty and bounded", 400)
    return {"counter": integer(value["counter"], "counter"), "trace": label}


def normalize_frames(rows, window, overlap, primary, peer):
    frames = {}
    for row in listing(rows, "frames", 4096):
        fields(row, ("tick", "tracks"))
        tick = integer(row["tick"], "tick", *window)
        tracks = fields(row["tracks"], (primary,), (peer,))
        if tick < overlap and peer in tracks:
            raise Reject(
                "overlap", "Peer trace appears before the overlap watermark", 400
            )
        if tick in frames:
            raise Reject("frame", "Repeated frame address", 400)
        actual = {clock: datum(value) for clock, value in tracks.items()}
        if actual[primary]["counter"] != tick:
            raise Reject("frame", "Primary counter differs from its frame address", 400)
        frames[tick] = {"tick": tick, "tracks": actual}
    if not frames:
        raise Reject("frame", "A visible primary frame is required", 400)
    return [frames[tick] for tick in sorted(frames)]
