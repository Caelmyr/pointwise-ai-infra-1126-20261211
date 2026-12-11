"""Simultaneous difference-constraint interpretation of sealed comparisons.

Every clock in a run carries one fixed unknown integer offset ``x_c``.  An
observation ``from -> to`` with closed integer band ``[lo, hi]`` states

    lo <= x_to - x_from <= hi

which is the pair of difference constraints

    x_to - x_from <= hi          (edge from -> to, weight hi)
    x_from - x_to <= -lo         (edge to -> from, weight -lo)

The tightest achievable closed bound on ``x_peer - x_primary`` is obtained from
the all-pairs shortest paths of this graph.  A negative cycle means no common
integer assignment exists for *any* clock in the run.  A missing directed
path between the published pair means the two clocks are not linked tightly
enough to report a two-sided bound.
"""

from lagfolio.rules import Reject


def edge_ref(edge):
    return {
        "id": edge["obs"],
        "from": edge["u_name"],
        "to": edge["v_name"],
        "band": edge["band"],
        "role": edge["role"],
        "weight": edge["weight"],
    }


def build_edges(clocks, rows):
    index = {name: position for position, name in enumerate(clocks)}
    edges = []
    for row in rows:
        start = row["from"]
        end = row["to"]
        if start not in index or end not in index or start == end:
            # Upload validation already rejects these; the solver stays total.
            continue
        lo, hi = row["band"]
        identifier = row["id"]
        band = [lo, hi]
        edges.append(
            {
                "u": index[start],
                "v": index[end],
                "u_name": start,
                "v_name": end,
                "weight": hi,
                "obs": identifier,
                "role": "upper",
                "band": band,
            }
        )
        edges.append(
            {
                "u": index[end],
                "v": index[start],
                "u_name": end,
                "v_name": start,
                "weight": -lo,
                "obs": identifier,
                "role": "lower",
                "band": band,
            }
        )
    return index, edges


def floyd_warshall(n, edges):
    inf = 10**18
    dist = [[inf] * n for _ in range(n)]
    nxt = [[None] * n for _ in range(n)]
    direct = [[None] * n for _ in range(n)]
    for i in range(n):
        dist[i][i] = 0
        nxt[i][i] = i
    for edge in edges:
        a, b, weight = edge["u"], edge["v"], edge["weight"]
        if weight < dist[a][b]:
            dist[a][b] = weight
            nxt[a][b] = b
            direct[a][b] = edge
    for k in range(n):
        row_k = dist[k]
        for i in range(n):
            via_k = dist[i][k]
            if via_k == inf:
                continue
            row_i = dist[i]
            next_i = nxt[i]
            first_hop = nxt[i][k]
            for j in range(n):
                to_k = row_k[j]
                if to_k == inf:
                    continue
                candidate = via_k + to_k
                if candidate < row_i[j]:
                    row_i[j] = candidate
                    next_i[j] = first_hop
    return dist, nxt, direct


def reconstruct_path(start, target, nxt, direct):
    """Return the constraint edges on the reconstructed shortest path."""
    if nxt[start][target] is None:
        return None
    vertices = [start]
    current = start
    guard = 0
    while current != target:
        current = nxt[current][target]
        if current is None:
            return None
        vertices.append(current)
        guard += 1
        if guard > len(nxt) + 1:  # defensive: a negative cycle can loop
            return None
    path_edges = []
    for a, b in zip(vertices, vertices[1:]):
        edge = direct[a][b]
        if edge is None:
            return None
        path_edges.append(edge)
    return path_edges


def negative_cycle(edges, n):
    """Bellman-Ford parent walk returning the edges of one negative cycle."""
    dist = [0] * n
    parent = [None] * n
    parent_edge = [None] * n
    updated = None
    for _ in range(n):
        updated = None
        for edge in edges:
            candidate = dist[edge["u"]] + edge["weight"]
            if candidate < dist[edge["v"]]:
                dist[edge["v"]] = candidate
                parent[edge["v"]] = edge["u"]
                parent_edge[edge["v"]] = edge
                updated = edge["v"]
        if updated is None:
            return None
    # A relaxation on the n-th pass proves a reachable negative cycle.
    current = updated
    for _ in range(n):
        current = parent[current]
        if current is None:
            return None
    cycle_start = current
    cycle = []
    current = cycle_start
    while True:
        edge = parent_edge[current]
        if edge is None:
            return None
        cycle.append(edge)
        current = parent[current]
        if current == cycle_start:
            return cycle
        if len(cycle) > n + 1:
            return None


def solve(run, rows):
    """Interpret every sealed observation together.

    Returns the estimator contract ``{band, state, proof}`` plus checkable
    ``bounds`` and ``conflicts`` detail.
    """
    clocks = list(run["clocks"])
    primary, peer = run["primary"], run["peer"]
    index, edges = build_edges(clocks, rows)
    if primary not in index or peer not in index:
        raise Reject("clock-scope", "Published clocks are not declared", 400)
    n = len(clocks)
    dist, nxt, direct = floyd_warshall(n, edges)

    if any(dist[i][i] < 0 for i in range(n)):
        cycle = negative_cycle(edges, n) or []
        cycle_refs = [edge_ref(edge) for edge in cycle]
        proof = sorted({ref["id"] for ref in cycle_refs})
        return {
            "band": None,
            "state": "incompatible",
            "proof": proof,
            "bounds": None,
            "conflicts": [
                {
                    "cycle": cycle_refs,
                    "weight": sum(ref["weight"] for ref in cycle_refs),
                }
            ],
        }

    p, q = index[primary], index[peer]
    upper_distance = dist[p][q]
    lower_distance = dist[q][p]
    if upper_distance == 10**18 or lower_distance == 10**18:
        return {
            "band": None,
            "state": "unsupported",
            "proof": [],
            "bounds": None,
            "conflicts": [],
            "missing": {
                "primary": primary,
                "peer": peer,
                "connected": False,
            },
        }

    upper_path = reconstruct_path(p, q, nxt, direct) or []
    lower_path = reconstruct_path(q, p, nxt, direct) or []
    upper_evidence = [edge_ref(edge) for edge in upper_path]
    lower_evidence = [edge_ref(edge) for edge in lower_path]
    band = [-lower_distance, upper_distance]
    proof = sorted({ref["id"] for ref in (*lower_evidence, *upper_evidence)})
    return {
        "band": band,
        "state": "bounded",
        "proof": proof,
        "bounds": {
            "primary": primary,
            "peer": peer,
            "lower": {
                "difference": band[0],
                "value": lower_distance,
                "evidence": lower_evidence,
            },
            "upper": {
                "difference": band[1],
                "value": upper_distance,
                "evidence": upper_evidence,
            },
        },
        "conflicts": [],
    }
