#!/usr/bin/env python3
"""MINI-MPEG 2, THE PYTHON PART: turns a short clip (mp4, mov, webm, gif ...) into a Shadertoy import file that plays it. No sound.

    python3 mp4_to_minimpeg2.py CLIP.mp4 OUT.json [--size 256] [--fps 15] [--start 0] [--seconds 8] [--kb 171] [--crop X0,Y0,X1,Y1]

  CLIP      anything ffmpeg can read
  OUT.json  a Shadertoy import file: the clip in Buffer A (and B, C), the player in the buffer after them, the Image tab shows it
  --size    the longer side in pixels (both sides become multiples of 16: the clip is trimmed a little for that, never stretched)
  --fps     pictures per second
  --start, --seconds   the part to use
  --kb      how much data it may take: 57 KB a tab, at most three tabs = 171 (1 KB of data = about 3.3 KB of GLSL text)
  --crop    the part of the picture to use, in shares of its width and height, e.g. .1,.1,.9,.9

It tries a few qualities and keeps the best one that fits. Needs numpy and ffmpeg.
minimpeg2.glsl (the GLSL part, the same for every clip) must lie beside this script; the format is described at its top."""
import argparse, json, os, subprocess, sys, time, zlib
import numpy as np

ZZ = sorted(((u, v) for u in range(8) for v in range(8)), key=lambda q: (q[0] + q[1], q[0] if (q[0] + q[1]) % 2 else q[1]))   # (down, across)
DOWN, ACROSS = np.array(ZZ).T
DCT = np.array([[(np.sqrt(1 / 8) if u == 0 else .5) * np.cos(np.pi * (2 * x + 1) * u / 16) for x in range(8)] for u in range(8)], np.float32)
QUANT = [[16, 18, 17, 16, 20, 26, 33, 35, 37, 39, 42, 44, 46, 48, 50],   # blocks drawn new: how coarse a wave's step is, for each diagonal
         [16, 14, 17, 21, 24, 28, 33, 35, 37, 39, 41, 43, 45, 47, 50]]   # (mini-JPEG's, measured on photos). Corrections: all alike
