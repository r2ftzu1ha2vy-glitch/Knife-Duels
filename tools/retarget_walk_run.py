#!/usr/bin/env python3
"""Rebuild the Walk and Run clips of Knife_Duels_Player.glb from the motion style
of Cavern_Player.glb.

    python retarget_walk_run.py --target Knife_Duels_Player.glb \
        --reference Cavern_Player.glb --out Knife_Duels_Player_v2.glb \
        --preview walk_run_compare.png

Only the clips named "Walk" and "Run" are rewritten. Every other clip, mesh and
node in the target file is left as it was. Channel targets and order are kept.

Sources, kept separate on purpose:
  reference "Walk"        -> leg swing, arm swing, torso counter-twist, foot lift
                             (clip is 2.0 s; time-scaled to the target's cycle time)
  reference "Steal Run"   -> leg-swing shape, foot lift and torso-twist amplitude only.
                             Its arms are raised overhead (carrying pose), so arms are
                             NOT taken from it. The reference file has no plain run.
  target original clips   -> cycle times, run leg/arm amplitude, run forward lean,
                             limb roll, rest pelvis height (so ground speed matches the
                             old clips; the game's move speeds are not known here).
"""
from __future__ import annotations

import argparse
import json
import math
import struct
from pathlib import Path

import numpy as np

FPS = 30
GRID = 240  # phase samples per cycle for the reference curves (even -> exact half shift)
HALF = GRID // 2
ROT_KEYS = {"translation": "t", "rotation": "r", "scale": "s"}


# ----------------------------------------------------------------------------- GLB I/O
def read_glb(path):
    data = Path(path).read_bytes()
    magic, version, length = struct.unpack_from("<4sII", data, 0)
    if magic != b"glTF" or version != 2 or length != len(data):
        raise ValueError(f"{path}: not a well-formed GLB 2.0 container")
    js = bn = None
    off = 12
    while off < length:
        clen, ctype = struct.unpack_from("<I4s", data, off)
        body = data[off + 8: off + 8 + clen]
        if ctype == b"JSON":
            js = json.loads(body)
        elif ctype == b"BIN\x00":
            bn = bytearray(body)
        off += 8 + clen
    if js is None or bn is None or len(js.get("buffers", [])) != 1:
        raise ValueError(f"{path}: expected one JSON chunk, one BIN chunk, one buffer")
    return js, bn


def write_glb(path, js, bn):
    while len(bn) % 4:
        bn.append(0)
    js["buffers"][0]["byteLength"] = len(bn)
    jb = json.dumps(js, separators=(",", ":")).encode()
    jb += b" " * (-len(jb) % 4)
    total = 12 + 8 + len(jb) + 8 + len(bn)
    blob = (struct.pack("<4sII", b"glTF", 2, total)
            + struct.pack("<I4s", len(jb), b"JSON") + jb
            + struct.pack("<I4s", len(bn), b"BIN\x00") + bytes(bn))
    Path(path).write_bytes(blob)


def read_acc(js, bn, idx):
    a = js["accessors"][idx]
    bv = js["bufferViews"][a["bufferView"]]
    if bv.get("byteStride"):
        raise ValueError("strided accessor not expected for animation data")
    n = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4}[a["type"]]
    if a["componentType"] != 5126:
        raise ValueError("only float accessors are supported here")
    off = bv.get("byteOffset", 0) + a.get("byteOffset", 0)
    return np.frombuffer(bytes(bn), dtype="<f4", count=a["count"] * n, offset=off).reshape(a["count"], n).astype(float)


def add_acc(js, bn, arr, typ):
    arr = np.ascontiguousarray(arr, dtype="<f4")
    if arr.ndim == 1:
        arr = arr[:, None]
    while len(bn) % 4:
        bn.append(0)
    off = len(bn)
    bn.extend(arr.tobytes())
    js["bufferViews"].append({"buffer": 0, "byteOffset": off, "byteLength": arr.nbytes})
    js["accessors"].append({
        "bufferView": len(js["bufferViews"]) - 1, "componentType": 5126,
        "count": int(arr.shape[0]), "type": typ,
        "min": arr.min(0).astype(float).tolist(), "max": arr.max(0).astype(float).tolist(),
    })
    return len(js["accessors"]) - 1


