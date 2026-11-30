"""Node layout checks for n8n workflows: find and remove overlapping nodes (box + label area, as the n8n editor draws them).

    overlaps(workflow_dict) -> [(a, b), ...]
    declutter(nodes, connections) -> moves nodes in place until nothing overlaps
"""

from __future__ import annotations

LC = "@n8n/n8n-nodes-langchain."
WIDE = {"agent", "chainLlm", "textClassifier", "informationExtractor", "sentimentAnalysis"}
LABEL_H = 64          # up to three label lines + subtitle under a node
GAP = 16              # minimum clear space between footprints


def kind(n):
    return n["type"].split(".")[-1]


def is_sub(n, subs):
    return n["name"] in subs


def sub_nodes(conn):
    return {src for src, kinds in conn.items() for ck in kinds if ck != "main"}


def footprint(n, subs):
    """Rectangle (x0, y0, x1, y1) a node occupies on the n8n canvas, label included."""
    x, y = n["position"]
    k = kind(n)
    if k == "stickyNote":
        return (x, y, x + n["parameters"].get("width", 240), y + n["parameters"].get("height", 160))
    if k.startswith("vectorStore"):          # n8n draws vector stores as wide pills (they take an embeddings input)
        return (x - 10, y, x + 250, y + 100 + 30)
    if is_sub(n, subs):                       # round sub-node, label under it
        return (x - 35, y, x + 115, y + 80 + LABEL_H)
    if k in WIDE:
        return (x, y, x + 260, y + 100 + 30)
    return (x - 30, y, x + 130, y + 100 + LABEL_H)


def _hit(a, b, gap=GAP):
    return a[0] < b[2] + gap and b[0] < a[2] + gap and a[1] < b[3] + gap and b[1] < a[3] + gap


def overlaps(wf: dict):
    nodes, conn = wf["nodes"], wf.get("connections", {})
    subs = sub_nodes(conn)
    fp = {n["name"]: footprint(n, subs) for n in nodes}
    real = [n for n in nodes if kind(n) != "stickyNote"]
    notes = [n for n in nodes if kind(n) == "stickyNote"]
    out = []
    for i, a in enumerate(real):
        for b in real[i + 1:]:
            if _hit(fp[a["name"]], fp[b["name"]]):
                out.append((a["name"], b["name"]))
        for s in notes:
            if _hit(fp[a["name"]], fp[s["name"]], 8):
                out.append((a["name"], s["name"]))
    for i, s in enumerate(notes):
        for t in notes[i + 1:]:
            if _hit(fp[s["name"]], fp[t["name"]], 8):
                out.append((s["name"], t["name"]))
    return out


def declutter(nodes: list, conn: dict, max_rounds=200):
    """Resolve overlaps: sticky notes move up, sub-nodes of one root spread sideways, other nodes push the rest of the flow right or down."""
    subs = sub_nodes(conn)
    by = {n["name"]: n for n in nodes}
    owner = {src: t["node"] for src, kinds in conn.items() for ck, outs in kinds.items() if ck != "main" for out in outs for t in out}
    for _ in range(max_rounds):
        pairs = overlaps({"nodes": nodes, "connections": conn})
        if not pairs:
            return True
        a, b = (by[pairs[0][0]], by[pairs[0][1]])
        fa, fb = footprint(a, subs), footprint(b, subs)
        if kind(a) == "stickyNote" or kind(b) == "stickyNote":
            note, other = (a, b) if kind(a) == "stickyNote" else (b, a)
            fn, fo = footprint(note, subs), footprint(other, subs)
            if kind(other) == "stickyNote":          # two notes: push the right one further right
                right = note if note["position"][0] >= other["position"][0] else other
                left = other if right is note else note
                right["position"][0] = footprint(left, subs)[2] + 24
            elif fo[1] > note["position"][1] + 70:  # node sits in the lower part of the note: shorten the note
                note["parameters"]["height"] = max(60, fo[1] - note["position"][1] - 14)
            elif fn[3] - (fo[3] + 14) >= 70:        # node pokes into the top of the note: trim the note from the top
                bottom = fn[3]
                note["position"][1] = fo[3] + 14
                note["parameters"]["height"] = bottom - note["position"][1]
            else:                                    # no room: lift the note clear of it
                note["position"][1] -= (fn[3] - fo[1]) + 24
            continue
        left, right = (a, b) if (fa[0], fa[1]) <= (fb[0], fb[1]) else (b, a)
        fl, fr = footprint(left, subs), footprint(right, subs)
        dx = fl[2] + GAP - fr[0] + 1
        dy = fl[3] + GAP - fr[1] + 1
        if is_sub(right, subs) and is_sub(left, subs) and owner.get(right["name"]) == owner.get(left["name"]):
            right["position"][0] += dx                       # siblings under one AI node: spread sideways
            continue
        if is_sub(right, subs) or is_sub(left, subs):        # a sub-node hits a main node: drop the sub-node lower
            sub = right if is_sub(right, subs) else left
            main = left if sub is right else right
            sub["position"][1] = footprint(main, subs)[3] + GAP + 1
            for s2 in [x for x, o in owner.items() if o == sub["name"]]:
                by[s2]["position"][1] = max(by[s2]["position"][1], sub["position"][1] + 180)
            continue
        if dx <= dy or abs(fl[1] - fr[1]) < 40:               # same row: push everything from here rightwards
            x0 = right["position"][0]
            for n in nodes:
                if n["position"][0] >= x0 and kind(n) != "stickyNote":
                    n["position"][0] += dx
        else:                                                # stacked: push this node (and its sub-nodes) down
            right["position"][1] += dy
            for s2 in [x for x, o in owner.items() if o == right["name"]]:
                by[s2]["position"][1] += dy
    return not overlaps({"nodes": nodes, "connections": conn})