Z4 = [(u, v) for u, v in ZZ if u < 4 and v < 4]; D4 = np.array([[(.5 if u == 0 else np.sqrt(.5)) * np.cos(np.pi * (2 * x + 1) * u / 8) for x in range(4)] for u in range(4)], np.float32)
LITTLE = np.zeros((64, 8, 8), np.float32)                    # a tile as four of 4 x 4: wave k is wave k // 4 of its quarter k % 4
for k in range(64): (u, v), y, x = Z4[k // 4], 4 * (k >> 1 & 1), 4 * (k & 1); LITTLE[k, y:y + 4, x:x + 4] = np.outer(D4[u], D4[v])
LITTLE = LITTLE.reshape(64, 64)
NEW = [np.array(q, np.float32)[DOWN + ACROSS] / 16 for q in QUANT]
STEP = dict(first=.6, cut=.75, P=1., B1=1.3, B2=1.6)         # the steps of the kinds of pictures: what others are built on is finer
PLACE = list(STEP)
COLOUR = .5            # the colours' step against the brightness's
KEEP = .11             # what a bit is worth, in squared steps
SOFT, EDGE, FLAT = .2, 1., .2                                # smoothing tile edges, in steps: at most this much; less over a jump and beside a slope larger than that, none over twice that
APART, OLD = 4, 2      # every 4th picture is made from the one before; pictures kept from the scenes before
GROUP, TAB = 160, 3582 * 16                                  # about how many bytes follow each other without an address; bytes in one tab
PAD = 36
# where the chances of each question begin: does a block stay as predicted? as before? is it new? in quarters? made from which side? ...
SKIP, STAY, FRESH, SPLIT, SIDE, WAY, HAS, MEAN, LEVEL, WAVE, LAST, SMALL, MANY = 1, 13, 19, 25, 31, 49, 65, 89, 105, 249, 585, 753, 755
BAND = np.array([0] * 2 + [1] * 8 + [2] * 54); SPOT = np.array([k if k < 16 else 12 + k // 4 for k in range(64)]); BANDS, SPOTS = BAND.tolist(), SPOT.tolist()


# ── pictures, tiles, waves ──
def cubic(x): x = np.abs(x); return np.where(x < 1, (1.5 * x - 2.5) * x * x + 1, np.where(x < 2, ((2.5 - .5 * x) * x - 4) * x + 2, 0)).astype(np.float32)
C4 = np.array([cubic(np.arange(-1, 3) - f / 8) for f in range(8)], np.float32)
def waves(t): return (DCT @ t @ DCT.T)[:, DOWN, ACROSS]
def pixels(c): r = np.zeros((len(c), 8, 8), np.float32); r[:, DOWN, ACROSS] = c; return DCT.T @ r @ DCT
def whole(p): return ((np.clip(np.floor(p * 1024 + np.float32(.5)), -2048, 2047)) / 1024).astype(np.float32)          # as the shader keeps them: 12 bits


class Kept:                                                  # a picture others are made from: the brightness at every quarter pixel, the colours with a rim
    def __init__(o, planes):
        p = np.pad(planes[0], PAD + 2, 'edge'); n = p.shape[1]; H = [sum(C4[2 * f, i] * p[:, i:n - 3 + i] for i in range(4)) for f in range(4)]; n = p.shape[0]
        o.y = np.stack([np.stack([sum(C4[2 * g, i] * a[i:n - 3 + i] for i in range(4)) for a in H]) for g in range(4)]); o.c = [np.pad(p, PAD, 'edge') for p in planes[1:]]
def grab(U, x, y, v, s):                                     # s x s pixels at (x, y), shifted by v quarter pixels, for many places at once
    r = np.arange(s); vx, vy = v[:, 0], v[:, 1]
    return U[(vy & 3)[:, None, None], (vx & 3)[:, None, None], (y + PAD + 1 + (vy >> 2))[:, None, None] + r[None, :, None], (x + PAD + 1 + (vx >> 2))[:, None, None] + r[None, None, :]]
def grab_colour(p, x, y, v, s):                              # the same for a colour: half size, so eighths
    r = np.arange(-1, s + 2); vx, vy = v[:, 0], v[:, 1]; a = p[(y + PAD + (vy >> 3))[:, None, None] + r[None, :, None], (x + PAD + (vx >> 3))[:, None, None] + r[None, None, :]]
    wx, wy = C4[vx & 7], C4[vy & 7]; b = sum(wx[:, i, None, None] * a[:, :, i:i + s] for i in range(4)); return sum(wy[:, i, None, None] * b[:, i:i + s] for i in range(4))


# ── numbers as yes / no questions ── a question with its answer: 2 x question + answer
def number(q, v):                                            # 0, 1, 2 ...: how many bits v + 1 has, then those bits
    u = v + 1; n = u.bit_length() - 1; t = [2 * (q + min(i, 5)) + 1 for i in range(n)] + [2 * (q + min(n, 5))]
    for i in range(n - 1, -1, -1): t.append(2 * (q + 6 + (n > 1) if i == n - 1 else 0) + (u >> i & 1))
    return t
def signed(q, v): t = number(q, abs(v)); return t + [int(v < 0)] if v else t


def tile(q, kind, first):                                    # one tile's levels
    t = []; before = 0; k = first; there = np.flatnonzero(q).tolist(); s = 2 * (WAVE + 56 * kind)
    for i, z in enumerate(there):
        while k < z: t.append(s + 2 * (28 * before + SPOTS[k])); before = 0; k += 1
        v = int(q[z]); t.append(s + 2 * (28 * before + SPOTS[k]) + 1); t += number(LEVEL + 8 * (3 * kind + BANDS[k]), abs(v) - 1); t.append(int(v < 0)); before = 1
        if k < 63: t.append(2 * (LAST + 28 * kind + SPOTS[k]) + (i == len(there) - 1))
        k += 1
    return t


class Costs:                                                 # what each answer costs in bits, with the chances p (a byte a question: how likely a yes is)
    def __init__(o, p):
        q = (p.astype(float) + .5) / 256; o.t = np.empty(2 * MANY); o.t[0::2] = -np.log2(1 - q); o.t[1::2] = -np.log2(q); o.t = o.t.astype(np.float32); o.l = l = o.t.tolist(); of = lambda t: sum(l[x] for x in t)
        o.level = np.array([[[0] + [of(number(LEVEL + 8 * (3 * c + b), m)) + 1 for m in range(63)] for b in range(3)] for c in range(6)], np.float32)
        o.way = [np.array([of(signed(WAY + 8 * k, d)) for d in range(256)], np.float32) for k in range(2)]
        o.wave = o.t[2 * WAVE:2 * LAST].reshape(6, 2, 28, 2)[:, :, SPOT]; o.last = o.t[2 * LAST:2 * SMALL].reshape(6, 28, 2)[:, SPOT]


def chances(count): n = count + .4; p = np.clip(np.floor(256 * n[:, 1] / n.sum(1)), 0, 255).astype(np.uint8); p[0] = 128; return p
def first_guess():
    c = np.ones((MANY, 2)); c[SKIP:STAY] = (3, 7); c[FRESH:SPLIT] = (20, 1); c[SPLIT:SIDE] = (3, 1); c[WAVE:LAST] = (4, 1); c[LAST:] = (3, 1); c[LEVEL:WAVE] = (2, 1); return chances(c * 10)


def pack(t, p):                                              # answers -> bytes (arithmetic codes). Whatever comes after them cannot change them
    low, size, n = 0, 0xffffffff, 4; p = p.tolist()
    for x in t:
        yes = (size >> 8) * p[x >> 1] + (size >> 9)
        if x & 1: size = yes
        else: low += yes; size -= yes
        while size < 1 << 24: low <<= 8; size <<= 8; n += 1
    for m in range(n + 1):                                   # the shortest number in the range
        s = 8 * (n - m); v = -(-low >> s)
        if (v + 1) << s <= low + size: return v.to_bytes(m, 'big')


def choose(X, lam, w, kind, first, C):
    """which waves to keep and how strong, for all tiles at once. X in steps, w = what a squared step counts. Returns the levels, what each tile costs
    when it has waves (closeness + lam x bits, without its own flag), what it costs without"""
    T = len(X); E = (X[:, first:] ** 2 * w[first:]).sum(1); out = np.zeros((T, 64), np.int32); A = np.abs(X); on = (A[:, first:] >= .5).any(1); J = np.full(T, np.inf, np.float32)
    if not on.any(): return out, J, E
    A = A[on]; n = len(A); K = first + np.flatnonzero((A[:, first:] >= .5).any(0)).max(); s0, s1 = C.wave[kind, 0, :, 0] * lam, C.wave[kind, 0, :, 1] * lam; p0, p1 = C.wave[kind, 1, :, 0] * lam, C.wave[kind, 1, :, 1] * lam
    e0, e1 = (C.last[kind, :, i] * lam for i in (0, 1)); e0[63] = e1[63] = 0; Z = np.cumsum(s0); z = lambda k: Z[k] if k >= 0 else 0.; lc = C.level[kind] * lam
    F = np.full((K + 1, n), np.inf, np.float32); came = np.full((K + 1, n), -1, np.int16); lev = np.zeros((K + 1, n), np.int32); R = np.full(n, -z(first - 1), np.float32); arg = np.full(n, -1, np.int16)
    top = np.floor(A + .5).astype(np.int32)                  # F[k] = the best with a wave at k; R = the best way to a gap that goes on (without the zeros up to there)
    for k in range(first, K + 1):
        a = A[:, k]; b = R + z(k - 1) + s1[k]; g = arg
        if k > first: c = F[k - 1] + e0[k - 1] + p1[k]; q = c < b; b = np.where(q, c, b); g = np.where(q, k - 1, arg)
        t = top[:, k]; best = np.full(n, np.inf, np.float32); bl = np.zeros(n, np.int32)
        for l in (t, t - 1):
            v = np.where(l > 0, w[k] * ((a - l) ** 2 - a * a) + lc[BAND[k]][np.clip(l, 0, 63)] + (l > 63) * lam * 2 * np.log2(np.maximum(l, 64) / 63.), np.inf); q = v < best; best = np.where(q, v, best); bl = np.where(q, l, bl)
        F[k] = b + best; came[k] = g; lev[k] = bl
        if first < k < K: c = F[k - 1] + e0[k - 1] + p0[k] - Z[k]; q = c < R; R = np.where(q, c, R); arg = np.where(q, k - 1, arg).astype(np.int16)
    end = F + e1[:K + 1, None]; k = end.argmin(0); t = np.arange(n); best = end[k, t]; o = np.zeros((n, 64), np.int32); k = np.where(np.isfinite(best), k, -1)
    while (k >= 0).any(): m = k >= 0; o[t[m], k[m]] = lev[k[m], t[m]]; k = np.where(m, came[np.maximum(k, 0), t], -1)
    out[on] = o * np.sign(X[on]).astype(np.int32); J[on] = E[on] + best; return out, J, E


# ── the plan ──
def match(S, R, reach=12):                                   # on the clip itself: each block's like, whole pixels, 16 x 16 and 8 x 8; at half size. How far off they are
    h, w = S.shape; half = lambda a: (a[0::2, 0::2] + a[1::2, 0::2] + a[0::2, 1::2] + a[1::2, 1::2]) / 4; s, r = half(S), half(R); p = np.pad(r, reach, 'edge'); H, W = s.shape
    way = sorted(((x, y) for x in range(-reach, reach + 1) for y in range(-reach, reach + 1)), key=lambda q: q[0] ** 2 + q[1] ** 2); mh, mw = h // 16, w // 16
    b16 = np.full((mh, mw), np.inf, np.float32); v16 = np.zeros((mh, mw, 2), int); b8 = np.full((2 * mh, 2 * mw), np.inf, np.float32); v8 = np.zeros((2 * mh, 2 * mw, 2), int)
    for x, y in way:
        d = np.abs(p[reach + y:reach + y + H, reach + x:reach + x + W] - s).reshape(2 * mh, 4, 2 * mw, 4).sum((1, 3)); g = d < b8 * .99; b8[g] = d[g]; v8[g] = (x, y)
        d = d.reshape(mh, 2, mw, 2).sum((1, 3)); g = d < b16 * .995; b16[g] = d[g]; v16[g] = (x, y)
    return 2 * v16.reshape(-1, 2), 2 * v8.reshape(mh, 2, mw, 2, 2).swapaxes(1, 2).reshape(-1, 4, 2), float(b16.sum()) * 4


def plan(clip):
    """the order of the pictures: (which one, made from A, and B, its layer, its place in STEP, what a block that stays is made from: 0 = A, 2 = both), and each one's slot"""
    n = len(clip); y = [c[0] for c in clip]; plain = [float(np.abs(p - p.reshape(p.shape[0] // 16, 16, -1, 16).mean((1, 3)).repeat(16, 0).repeat(16, 1)).sum()) for p in y]
    diff = [0.] + [match(y[f], y[f - 1], 6)[2] for f in range(1, n)]; cut = [f for f in range(1, n) if diff[f] > .55 * plain[f] and diff[f] > 2.2 * np.median(diff[max(1, f - 6):f + 7])]
    order = [(0, None, None, 0, 'first', 0)]; ends = []
    def mid(a, b, layer):
        if b - a > 1: m = (a + b) // 2; layer = layer if b - a > 2 else 2; order.append((m, a, b, layer, 'B%d' % layer, 2)); mid(a, m, 2); mid(m, b, 2)
    for s, e in zip([0] + cut, cut + [n]):
        if s: ends = (ends + [s - 1])[-OLD:]; like = min((match(y[s], y[r], 12)[2], r) for r in ends); order.append((s, like[1] if like[0] < .8 * plain[s] else None, None, 0, 'cut', 0))   # back to a scene from before?
        while s < e - 1: p = s + min(APART, e - 1 - s); order.append((p, s, None, 0, 'P', 0)); mid(s, p, 1); s = p
    used = {x[0]: i for i, x in enumerate(order)}
    for i, x in enumerate(order):
        for r in x[1:3]:
            if r is not None: used[r] = i
    slots, there, done = [], {}, set()                       # a slot is free when its picture was shown and nothing more is made from it
    for i, x in enumerate(order):
        shown = next(k for k in range(n + 1) if k not in done) - 1; free = sorted((f, s) for s, f in there.items() if used[f] < i and f < shown and not (x[0] == n - 1 and s == 0))
        s = free[0][1] if free else len(there); there[s] = x[0]; slots.append(s); done.add(x[0])
    if len(there) > 8: sys.exit('more than 8 slots')
    fields = {}
    for f, a, b, *_ in order:
        for r in (a, b):
            if r is not None: fields[f, r] = match(y[f], y[r])
    return order, slots, len(there), fields


# ── the encoder ──
class Coder:
    def __init__(o, clip, order, fields, step, p, per=None):
        o.clip, o.order, o.fields, o.step, o.C, o.per = clip, order, fields, step, Costs(p), per; o.h, o.w = clip[0][0].shape; o.mh, o.mw = o.h // 16, o.w // 16; y, x = np.mgrid[0:o.mh, 0:o.mw]; o.x, o.y = x.ravel(), y.ravel(); o.n = len(o.x)
        o.px = (o.x[:, None] * 2 + np.array([0, 1, 0, 1])).ravel(); o.py = (o.y[:, None] * 2 + np.array([0, 0, 1, 1])).ravel(); o.kinds = np.zeros(5, int); o.steps = [[np.float32('%.7g' % (step * s * c)) for c in (1, COLOUR)] for s in STEP.values()]

    def mb(o, P): return [P[0].reshape(o.mh, 16, o.mw, 16).swapaxes(1, 2).reshape(-1, 16, 16)] + [p.reshape(o.mh, 8, o.mw, 8).swapaxes(1, 2).reshape(-1, 8, 8) for p in P[1:]]
    def plane(o, m, s): return m.reshape(o.mh, o.mw, s, s).swapaxes(1, 2).reshape(o.mh * s, o.mw * s)
    def off(o, a, b): return (((a[0] - b[0]) ** 2).sum((1, 2)) + 4 * sum(((p - q) ** 2).sum((1, 2)) for p, q in zip(a[1:], b[1:]))) / o.s[0] ** 2
    def bits_way(o, d): d = np.minimum(np.abs(d), 255); return o.C.way[0][d[..., 0]] + o.C.way[1][d[..., 1]]

    def search(o, S, U, x, y, s, starts, near, W=None):      # W: the other half of a prediction from both sides
        T = S if W is None else 2 * S - W; k = 1. if W is None else .5; best = np.zeros((len(x), 2), int); cost = np.full(len(x), np.inf, np.float32); lam = np.float32(np.sqrt(KEEP) * 1.2)
        def look(v):
            v = np.clip(v, -127, 127); c = k * np.abs(grab(U, x, y, v, s) - T).sum((1, 2)) / o.s[0] + lam * o.bits_way(v - near); g = c < cost; best[g], cost[g] = v[g], c[g]
        for v in starts: look(v)
        for r in ((2, 1) if W is None else (1,)):
            at = best.copy()
            for d in ((-r, 0), (r, 0), (0, -r), (0, r), (-r, -r), (r, r), (-r, r), (r, -r)): look(at + d)
        return best, cost

    def motion(o, S, A, B, fa, fb, s, own):                  # the best ways for blocks of s x s: from A (0), from B (1) or from both (2)
        if s == 16: x, y, T = o.x * 16, o.y * 16, S
        else: x, y, T = o.px * 8, o.py * 8, S.reshape(o.n, 2, 8, 2, 8).swapaxes(2, 3).reshape(-1, 8, 8)
        zero = np.zeros((len(x), 2), int); lam = np.sqrt(KEEP) * 1.2; r = []
        for i, (R, f) in enumerate(((A, fa), (B, fb))):
            if R is None: r.append((zero, np.full(len(x), np.inf))); continue
            v = 4 * f; side = np.roll(v, 1, 0); prior = np.repeat(own[i], 4, 0) if own else side; r.append(o.search(T, R.y, x, y, s, (zero, v, prior, side), prior))
        d = (r[1][1] < r[0][1]).astype(int); c = np.minimum(r[0][1], r[1][1]); va, vb = r[0][0], r[1][0]; own = [va.copy(), vb.copy()]
        if B is not None:
            pb = grab(B.y, x, y, vb, s); a2, _ = o.search(T, A.y, x, y, s, (va,), va, pb); pa = grab(A.y, x, y, a2, s); b2, _ = o.search(T, B.y, x, y, s, (vb,), vb, pa)
            c2 = np.abs((pa + grab(B.y, x, y, b2, s)) / 2 - T).sum((1, 2)) / o.s[0] + lam * (o.bits_way(a2 - np.roll(a2, 1, 0)) + o.bits_way(b2 - np.roll(b2, 1, 0))); g = c2 < c; d = np.where(g, 2, d); va = np.where(g[:, None], a2, va); vb = np.where(g[:, None], b2, vb)
        return d, va, vb, own

    def predict(o, A, B, i, d, va, vb, s):                   # blocks i (s = 16) or quarters (s = 8), all three planes
        x, y = (o.x[i] * 16, o.y[i] * 16) if s == 16 else (o.px[i] * 8, o.py[i] * 8); out = [np.zeros((len(i), k, k), np.float32) for k in (s, s // 2, s // 2)]
        for R, v, one in ((A, va, 0), (B, vb, 1)):
            m = np.flatnonzero((d == one) | (d == 2))
            if not len(m): continue
            k = np.where(d[m] == 2, .5, 1.).astype(np.float32)[:, None, None]; out[0][m] += k * grab(R.y, x[m], y[m], v[m], s)
            for j in (0, 1): out[1 + j][m] += k * grab_colour(R.c[j], x[m] // 2, y[m] // 2, v[m], s // 2)
        return out
    def join(o, P): return [p.reshape(-1, 2, 2, s, s).swapaxes(2, 3).reshape(-1, 2 * s, 2 * s) for p, s in zip(P, (8, 4, 4))]

    def has(o, on, new):                                     # which of a block's six tiles have waves
        t = []; b = (3 if new else o.layer) * 6 + HAS
        for c in (0, 1):
            n = 0
            for k in (range(4) if c == 0 else (4, 5)): t.append(2 * (b + 3 * c + min(n, 2)) + int(on[k])); n += int(on[k])
        return t

    def fix(o, D, new=False):                                # what is left of the blocks (or blocks to draw new) -> levels, what they cost, their pixels, which tiles have small waves
        n = len(D[0]); L = np.zeros((n, 6, 64), np.int32); J = np.zeros(n); A = []; little = np.zeros((n, 6), bool)
        for c, t in ((0, D[0].reshape(n, 2, 8, 2, 8).swapaxes(2, 3).reshape(-1, 8, 8)), (1, D[1]), (2, D[2])):
            st = o.s[c > 0]; u = NEW[c > 0] if new else np.ones(64, np.float32); X = waves(t) / (st * u); w = u * u * np.float32(4 * COLOUR ** 2 if c else 1); kind = 2 * new + (c > 0)
            q, j, e = choose(X, KEEP, w, kind, int(new), o.C); f = HAS + (3 if new else o.layer) * 6 + 3 * (c > 0) + 1; of = lambda q, a: KEEP * o.C.t[2 * q + a]; j = j + of(f, 1); e = e + of(f, 0); sm = np.zeros(len(q), bool)
            if not new: q4, j4, _ = choose(t.reshape(-1, 64) @ LITTLE.T / st, KEEP, w, 4 + (c > 0), 0, o.C); j = j + of(SMALL + (c > 0), 0); j4 = j4 + of(f, 1) + of(SMALL + (c > 0), 1); sm = (j4 < j) & (j4 < e); q[sm] = q4[sm]; j = np.where(sm, j4, j)
            g = e <= j; q[g] = 0; j = np.minimum(j, e)
            if new: q[:, 0] = np.round(X[:, 0]); j = j + (X[:, 0] - q[:, 0]) ** 2 * w[0] + KEEP * 6
            r = pixels(q * u * st)
            if sm.any(): r[sm] = ((q[sm] * st).astype(np.float32) @ LITTLE).reshape(-1, 8, 8)
            if c: L[:, 3 + c] = q; little[:, 3 + c] = sm; J += j; A.append(r)
            else: L[:, :4] = q.reshape(n, 4, 64); little[:, :4] = sm.reshape(n, 4); J += j.reshape(n, 4).sum(1); A.append(r.reshape(n, 2, 2, 8, 8).swapaxes(2, 3).reshape(n, 16, 16))
        return L, J, A, little

    def smooth(o, P):                                        # the edges between tiles
        out = []
        for i, p in enumerate(P):
            st = o.s[i > 0]; e = np.zeros_like(p); a, jump, slope = (np.float32(k) * st for k in (SOFT, EDGE, FLAT))
            for Q, D in ((p, e), (p.T, e.T)):
                c = np.arange(8, Q.shape[1], 8); p1, p0, q0, q1 = (Q[:, c + j] for j in (-2, -1, 0, 1)); s = np.clip((4 * (q0 - p0) + p1 - q1) / 8, -a, a) * np.clip(2 - np.abs(q0 - p0) / jump, 0, 1) * np.clip(2 - np.maximum(np.abs(p1 - p0), np.abs(q1 - q0)) / slope, 0, 1); D[:, c - 1] += s; D[:, c] -= s
            out.append(whole(p + e))
        return out

    def picture(o, num):
        f, ra, rb, layer, place, stay = o.order[num]; S = o.mb(o.clip[f]); o.layer = layer; o.s = o.steps[PLACE.index(place)]; n = o.n; A, B = o.ref.get(ra), o.ref.get(rb)
        if A is not None:
            fa = o.fields[f, ra]; fb = o.fields[f, rb] if B is not None else (None, None)
            d1, a1, b1, own = o.motion(S[0], A, B, fa[0], fb[0], 16, None); P1 = o.predict(A, B, np.arange(n), d1, a1, b1, 16); one = (d1, a1, b1, P1, *o.fix([s - p for s, p in zip(S, P1)]))
            d2, a2, b2, _ = o.motion(S[0], A, B, fa[1].reshape(-1, 2), fb[1].reshape(-1, 2) if B is not None else None, 8, own); P2 = o.join(o.predict(A, B, np.arange(4 * n), d2, a2, b2, 8)); four = (d2.reshape(n, 4), a2.reshape(n, 4, 2), b2.reshape(n, 4, 2), P2, *o.fix([s - p for s, p in zip(S, P2)]))
            z = np.zeros((n, 2), int); PS = o.predict(A, B, np.arange(n), np.full(n, stay), z, z, 16); JS = o.off(S, PS); flat = sum(((p - p.mean((1, 2), keepdims=True)) ** 2).sum((1, 2)) * k for p, k in zip(S, (1, 4, 4))) / o.s[0] ** 2
            low = np.minimum(np.minimum(one[5], four[5]), JS); j = np.flatnonzero((low > 60 * KEEP) & (flat < 2 * low + 100) | (place == 'cut'))
        else: one = four = PS = JS = None; j = np.arange(n)
        LN, JN, AN = np.zeros((n, 6, 64), np.int32), np.full(n, np.inf), [np.zeros_like(p) for p in S]
        if len(j):
            LN[j], JN[j], c, _ = o.fix([p[j] for p in S], True)
            for p, q in zip(AN, c): p[j] = q
        g = 16 if o.per is None else o.group[num]
        while 1:                                             # a group: at most 240 bytes, so its length is a byte
            code, out, kinds = o.decide(S, A, B, stay, one, four, PS, JS, LN, JN, AN, g); b = [sum(o.C.l[x] for t in code[k:k + g] for x in t) / 8 for k in range(0, n, g)]
            if max(b) < 240 or g == 2: break
            g //= 2
        if A is not None: o.kinds += np.bincount(kinds, minlength=5)
        o.shown[f] = o.smooth([whole(o.plane(p, s)) for p, s in zip(out, (16, 8, 8))])
        if any(f in x[1:3] for x in o.order[num + 1:]): o.ref[f] = Kept(o.shown[f])
        for r in [r for r in o.ref if not any(r in x[1:3] for x in o.order[num + 1:])]: del o.ref[r]
        return code, g, sum(b)

    def decide(o, S, A, B, stay, one, four, PS, JS, LN, JN, AN, group):          # block by block: what is best, and its questions and answers
        n, l, layer, lam = o.n, o.C.l, o.layer, KEEP; code = []; out = [np.zeros_like(p) for p in S]; kinds = np.full(n, 4)
        def ways(d, va, vb, dl, la, lb):
            w = []; dx = (0, 0)
            if B is not None:
                x = 2 * (SIDE + 6 * layer + 2 * dl); w.append(x + int(d == 2))
                if d != 2: w.append(x + 2 + int(d == 1))
            if d != 1: dx = (va[0] - la[0], va[1] - la[1]); w += signed(WAY, dx[0]) + signed(WAY + 8, dx[1]); la = va
            if d != 0:
                p = (lb[0] - dx[0], lb[1] - dx[1]) if d == 2 else lb; w += signed(WAY, vb[0] - p[0]) + signed(WAY + 8, vb[1] - p[1]); lb = vb
            return w, la, lb
        for m in range(n):
            if m % group == 0: dl, la, lb, s1, s2, ls, ln, lp = stay, (0, 0), (0, 0), 1, 1, 0, 0, 0; mean = [0, 0, 0]
            t = []; best = np.inf; k = 4
            if A is not None:
                sk = 2 * (SKIP + 4 * layer + 2 * s2 + s1); q = 2 * (STAY + 2 * layer + ls); same = dl == stay and la == (0, 0) and (lb == (0, 0) or stay != 2)
                best = JS[m] + lam * (l[sk + 1] + (0 if same else l[q + 1])); k = 0
                if not same:                                 # goes along with the block before it
                    if dl == one[0][m] and (dl == 1 or la == tuple(one[1][m])) and (dl == 0 or lb == tuple(one[2][m])): G = [p[m:m + 1] for p in one[3]]
                    else: G = o.predict(A, B, np.array([m]), np.array([dl]), np.array([la]), np.array([lb]), 16)
                    c = float(o.off([p[m:m + 1] for p in S], G)[0]) + lam * (l[sk + 1] + l[q])
                    if c < best: best = c; k = 1
                fr = 2 * (FRESH + 2 * layer + ln); sp = 2 * (SPLIT + 2 * layer + lp); base = l[sk] + l[fr]
                for i, V in ((2, one), (3, four)):
                    if V[5][m] >= best: continue
                    w = []; y = (dl, la, lb)
                    for u in ((m,) if i == 2 else ((m, 0), (m, 1), (m, 2), (m, 3))): d = int(V[0][u]); e, xa, xb = ways(d, tuple(V[1][u].tolist()), tuple(V[2][u].tolist()), *y); w += e; y = (d, xa, xb)
                    c = V[5][m] + lam * (base + l[sp + i - 2] + sum(l[x] for x in w))
                    if c < best: best = c; k = i; W, Y = w, y
                if JN[m] + lam * (l[sk] + l[fr + 1]) < best: k = 4
                if k < 2:
                    t.append(sk + 1)
                    if not same: t.append(q + (k == 0))
                    if k == 0: G = [p[m:m + 1] for p in PS]; dl, la, lb = stay, (0, 0), (0, 0)
                    for r, g in zip(out, G): r[m] = g[0]
                    s1, s2, ls, ln, lp = 1, s1, int(k == 0), 0, 0; kinds[m] = k; code.append(t); continue
                t += [sk, fr + (k == 4)]
                if k < 4:
                    V = (one, four)[k - 2]; L = V[4][m]; on = (L != 0).any(1); t.append(sp + k - 2); t += W; t += o.has(on, False)
                    for i in np.flatnonzero(on).tolist(): sm = int(V[7][m, i]); t.append(2 * (SMALL + (i > 3)) + sm); t += tile(L[i], int(i > 3) + 4 * sm, 0)
                    for r, p, a in zip(out, V[3], V[6]): r[m] = p[m] + a[m]
                    dl, la, lb = Y; s1, s2, ls, ln, lp = 0, s1, 0, 0, int(k == 3); kinds[m] = k; code.append(t); continue
            on = (LN[m, :, 1:] != 0).any(1); t += o.has(on, True)
            for i in range(6):
                c = max(0, i - 3); v = int(LN[m, i, 0]); t += signed(MEAN + 8 * (i > 3), v - mean[c]); mean[c] = v
                if on[i]: t += tile(np.where(np.arange(64) > 0, LN[m, i], 0), 2 + int(i > 3), 1)
            for r, a in zip(out, AN): r[m] = a[m]
            s1, s2, ls, ln, lp = 0, s1, 0, 1, 0; code.append(t)
        return code, out, kinds

    def run(o):
        if o.per is not None:                                # blocks in a group: as many as make about GROUP bytes
            o.group = []
            for b in o.per:
                g = 2
                while g < o.n and b * 2 * g / o.n < GROUP: g *= 2
                o.group.append(g)
        o.ref, o.shown = {}, {}; o.code = [o.picture(k) for k in range(len(o.order))]; o.per = [c[2] for c in o.code]
        o.count = np.bincount(np.concatenate([np.array(m, np.int32) for c in o.code for m in c[0] if m]), minlength=2 * MANY).reshape(-1, 2); return o

    def stream(o, slots):
        """the bytes: the chances, the kinds of pictures (4 bytes each), then each picture: its kind, how long its groups are, the groups"""
        p = chances(o.count); at = {x[0]: s for x, s in zip(o.order, slots)}; packed = [[pack([x for t in c[k:k + g] for x in t], p) for k in range(0, o.n, g)] for c, g, _ in o.code]; o.wide = 1 + any(len(x) > 255 for c in packed for x in c); kinds, body = {}, b''
        for i, ((f, a, b, layer, place, stay), (c, g, _), x) in enumerate(zip(o.order, o.code, packed)):
            k = bytes([slots[i] | at.get(a, 15) << 4, at.get(b, 15) | layer << 4 | stay << 6, PLACE.index(place) | g.bit_length() - 1 << 4, f - i + 128]); body += bytes([kinds.setdefault(k, len(kinds))]) + b''.join(len(y).to_bytes(o.wide, 'big') for y in x) + b''.join(x)
        head = p.tobytes() + b''.join(kinds); return head + body + bytes(6), len(head)


def read(path, size, fps, start, seconds, crop):
    q = json.loads(subprocess.run(['ffprobe', '-v', 'error', '-select_streams', 'v:0', '-show_streams', '-of', 'json', path], capture_output=True, text=True, check=True).stdout)['streams'][0]
    W, H = q['width'], q['height']
    if any(abs(int(d.get('rotation', 0))) % 180 == 90 for d in q.get('side_data_list', [])): W, H = H, W
    x0, y0, x1, y1 = crop; cw, ch = W * (x1 - x0), H * (y1 - y0); k = size / max(cw, ch); w, h = (max(16, 16 * int(round(v * k / 16))) for v in (cw, ch))
    vf = 'crop=%d:%d:%d:%d,fps=%g,scale=%d:%d:force_original_aspect_ratio=increase:flags=lanczos+accurate_rnd,crop=%d:%d,format=rgb24' % (cw, ch, W * x0, H * y0, fps, w, h, w, h)
    raw = subprocess.run(['ffmpeg', '-v', 'error', '-ss', str(start), '-t', str(seconds), '-i', path, '-vf', vf, '-f', 'rawvideo', '-'], capture_output=True, check=True).stdout
    a = np.frombuffer(raw, np.uint8); n = len(a) // (w * h * 3)
    if n < 2: sys.exit('no pictures in that part of the clip')
    return a[:n * w * h * 3].reshape(n, h, w, 3).astype(np.float32) / 255


def convert(V, budget, say=print):
    n, h, w = V.shape[:3]; q = V[:, ::3, ::3].reshape(-1, 3).astype(float); mid = np.round(q.mean(0), 4)
    ax = np.linalg.svd(q - mid, full_matrices=False)[2]; ax = np.round(ax * np.where(ax.sum(1) < 0, -1, 1)[:, None], 4)   # the clip's own brightness and colour axes
    Q = (V - mid.astype(np.float32)) @ np.linalg.inv(ax).astype(np.float32); half = lambda a: (a[0::2, 0::2] + a[1::2, 0::2] + a[0::2, 1::2] + a[1::2, 1::2]) / 4
    clip = [(p[..., 0].copy(), half(p[..., 1]), half(p[..., 2])) for p in Q]; order, slots, many, fields = plan(clip); c = Coder(clip, order[:24], fields, .08, first_guess()).run(); p, per = chances(c.count + .05), None
    guess = c.per[0] + sum(c.per[1:]) / max(1, len(c.per) - 1) * (n - 1); s, pts, best = float(np.clip(.08 * (guess / budget) ** .85, .002, .6)), [], None   # from the first 24 pictures
    for i in range(9):                                       # the finest step that fits; the chances get better with every round
        t = time.time(); c = Coder(clip, order, fields, float('%.5f' % s), p, per).run(); d = c.stream(slots); size = len(d[0]); fits = size <= budget; p, per = chances(c.count), c.per
        say('  try %d: step %.4f -> %.1f KB%s (%.0f s)' % (i + 1, c.step, size / 1000, ' fits' if fits else '', time.time() - t)); pts.append((c.step, size))
        if fits and (best is None or c.step < best[0].step): best = (c, d)
        if best and i > 0 and size > .985 * budget and fits or best and best[0].step <= .0021: break
        a = np.log(pts[-2:]); k = np.clip((a[1, 1] - a[0, 1]) / (a[1, 0] - a[0, 0]), -2.5, -.5) if len(a) > 1 and abs(a[1, 0] - a[0, 0]) > 1e-4 else -1.1
        s = max(.002, float(np.exp(np.log(c.step) + (np.log(budget * (.994 if i < 5 else .97)) - np.log(size)) / k)))
        if len(pts) > 1 and any(abs(s / p_ - 1) < 1e-3 for p_, _ in pts[1:]) and best: break
    if not best: sys.exit('it does not fit: a smaller --size, fewer --seconds or a lower --fps')
    c, d = best; c.slots = many                              # the pictures as the shader shows them
    x = np.clip((np.arange(w) - .5) / 2, 0, w // 2 - 1); y = np.clip((np.arange(h) - .5) / 2, 0, h // 2 - 1); X, Y = x.astype(int), y.astype(int); fx, fy = (x - X).astype(np.float32), (y - Y).astype(np.float32)[:, None]
    def big(p): p = np.pad(p, ((0, 1), (0, 1)), 'edge'); r = p[:, X] * (1 - fx) + p[:, X + 1] * fx; return r[Y] * (1 - fy) + r[Y + 1] * fy
    img = np.stack([np.clip(np.stack([p[0], big(p[1]), big(p[2])], -1) @ ax.astype(np.float32) + mid.astype(np.float32), 0, 1) for p in (c.shown[f] for f in range(n))])
    return c, d, mid, ax, img


num = lambda x: (lambda t: t + '.' if '.' not in t else t)(('%.8f' % x).rstrip('0').rstrip('.') or '0'); f3 = lambda a: 'vec3(' + ', '.join(map(num, a)) + ')'
rows = lambda c, k=6: ',\n'.join(','.join('ivec4(%d,%d,%d,%d)' % tuple(r) for r in c[i:i + k]) for i in range(0, len(c), k))

DATA = '''// ── MINI-MPEG 2 ── %s: a part of the clip%s, %d bytes, written by mp4_to_minimpeg2.py. The player is in %s.
// Unpacked once into this buffer, 24 bits a number (a float holds that exactly), and only carried along after that. iChannel0 = this buffer itself.
%s

ivec4 row(int i)
{
%s
}

void mainImage(out vec4 fragColor, in vec2 fragCoord)
{
    ivec2 p = ivec2(fragCoord);
    int t = p.x + 128*p.y;                                                             // 128 texels a line; the one after the last holds this clip's own number
    fragColor = vec4(t == %d ? %d. : 0.);
    if (p.x > 127 || t >= %d) return;
    fragColor = texelFetch(iChannel0, p, 0);
    if (iFrame > 0 && texelFetch(iChannel0, ivec2(%d, %d), 0).x == %d.) return;
    ivec3 n = 3*t + ivec3(0, 1, 2);
    int a = row(n.x >> 2)[n.x & 3], b = row(n.y >> 2)[n.y & 3], c = row(n.z >> 2)[n.z & 3];
    fragColor = vec4((a >> 8) & 16777215, (a & 255) << 16 | ((b >> 16) & 65535), (b & 65535) << 8 | ((c >> 24) & 255), c & 16777215);
}
'''


def shader(name, c, d, mid, ax):
    data, start = d; n = -(-len(data) // TAB); w, h = c.w, c.h; F = len(c.code); no = 2 + zlib.crc32(data) % 60000; here = os.path.dirname(os.path.abspath(__file__))
    if n > 3: sys.exit('more than three tabs')
    ids = ['4dXGR8', 'XsXGR8', '4sXGR8', 'XdfGR8']; tabname = lambda i: 'Buffer ' + 'ABCD'[i]; s = dict(filter='nearest', wrap='clamp', vflip='true', srgb='false', internal='byte')
    buf = lambda i, ch: dict(id=ids[i], filepath='/media/previz/buffer0%d.png' % i, previewfilepath='/media/previz/buffer0%d.png' % i, type='buffer', channel=ch, sampler=dict(s), published=1)
    tab = lambda i, code, inputs: dict(inputs=inputs, outputs=[dict(id=ids[i], channel=0)], code=code, name=tabname(i), description='', type='buffer'); tabs = []; count = []
    for i in range(n):
        v = data[TAB * i:TAB * i + TAB]; v += bytes(-len(v) % 48); r = np.frombuffer(v, '>i4').reshape(-1, 4); t = len(v) // 12; count.append(4 * t); m = -(-len(r) // 128)
        tables = '\n'.join('const ivec4 MPG%d[%d] = ivec4[](\n%s);' % (j, len(r[128 * j:128 * j + 128]), rows(r[128 * j:128 * j + 128])) for j in range(m))
        pick = '\n'.join(('    return MPG%d[i%s];' if j == m - 1 else '    if (i < ' + str(128 * j + 128) + ') return MPG%d[i%s];') % (j, ' - %d' % (128 * j) if j else '') for j in range(m))
        tabs.append(tab(i, DATA % (name, '' if n == 1 else ' (%d of %d)' % (i + 1, n), len(v), tabname(n), tables, pick, t, no + i, t, t % 128, t // 128, no + i), [buf(i, 0)]))
    cols = min(range(1, c.slots + 1), key=lambda k: max(max(4, k * w / 4) / 16, (-(-c.slots // k) * h * 3 / 4 + 1) / 9)); grid = (cols, -(-c.slots // cols)); need = (max(128, cols * w // 4), max(28 if n else 0, grid[1] * h * 3 // 4 + 1))
    play, show = open(os.path.join(here, 'minimpeg2.glsl'), encoding='utf-8').read().split('// ── THE IMAGE TAB ──', 1)
    shape = '''const ivec2 MPG_SIZE = ivec2(%d, %d);
const ivec2 MPG_GRID = ivec2(%d, %d), MPG_SLOT = ivec2(%d, %d);   // the slots for finished pictures: how many across and down, a slot's texels
''' % (w, h, *grid, w // 4, h * 3 // 4)
    first = '''// ── MINI-MPEG 2, THE CLIP ── %s: %d pictures of %d x %d pixels, %s a second, in %.1f KB (%.0f times smaller than its pixels).
// Its data is in %s; written by mp4_to_minimpeg2.py. The player below is the same for every clip.
%sconst int MPG_COUNT = %d;                              // how many pictures
const float MPG_FPS = %s;
const float MPG_ID = %d.;                             // this clip's own number
const vec2 MPG_STEPS[5] = vec2[](%s);   // a level's strength (the brightness, the colours) in the kinds of pictures
const ivec4 MPG_WORDS = ivec4(%s);          // numbers in each data tab
const int MPG_KINDS = %d, MPG_WIDE = %d;                // where the kinds of pictures begin, bytes of a group's length
const float MPG_START = %d.;                           // where the pictures begin
''' % (name, F, w, h, num(c.fps).rstrip('.'), len(data) / 1000, F * w * h * 3 / len(data), ', '.join(tabname(i) for i in range(n)), shape, F, num(c.fps), no, ', '.join('vec2(%s, %s)' % tuple('%.7g' % x for x in v) for v in c.steps), ', '.join(map(str, (count + [0] * 4)[:4])), MANY, c.wide, start)
    play = play.replace('// (the data tabs)', '\n'.join('    if (%s) return (int(texelFetch(iChannel%d, ivec2((i >> 2) & 127, i >> 9), 0)[i & 3]) >> s) & 255;%s' % ('i < MPG_WORDS[%d]' % i, i, '  i -= MPG_WORDS[%d];' % i) for i in range(n))).replace('// (all here)', ' && '.join('texelFetch(iChannel%d, ivec2((MPG_WORDS[%d] >> 2) & 127, MPG_WORDS[%d] >> 9), 0).x == MPG_ID + %d.' % (i, i, i, i) for i in range(n)))
    tabs.append(tab(n, first + play, [buf(i, i) for i in range(n)] + [buf(n, 3)])); about = '%d pictures of %d x %d pixels in %.0f KB of ivec4, %.0f times smaller than their pixels' % (F, w, h, len(data) / 1000, F * w * h * 3 / len(data))
    colours = 'const vec3 MPG_MID = %s;                    // the clip\'s mean colour, its own brightness axis, its two colour axes\nconst vec3 MPG_LIGHT = %s, MPG_COL1 = %s, MPG_COL2 = %s;\n' % (f3(mid), f3(ax[0]), f3(ax[1]), f3(ax[2]))
    image = dict(inputs=[buf(n, 0)], outputs=[dict(id='4dfGRr', channel=0)], code='// ── MINI-MPEG 2 ── %s: %s.\n// The clip is in the code; %s plays it. Here it is only shown.\n%s%s' % (name, about, tabname(n), shape, colours) + show.split('\n', 1)[1], name='Image', description='', type='image')
    return {'ver': '0.1', 'info': {'id': '-1', 'date': '0', 'viewed': 0, 'name': 'Mini-MPEG 2 in GLSL: ' + name, 'username': '', 'likes': 0, 'published': 0, 'flags': 32,
            'description': 'A video clip kept in the code: ' + about + '. 8x8 and 4x4 cosine tiles, blocks that move by quarter pixels, pictures made from both sides, arithmetic codes.',
            'usePreview': 0, 'tags': ['mpeg', 'video', 'dct', 'arithmetic', 'compression'], 'hasliked': 0, 'parentid': '', 'parentname': ''}, 'renderpass': [image] + tabs}, need


if __name__ == '__main__':
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter); ap.add_argument('clip'); ap.add_argument('out')
    ap.add_argument('--size', type=int, default=256); ap.add_argument('--fps', type=float, default=15.); ap.add_argument('--start', type=float, default=0.); ap.add_argument('--seconds', type=float, default=8.); ap.add_argument('--kb', type=float, default=171.); ap.add_argument('--crop', default='0,0,1,1'); ap.add_argument('--name')
    o = ap.parse_args(); V = read(o.clip, o.size, o.fps, o.start, o.seconds, [float(x) for x in o.crop.split(',')]); n, h, w = V.shape[:3]
    print('%d pictures of %d x %d' % (n, w, h), flush=True); c, d, mid, ax, img = convert(V, min(o.kb * 1000, 3 * TAB), lambda t: print(t, flush=True)); c.fps = o.fps; name = o.name or os.path.splitext(os.path.basename(o.clip))[0].replace('_', ' ')
    j, need = shader(name, c, d, mid, ax); json.dump(j, open(o.out, 'w', encoding='utf-8'), indent=1, ensure_ascii=False); e = np.mean((img - V) ** 2, (1, 2, 3)); k = c.kinds / max(1, c.kinds.sum()) * 100
    print('%s: %.1f KB of data (%.0f : 1) in %d tab%s, %.0f KB of GLSL, %.1f dB against the clip; needs a canvas of %d x %d or more' % (o.out, len(d[0]) / 1000, V.size / len(d[0]), len(j['renderpass']) - 2, 's' * (len(j['renderpass']) > 3), sum(len(p['code']) for p in j['renderpass']) / 1000, 10 * np.log10(1 / e.mean()), *need))
    print('blocks: %.0f %% stay, %.0f %% go along, %.0f %% moved and corrected (%.0f %% in quarters), %.0f %% drawn new' % (k[0], k[1], k[2] + k[3], k[3], k[4]))
    if os.environ.get('MINIMPEG_CHECK'): np.savez(os.environ['MINIMPEG_CHECK'], img=(img * 255 + .5).astype(np.uint8), src=(V * 255 + .5).astype(np.uint8), fps=o.fps, slots=c.slots, **{'p%d' % i: np.stack([np.round(c.shown[f][i] * 1024 + 2048).astype(np.int16) for f in range(n)]) for i in range(3)})