def clip_tracks(js, bn, clip):
    nodes = js["nodes"]
    anim = next((a for a in js["animations"] if a["name"] == clip), None)
    if anim is None:
        raise KeyError(f"clip '{clip}' not found")
    out = {}
    for ch in anim["channels"]:
        s = anim["samplers"][ch["sampler"]]
        if s.get("interpolation", "LINEAR") != "LINEAR":
            raise ValueError("only LINEAR sampling is supported")
        out[(nodes[ch["target"]["node"]]["name"], ch["target"]["path"])] = (
            read_acc(js, bn, s["input"])[:, 0], read_acc(js, bn, s["output"]))
    return out


# ----------------------------------------------------------------------------- math
def qmul(a, b):
    x1, y1, z1, w1 = a
    x2, y2, z2, w2 = b
    return np.array([w1 * x2 + x1 * w2 + y1 * z2 - z1 * y2,
                     w1 * y2 - x1 * z2 + y1 * w2 + z1 * x2,
                     w1 * z2 + x1 * y2 - y1 * x2 + z1 * w2,
                     w1 * w2 - x1 * x2 - y1 * y2 - z1 * z2])


def qaxis(axis, deg):
    h = math.radians(deg) / 2
    q = np.zeros(4)
    q[axis] = math.sin(h)
    q[3] = math.cos(h)
    return q


def qnorm(q):
    q = np.asarray(q, float)
    q = q / np.linalg.norm(q)
    return q if q[3] >= 0 else -q


def qmat(q):
    x, y, z, w = q
    return np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
                     [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                     [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]])


def pitch_deg(q):
    """Forward swing of a limb hanging along -Y. +Z is forward in both files. Positive = foot/hand forward."""
    v = qmat(q) @ np.array([0.0, -1.0, 0.0])
    return math.degrees(math.atan2(v[2], -v[1]))


def yaw_deg(q):
    return math.degrees(2 * math.atan2(q[1], q[3]))


def cube_corners(half):
    return np.array([[sx * half[0], sy * half[1], sz * half[2]]
                     for sx in (-1, 1) for sy in (-1, 1) for sz in (-1, 1)])


# ----------------------------------------------------------------------------- reference curves
def sym_pair(r, l, center=True):
    if center:
        r = r - r.mean()
        l = l - l.mean()
    a = 0.5 * (r + np.roll(l, -HALF))
    return a, np.roll(a, -HALF)


def sym_single(y):
    y = y - y.mean()
    return 0.5 * (y - np.roll(y, -HALF))


def samp(arr, phi):
    return np.interp(phi, np.linspace(0, 1, len(arr) + 1), np.append(arr, arr[0]))


def reference_curves(js, bn, clip):
    tr = clip_tracks(js, bn, clip)
    nodes = {n["name"]: n for n in js["nodes"]}
    T = float(tr[("Right_Leg", "rotation")][0][-1])
    grid = np.arange(GRID) / GRID

    def scalar(name, fn):
        t, v = tr[(name, "rotation")]
        k = np.array([fn(q) for q in v])
        return np.interp(grid * T, t, k), abs(k[-1] - k[0])

    legR, c1 = scalar("Right_Leg", pitch_deg)
    legL, c2 = scalar("Left_Leg", pitch_deg)
    armR, c3 = scalar("Right_Arm", pitch_deg)
    armL, c4 = scalar("Left_Arm", pitch_deg)
    yaw, c5 = scalar("Torso", yaw_deg)

    # lowest point of each leg box, world space, per key; ground = 90th percentile of the lower foot
    low = {}
    for side, name in (("R", "Right_Leg"), ("L", "Left_Leg")):
        t, tra = tr[(name, "translation")]
        _, rot = tr[(name, "rotation")]
        corners = cube_corners(0.5 * np.array(nodes[name]["scale"]))
        low[side] = np.interp(grid * T, t, [tra[i][1] + (corners @ qmat(rot[i]).T)[:, 1].min() for i in range(len(t))])
    ground = float(np.percentile(np.minimum(low["R"], low["L"]), 90))
    liftR, liftL = sym_pair(np.clip(low["R"] - ground, 0, None), np.clip(low["L"] - ground, 0, None), center=False)

    legRs, _ = sym_pair(legR, legL)
    armRs, armLs = sym_pair(armR, armL)
    yaws = sym_single(yaw)
    return {
        "T": T, "legR": legRs, "legL": np.roll(legRs, -HALF), "armR": armRs, "armL": armLs,
        "yaw": yaws, "liftR": liftR, "liftL": liftL, "ground": ground,
        "closure_deg": max(c1, c2, c3, c4, c5),
        "leg_amp": float(np.abs(legRs).max()), "arm_amp": float(np.abs(armRs).max()),
        "yaw_amp": float(np.abs(yaws).max()), "lift_peak": float(liftR.max()),
        "arm_vs_leg_corr": float(np.corrcoef(armRs, legRs)[0, 1]),
        "yaw_vs_leg_corr": float(np.corrcoef(yaws, legRs)[0, 1]),
    }


# ----------------------------------------------------------------------------- target constants (from the ORIGINAL clips)
def original_constants(js, bn):
    walk = clip_tracks(js, bn, "Walk")
    run = clip_tracks(js, bn, "Run")

    def f0(tr, name, path):
        return tr[(name, path)][1][0]

    def half_range(tr, name):
        p = [pitch_deg(q) for q in tr[(name, "rotation")][1]]
        return (max(p) - min(p)) / 2

    return {
        "walk_T": float(walk[("Hips", "rotation")][0][-1]),
        "run_T": float(run[("Hips", "rotation")][0][-1]),
        "hips_y": float(f0(walk, "Hips", "translation")[1]),
        "hip_x_R": float(f0(walk, "HipR", "translation")[0]),
        "hip_x_L": float(f0(walk, "HipL", "translation")[0]),
        "leg_roll_R": math.degrees(2 * math.asin(f0(walk, "HipR", "rotation")[2])),
        "leg_roll_L": math.degrees(2 * math.asin(f0(walk, "HipL", "rotation")[2])),
        "arm_roll_R": math.degrees(2 * math.asin(f0(walk, "ShoulderR", "rotation")[2])),
        "arm_roll_L": math.degrees(2 * math.asin(f0(walk, "ShoulderL", "rotation")[2])),
        "run_lean": math.degrees(2 * math.asin(f0(run, "Spine", "rotation")[0])),
        "run_neck": math.degrees(2 * math.asin(f0(run, "NeckPivot", "rotation")[0])),
        "run_leg_deg": half_range(run, "HipR"),
        "run_arm_deg": half_range(run, "ShoulderR"),
    }


# ----------------------------------------------------------------------------- solver
def foot_low_local(q, half, off_y):
    """Lowest y of a leg box relative to its hip joint."""
    c = cube_corners(half) + np.array([0.0, off_y, 0.0])
    return float((c @ qmat(q).T)[:, 1].min())


def solve_clip(js, K, T, legR_deg, legL_deg, armR_deg, armL_deg, yaw_deg_, liftR, liftL, lean, neck):
    nodes = {n["name"]: n for n in js["nodes"]}
    half = 0.5 * np.array(nodes["RightLeg"]["scale"])
    off_y = nodes["RightLeg"]["translation"][1]
    n = max(2, round(T * FPS))
    phi = np.arange(n + 1) / n
    times = phi * T

    def rot_track(fn):
        return np.array([qnorm(fn(f)) for f in range(n + 1)])

    pr, pl = samp(legR_deg, phi), samp(legL_deg, phi)
    ar, al = samp(armR_deg, phi), samp(armL_deg, phi)
    yw = samp(yaw_deg_, phi)
    lr, ll = samp(liftR, phi), samp(liftL, phi)

    q_hipR = rot_track(lambda f: qmul(qaxis(0, -pr[f]), qaxis(2, K["leg_roll_R"])))
    q_hipL = rot_track(lambda f: qmul(qaxis(0, -pl[f]), qaxis(2, K["leg_roll_L"])))
    q_shR = rot_track(lambda f: qmul(qaxis(0, -ar[f]), qaxis(2, K["arm_roll_R"])))
    q_shL = rot_track(lambda f: qmul(qaxis(0, -al[f]), qaxis(2, K["arm_roll_L"])))
    q_spine = rot_track(lambda f: qmul(qaxis(0, lean), qaxis(1, yw[f])))
    q_neck = rot_track(lambda f: qmul(qaxis(1, -yw[f]), qaxis(0, neck)))
    ident = np.tile([0, 0, 0, 1.0], (n + 1, 1))

    # standing foot height: pitch 0, lift 0, pelvis at its rest height
    rest = foot_low_local(qnorm(qaxis(2, K["leg_roll_R"])), half, off_y)
    h0 = K["hips_y"] + rest

    lowR = np.array([foot_low_local(q, half, off_y) for q in q_hipR])
    lowL = np.array([foot_low_local(q, half, off_y) for q in q_hipL])
    tgtR, tgtL = h0 + lr, h0 + ll
    hips = np.minimum(tgtR - lowR, tgtL - lowL)  # pelvis rides the supporting leg
    core = hips[:-1]
    smooth = 0.25 * np.roll(core, 1) + 0.5 * core + 0.25 * np.roll(core, -1)  # periodic 3-tap
    hips = np.append(smooth, smooth[0])
    yR, yL = tgtR - hips - lowR, tgtL - hips - lowL  # hip-joint offsets that pin both feet exactly to their targets

    tr = {
        ("Rig", "rotation"): ident, ("Hips", "rotation"): ident, ("Spine", "rotation"): q_spine,
        ("NeckPivot", "rotation"): q_neck, ("ShoulderR", "rotation"): q_shR, ("ShoulderL", "rotation"): q_shL,
        ("HipR", "rotation"): q_hipR, ("HipL", "rotation"): q_hipL,
        ("Rig", "translation"): np.zeros((n + 1, 3)),
        ("Hips", "translation"): np.stack([np.zeros(n + 1), hips, np.zeros(n + 1)], 1),
        ("HipR", "translation"): np.stack([np.full(n + 1, K["hip_x_R"]), yR, np.zeros(n + 1)], 1),
        ("HipL", "translation"): np.stack([np.full(n + 1, K["hip_x_L"]), yL, np.zeros(n + 1)], 1),
    }
    stats = {"frames": n + 1, "pelvis_range": (float(hips.min()), float(hips.max())),
             "hipjoint_y_range": (float(min(yR.min(), yL.min())), float(max(yR.max(), yL.max())))}
    return times, tr, stats


def replace_clip(js, bn, clip, times, tracks):
    anim = next(a for a in js["animations"] if a["name"] == clip)
    nodes = js["nodes"]
    t_acc = add_acc(js, bn, times, "SCALAR")
    seen = set()
    for ch in anim["channels"]:
        key = (nodes[ch["target"]["node"]]["name"], ch["target"]["path"])
        if key not in tracks:
            raise KeyError(f"channel {key} of '{clip}' has no new data")
        arr = tracks[key]
        s = anim["samplers"][ch["sampler"]]
        s["input"] = t_acc
        s["output"] = add_acc(js, bn, arr, "VEC4" if ch["target"]["path"] == "rotation" else "VEC3")
        seen.add(key)
    if seen != set(tracks):
        raise KeyError(f"unused tracks for '{clip}': {set(tracks) - seen}")


# ----------------------------------------------------------------------------- forward kinematics (independent check)
def node_local(n, ov):
    t = np.array(ov.get("t", n.get("translation", [0, 0, 0])), float)
    r = np.array(ov.get("r", n.get("rotation", [0, 0, 0, 1])), float)
    s = np.array(ov.get("s", n.get("scale", [1, 1, 1])), float)
    m = np.eye(4)
    m[:3, :3] = qmat(r) * s[None, :]
    m[:3, 3] = t
    return m


def world_mats(js, ov):
    nodes = js["nodes"]
    parent = {c: i for i, n in enumerate(nodes) for c in n.get("children", [])}
    cache = {}

    def w(i):
        if i not in cache:
            m = node_local(nodes[i], ov.get(nodes[i]["name"], {}))
            cache[i] = w(parent[i]) @ m if i in parent else m
        return cache[i]

    return {nodes[i]["name"]: w(i) for i in range(len(nodes))}


def pose_at(tracks, k):
    ov = {}
    for (name, path), (_, v) in tracks.items():
        ov.setdefault(name, {})[ROT_KEYS[path]] = v[k]
    return ov


def mesh_corners(js, node):
    a = js["accessors"][js["meshes"][node["mesh"]]["primitives"][0]["attributes"]["POSITION"]]
    lo, hi = np.array(a["min"]), np.array(a["max"])
    return np.array([[x, y, z] for x in (lo[0], hi[0]) for y in (lo[1], hi[1]) for z in (lo[2], hi[2])])


def foot_metrics(js, bn, clip, ground):
    tr = clip_tracks(js, bn, clip)
    times = next(iter(tr.values()))[0]
    nodes = {n["name"]: n for n in js["nodes"]}
    corners = {nm: mesh_corners(js, nodes[nm]) for nm in ("RightLeg", "LeftLeg")}
    low = {"R": [], "L": []}
    zs = {"R": [], "L": []}
    hips = []
    for k in range(len(times)):
        wm = world_mats(js, pose_at(tr, k))
        hips.append(wm["Hips"][1, 3])
        for side, nm in (("R", "RightLeg"), ("L", "LeftLeg")):
            p = (np.c_[corners[nm], np.ones(8)] @ wm[nm].T)[:, :3]
            low[side].append(p[:, 1].min())
            local_y = corners[nm][:, 1]
            zs[side].append(p[local_y == local_y.min(), 2].mean())  # centre of the sole, continuous through the whole swing
    low = {s: np.array(v) for s, v in low.items()}
    zs = {s: np.array(v) for s, v in zs.items()}
    support = np.where(low["R"] <= low["L"], 0, 1)
    sup_low = np.where(support == 0, low["R"], low["L"]) - ground
    speeds = []
    for k in range(len(times) - 1):
        if support[k] == support[k + 1] and abs(sup_low[k]) < 0.005 and abs(sup_low[k + 1]) < 0.005:  # planted frames only
            z = zs["R"] if support[k] == 0 else zs["L"]
            speeds.append(-(z[k + 1] - z[k]) / (times[k + 1] - times[k]))
    speeds = np.array(speeds) if speeds else np.array([float("nan")])
    return {
        "duration": float(times[-1]), "pelvis_y": (float(min(hips)), float(max(hips))),
        "support_foot_height": (float(sup_low.min()), float(sup_low.max())),
        "swing_lift_max": float(max(low["R"].max(), low["L"].max()) - ground),
        "support_speed": (float(speeds.min()), float(speeds.mean()), float(speeds.max())), "planted_frames": int(len(speeds)),
    }


# ----------------------------------------------------------------------------- preview
def hull(pts):
    pts = sorted(set(map(tuple, np.round(pts, 6))))
    if len(pts) < 3:
        return np.array(pts)

    def cross(o, a, b):
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])

    lo, up = [], []
    for p in pts:
        while len(lo) >= 2 and cross(lo[-2], lo[-1], p) <= 0:
            lo.pop()
        lo.append(p)
    for p in reversed(pts):
        while len(up) >= 2 and cross(up[-2], up[-1], p) <= 0:
            up.pop()
        up.append(p)
    return np.array(lo[:-1] + up[:-1])


def preview(rows, path, ground):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.patches import Polygon

    cols = 6
    fig, axes = plt.subplots(len(rows), cols, figsize=(cols * 1.7, len(rows) * 2.3))
    colors = {"R": "#d9534f", "L": "#4a76c7", "B": "#9aa0a6", "H": "#e0b88a"}
    parts = [("RightLeg", "R"), ("RightArm", "R"), ("Torso", "B"), ("Head", "H"), ("LeftLeg", "L"), ("LeftArm", "L")]
    for r, (label, js, bn, clip) in enumerate(rows):
        tr = clip_tracks(js, bn, clip)
        n = len(next(iter(tr.values()))[0]) - 1
        nodes = {nd["name"]: nd for nd in js["nodes"]}
        for c in range(cols):
            ax = axes[r, c]
            wm = world_mats(js, pose_at(tr, round(c * n / cols)))
            for nm, ck in parts:
                p = (np.c_[mesh_corners(js, nodes[nm]), np.ones(8)] @ wm[nm].T)[:, :3]
                ax.add_patch(Polygon(hull(p[:, [2, 1]]), closed=True, fc=colors[ck], ec="black", lw=0.5, alpha=0.9))
            ax.axhline(ground, color="green", lw=0.8)
            ax.set_xlim(-0.8, 0.8)
            ax.set_ylim(-0.05, 2.0)
            ax.set_aspect("equal")
            ax.set_xticks([])
            ax.set_yticks([])
            if c == 0:
                ax.set_ylabel(label, fontsize=8)
    fig.suptitle("side view, character faces right, green line = standing foot height; columns = 6 equal phases of the loop", fontsize=8)
    fig.tight_layout()
    fig.savefig(path, dpi=110)


# ----------------------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--target", required=True)
    ap.add_argument("--reference", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--preview")
    ap.add_argument("--walk-seconds", type=float, help="default: original Walk duration")
    ap.add_argument("--run-seconds", type=float, help="default: original Run duration")
    ap.add_argument("--run-leg-deg", type=float, help="run leg swing half-range, default: original Run")
    ap.add_argument("--run-arm-deg", type=float, help="run arm swing half-range, default: original Run")
    a = ap.parse_args()

    js, bn = read_glb(a.target)
    ref_js, ref_bn = read_glb(a.reference)
    K = original_constants(js, bn)
    walk_ref = reference_curves(ref_js, ref_bn, "Walk")
    run_ref = reference_curves(ref_js, ref_bn, "Steal Run")

    walk_T = a.walk_seconds or K["walk_T"]
    run_T = a.run_seconds or K["run_T"]
    run_leg = a.run_leg_deg or K["run_leg_deg"]
    run_arm = a.run_arm_deg or K["run_arm_deg"]

    print("reference Walk      : T=%.3fs legs +-%.1f deg arms +-%.1f deg yaw +-%.1f deg lift peak %.3f  loop-closure err %.2f deg"
          % (walk_ref["T"], walk_ref["leg_amp"], walk_ref["arm_amp"], walk_ref["yaw_amp"], walk_ref["lift_peak"], walk_ref["closure_deg"]))
    print("reference Steal Run : T=%.3fs legs +-%.1f deg yaw +-%.1f deg lift peak %.3f" % (run_ref["T"], run_ref["leg_amp"], run_ref["yaw_amp"], run_ref["lift_peak"]))
    print("phase checks (Walk) : arm-vs-leg corr %.2f (expect ~ -1), yaw-vs-leg corr %.2f" % (walk_ref["arm_vs_leg_corr"], walk_ref["yaw_vs_leg_corr"]))
    if walk_ref["arm_vs_leg_corr"] > -0.8:
        raise SystemExit("reference arms are not anti-phase to same-side legs; refusing to guess the pairing")

    # original-clip metrics, measured before anything is replaced
    ground = None
    old = {}
    for clip in ("Walk", "Run"):
        pass
    tr0 = clip_tracks(js, bn, "Walk")
    nodes = {n["name"]: n for n in js["nodes"]}
    wm0 = world_mats(js, pose_at(tr0, 0))
    ground = float((np.c_[mesh_corners(js, nodes["RightLeg"]), np.ones(8)] @ wm0["RightLeg"].T)[:, 1].min())
    for clip in ("Walk", "Run"):
        old[clip] = foot_metrics(js, bn, clip, ground)
    preview_rows = []
    if a.preview:
        old_js = json.loads(json.dumps(js))
        old_bn = bytearray(bn)
        preview_rows += [("old Walk", old_js, old_bn, "Walk")]

    # Walk: reference curves directly
    times, trk, st_w = solve_clip(js, K, walk_T, walk_ref["legR"], walk_ref["legL"], walk_ref["armR"], walk_ref["armL"],
                                  walk_ref["yaw"], walk_ref["liftR"], walk_ref["liftL"], lean=0.0, neck=0.0)
    replace_clip(js, bn, "Walk", times, trk)

    # Run: reference shape/lift/yaw amplitude, original amplitude/time/lean
    n_leg = run_ref["legR"] / np.abs(run_ref["legR"]).max()
    yaw_sign = 1.0 if walk_ref["yaw_vs_leg_corr"] > 0 else -1.0
    times, trk, st_r = solve_clip(js, K, run_T, n_leg * run_leg, -n_leg * run_leg, -n_leg * run_arm, n_leg * run_arm,
                                  yaw_sign * run_ref["yaw_amp"] * n_leg, run_ref["liftR"], run_ref["liftL"],
                                  lean=K["run_lean"], neck=K["run_neck"])
    replace_clip(js, bn, "Run", times, trk)

    write_glb(a.out, js, bn)

    # verify from the file that was actually written
    js2, bn2 = read_glb(a.out)
    for acc in js2["accessors"]:
        bv = js2["bufferViews"][acc["bufferView"]]
        n = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4, "MAT4": 16}[acc["type"]]
        size = {5126: 4, 5125: 4, 5123: 2, 5121: 1, 5122: 2, 5120: 1}[acc["componentType"]]
        assert acc.get("byteOffset", 0) + acc["count"] * n * size <= bv["byteLength"], "accessor overruns its bufferView"
        assert bv.get("byteOffset", 0) + bv["byteLength"] <= len(bn2), "bufferView overruns the buffer"
    for an in js2["animations"]:
        for s in an["samplers"]:
            assert js2["accessors"][s["input"]]["count"] == js2["accessors"][s["output"]]["count"], an["name"]
    print("\nFILE STRUCTURE OK (accessor / bufferView bounds, sampler counts)\n")
    print("%-5s %-4s %8s %20s %20s %10s %26s %8s" % ("clip", "", "seconds", "pelvis y min..max", "support foot height", "max lift", "planted sole speed mn/avg/mx", "planted"))
    for clip in ("Walk", "Run"):
        new = foot_metrics(js2, bn2, clip, ground)
        for tag, m in (("old", old[clip]), ("new", new)):
            print("%-5s %-4s %8.3f %9.3f..%-9.3f %9.3f..%-9.3f %10.3f %8.2f /%6.2f /%6.2f %6d" % (
                clip, tag, m["duration"], m["pelvis_y"][0], m["pelvis_y"][1], m["support_foot_height"][0], m["support_foot_height"][1],
                m["swing_lift_max"], *m["support_speed"], m["planted_frames"]))
    print("\nWalk hip-joint offset range %.3f..%.3f | Run hip-joint offset range %.3f..%.3f" % (*st_w["hipjoint_y_range"], *st_r["hipjoint_y_range"]))

    if a.preview:
        preview_rows += [("new Walk", js2, bn2, "Walk"), ("old Run", old_js, old_bn, "Run"), ("new Run", js2, bn2, "Run")]
        preview(preview_rows, a.preview, ground)
        print("preview written:", a.preview)


if __name__ == "__main__":
    main()
