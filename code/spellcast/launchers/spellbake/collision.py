"""Collision for game engines: a model as a few closed convex hulls (convert.py writes them beside or into the model).

One hull for a simple prop, up to MAX_PARTS for one with room in it - a chair, a table, an arch. An engine tests convex
hulls quickly, and each is small enough for all of them (MAX_VERTICES; Unity allows a convex mesh 255 triangles).

How the parts are found:

- The model is filled into a grid of GRID cells along its longest side: the cells its surface passes, and those the
  outside cannot reach. A torn mesh, doubled points or loose pieces make no difference to that, and a million triangles
  hardly any. The grid stands as the model stands, turned about its upright axis if that fits it tighter.
- The grid is cut along its axes, each time where the hulls of the two sides save the most empty space over the hull of
  the whole (_cuts). Where no single cut saves any, a cut through the middle is tried with the next one after it: a
  ring needs two before its hole shows. Then the pieces that hardly gain by being apart are joined again (_joined).
- Each part is the hull of the model's own triangles, cut at those planes (_piece_points), so it lies on the surface
  rather than on the grid. The hull grows by the point farthest outside it, and stops at MAX_VERTICES (_hull).

Nothing is random: the same model gives the same parts, to the byte. It is worked out on the model at unit size, its
points rounded, welded and in an order of their own (_welded), so how large it is, where it stands and how its points
are split make no difference as long as its numbers are the same to a billionth of its size. A model stored anew in
single precision is not quite that: where two cuts or corners are as good, it may get the other. Known limits: a hole
much smaller than the model is closed; a model that leans over as it was made fits its parts less well (the cuts are
upright and level); a ball loses up to 3% of its width at the flat faces it gets. numpy only: the venv has no scipy,
which trimesh's own hulls need.
"""

from __future__ import annotations

import numpy as np

MAX_PARTS = 8
MAX_VERTICES = 64               # of a part, which has at most 2 n - 4 triangles then: 124
GRID = 96                       # steps along the model's longest side
CUT_PIECES = 16                 # pieces cut before they are joined again
WORTH = 0.02                    # of the whole hull's volume: what a cut must save, or two pieces apart
FLAT = 1e-4                     # of the model's size: a model thinner than this has no hull
ROUND = 2.0 ** 30               # steps along its longest side that its points are rounded to
SHEET = 0.002                   # ... and how thick a flat piece of a model that is not flat is made
CLOSE = 0.002                   # ... and how close to the surface a hull is good enough
SAMPLES = 4096                  # points a volume is measured with
SURFACE_SAMPLES = 1 << 26       # most points the surface is put into the grid by ...
SAMPLES_AT_ONCE = 1 << 21       # ... and how many at a time
POINTS_AT_ONCE = 1 << 16

Hull = tuple[np.ndarray, np.ndarray]        # (vertices (n, 3), triangles (m, 3) that face outwards)
Box = tuple[np.ndarray, np.ndarray]         # (low, high) along each axis, in steps of the grid; infinite where uncut
Piece = tuple[np.ndarray, np.ndarray, Box]  # (its cells, the step of the grid they start at, the cuts around it)


def _directions(count: int) -> np.ndarray:
    """The 26 directions of a cube's sides, edges and corners, and `count` spread evenly over the sphere."""
    cube = np.stack(np.meshgrid(*[(-1.0, 0.0, 1.0)] * 3, indexing="ij"), -1).reshape(-1, 3)
    cube = cube[np.abs(cube).sum(1) > 0]
    z = 1.0 - (2.0 * np.arange(count) + 1.0) / count
    turn = np.arange(count) * np.pi * (3.0 - 5.0 ** 0.5)
    ring = np.sqrt(1.0 - z * z)
    return np.concatenate([cube / np.linalg.norm(cube, axis=1)[:, None],
                           np.stack([ring * np.cos(turn), ring * np.sin(turn), z], -1)])


_DIRECTIONS = _directions(40)
# Points spread evenly over the unit cube (the R3 sequence): a volume is the share of them that lie in it.
_UNEVEN = 1.2207440846057596 ** -np.arange(1.0, 4.0)
_SPREAD = np.arange(1, SAMPLES + 1)[:, None] * _UNEVEN % 1.0


def convex_parts(positions: np.ndarray, faces: np.ndarray) -> list[Hull]:
    """The model as at most MAX_PARTS closed convex hulls, in its own coordinates; [] when it is too flat for one."""
    faces = np.asarray(faces, np.int64).reshape(-1, 3)
    points = np.asarray(positions, np.float64).reshape(-1, 3)
    used = np.zeros(len(points), bool)
    used[faces] = True
    points, faces = points[used], (np.cumsum(used) - 1)[faces]
    if not len(points) or not np.isfinite(points).all():
        return []
    low, size = points.min(0), float(np.ptp(points, axis=0).max())
    if size <= 0:
        return []
    points, faces = _welded((points - low) / size, faces)
    whole = _hull(points)
    if whole is None:
        return []
    turn = _upright_turn(whole[0])
    points = points @ turn.T
    origin = points.min(0)
    step = float(np.ptp(points, axis=0).max()) / GRID
    points = (points - origin) / step                   # from here on: in steps of the grid
    surface, inside = _filled(points[faces])
    worth = WORTH * _volume(whole)
    boxes = _cuts(surface | inside, worth / step ** 3)
    hulls = [_hull(_piece_points(points, faces, inside, box) * step, True) for box in boxes] if len(boxes) > 1 else []
    parts = _joined([hull for hull in hulls if hull is not None], worth)
    if len(parts) < 2:
        return [(whole[0] * size + low, whole[1])]
    return [((vertices + origin) @ turn * size + low, triangles) for vertices, triangles in parts]


def _welded(points: np.ndarray, faces: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """The model, at unit size, with its points rounded, each there once, and sorted: what moving or scaling it does to
    the last digits, and where its points are split, would else decide which of two equal corners a hull takes."""
    points = np.rint(points * ROUND) / ROUND
    order = np.lexsort(points.T)
    points = points[order]
    first = np.r_[True, (points[1:] != points[:-1]).any(1)]
    place = np.empty(len(points), np.int64)
    place[order] = np.cumsum(first) - 1
    return points[first], place[faces]


def _upright_turn(points: np.ndarray) -> np.ndarray:
    """The rotation about the upright axis (Y) that the model fits its box tightest in; none unless it gains by it."""
    flat = points[:, [0, 2]]
    angles = np.radians(np.arange(0, 180, 2))
    width = np.array([np.ptp(flat @ (np.cos(a), np.sin(a))) for a in angles])
    area = width[:45] * width[45:]
    best = int(area.argmin())
    angle = angles[best] if area[best] < 0.95 * area[0] else 0.0
    c, s = np.cos(angle), np.sin(angle)
    return np.array([[c, 0.0, s], [0.0, 1.0, 0.0], [-s, 0.0, c]])


# ---------------------------------------------------------------------- the grid


def _filled(triangles: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """(the grid's points next to the surface, those inside it): two boolean arrays. A point of the grid stands for the
    cell around it. Every point of a triangle has a sample less than half a cell away (0.44 steps apart at most, along
    its longest side and across), so a surface has no gap that a walk from cell to cell could come in by."""
    shape = np.floor(triangles.reshape(-1, 3).max(0) + 0.5001).astype(int) + 1
    surface = np.zeros(shape, bool)
    sides = np.linalg.norm(triangles[:, [1, 2, 0]] - triangles, axis=2)
    longest = sides.argmax(1)
    rows = np.arange(len(triangles))
    a, b, c = (triangles[rows, (longest + k) % 3] for k in range(3))
    length = sides[rows, longest]
    height = np.linalg.norm(np.cross(b - a, c - a), axis=1) / np.maximum(length, 1e-12)
    along, across = np.maximum(np.ceil(np.stack([length, height]) / 0.44), 1).astype(np.int64)
    total = ((along + 1) * (across + 1)).sum()
    if total > SURFACE_SAMPLES:                 # thousands of triangles as large as the model
        along, across = (np.maximum(n * (SURFACE_SAMPLES / total) ** 0.5, 1).astype(np.int64) for n in (along, across))
    ends = np.cumsum((along + 1) * (across + 1))
    first = 0
    while first < len(ends):
        before = ends[first - 1] if first else 0
        last = max(first + 1, int(np.searchsorted(ends, before + SAMPLES_AT_ONCE)))
        which = np.repeat(rows[first:last], np.diff(ends[first:last], prepend=before))
        at = np.arange(before, ends[last - 1]) - (ends - (along + 1) * (across + 1))[which]
        u, v = at % (along[which] + 1) / along[which], at // (along[which] + 1) / across[which]
        samples = a[which] + u[:, None] * (b - a)[which]
        samples += v[:, None] * (c[which] - samples)
        surface[tuple(np.floor(samples + 0.5001).astype(int).clip(0, shape - 1).T)] = True
        first = last
    return surface, ~surface & ~_outside(surface)


def _outside(surface: np.ndarray) -> np.ndarray:
    """What of the grid the outside reaches without passing a surface cell, moving along the axes."""
    free = np.pad(~surface, 1, constant_values=True)
    reached = np.zeros(free.shape, bool)
    reached[0] = True
    count = 0
    while count != (count := int(reached.sum())):
        for axis in range(3):
            walls, wave = np.moveaxis(free, axis, 0), np.moveaxis(reached, axis, 0)
            for order in (range(1, len(wave)), range(len(wave) - 2, -1, -1)):
                back = 1 if order.step > 0 else -1
                for layer in order:
                    wave[layer] |= wave[layer - back] & walls[layer]
    return reached[1:-1, 1:-1, 1:-1]


# ---------------------------------------------------------------------- where to cut


def _layers(cells: np.ndarray, axis: int) -> np.ndarray:
    """How far each layer of the piece along `axis` reaches in every direction (layers, directions). The two ends of
    each row of cells are enough for that."""
    rows = np.moveaxis(cells, axis, 0)
    layer, row = np.nonzero(rows.any(2))
    taken = rows[layer, row]
    ends = [taken.argmax(1), rows.shape[2] - 1 - taken[:, ::-1].argmax(1)]
    others = [a for a in range(3) if a != axis]
    base = np.outer(layer, _DIRECTIONS[:, axis]) + np.outer(row, _DIRECTIONS[:, others[0]])
    last = _DIRECTIONS[:, others[1]]
    reach = np.maximum(base + np.outer(ends[0], last), base + np.outer(ends[1], last))
    out = np.full((len(rows), len(_DIRECTIONS)), -np.inf)
    at = np.flatnonzero(np.r_[True, layer[1:] != layer[:-1]])
    out[layer[at]] = np.maximum.reduceat(reach, at)
    return out


def _best_cut(cells: np.ndarray) -> tuple[float, int, int]:
    """(the volume saved, axis, layer) of the piece's best cut: the hull of the whole less those of its two sides,
    which share the layer that is cut through."""
    span = np.array(cells.shape) - 1.0
    best = (0.0, 0, 0)
    if span.min() <= 0:
        return best
    samples = _SPREAD * span @ _DIRECTIONS.T - 1e-6
    for axis in range(3):
        reach = _layers(cells, axis)
        up = np.maximum.accumulate(reach)
        down = np.maximum.accumulate(reach[::-1])[::-1]
        within = samples[(samples <= up[-1]).all(1)]
        count = len(up)
        # The first layer up to which the piece holds each sample, and the last one it holds it from.
        since = np.max([np.searchsorted(up[:, k], within[:, k]) for k in range(up.shape[1])], axis=0, initial=0)
        until = np.min([np.searchsorted(-down[:, k], -within[:, k], "right") - 1 for k in range(up.shape[1])], axis=0,
                       initial=count)
        held = np.cumsum(np.bincount(since, minlength=count + 1))[:count] \
            + np.cumsum(np.bincount(np.maximum(until, 0), minlength=count + 1)[::-1])[::-1][:count]
        saved = len(within) - held[1:-1]
        if saved.size and saved.max() * span.prod() / SAMPLES > best[0]:
            best = (float(saved.max() * span.prod() / SAMPLES), axis, int(saved.argmax()) + 1)
    return best


def _halves(piece: Piece, axis: int, layer: int) -> tuple[Piece, Piece]:
    """The piece cut through a layer, which both have then."""
    cells, first, (low, high) = piece
    at = np.arange(3) == axis
    rows = np.moveaxis(cells, axis, 0)
    return (_tight(np.moveaxis(rows[:layer + 1], 0, axis), first, (low, np.where(at, first + layer, high))),
            _tight(np.moveaxis(rows[layer:], 0, axis), first + at * layer, (np.where(at, first + layer, low), high)))


def _tight(cells: np.ndarray, first: np.ndarray, box: Box) -> Piece:
    """The piece without the empty layers around its cells."""
    kept = []
    for axis in range(3):
        taken = np.flatnonzero(cells.any(tuple(a for a in range(3) if a != axis)))
        kept.append(slice(taken[0], taken[-1] + 1))
    return cells[tuple(kept)], first + [k.start for k in kept], box


def _cuts(cells: np.ndarray, worth: float) -> list[Box]:
    """The filled grid cut into up to CUT_PIECES boxes, each cut saving `worth` (steps^3)."""

    def cut(piece: Piece) -> tuple[float, int, int]:
        best = _best_cut(piece[0])
        if best[0] >= worth:
            return best
        for axis, count in enumerate(piece[0].shape):
            if count > 4:
                saved = sum(_best_cut(half[0])[0] for half in _halves(piece, axis, count // 2)) / 2
                if saved > best[0]:
                    best = (saved, axis, count // 2)
        return best

    pieces = [_tight(cells, np.zeros(3, int), (np.full(3, -np.inf), np.full(3, np.inf)))]
    cuts = [cut(pieces[0])]
    while len(pieces) < CUT_PIECES:
        at = max(range(len(pieces)), key=lambda k: cuts[k][0])
        saved, axis, layer = cuts[at]
        if saved < worth / 2 or not saved:
            break
        pieces[at:at + 1] = _halves(pieces[at], axis, layer)
        cuts[at:at + 1] = [cut(piece) for piece in pieces[at:at + 2]]
    return [box for _, _, box in pieces]


# ---------------------------------------------------------------------- the hulls


def _piece_points(points: np.ndarray, faces: np.ndarray, inside: np.ndarray, box: Box) -> np.ndarray:
    """The corners of the model's triangles cut to the box, and the grid's points inside the model there: where three
    cuts meet inside it, no triangle is."""
    low, high = box
    within, near = np.ones(len(points), bool), np.ones(len(faces), bool)
    for side, ats in ((np.greater_equal, low), (np.less_equal, high)):
        for axis in np.flatnonzero(np.isfinite(ats)):
            kept = side(points[:, axis], ats[axis])
            within &= kept
            corners = kept[faces]
            near &= corners[:, 0] | corners[:, 1] | corners[:, 2]
    corners = within[faces]
    triangles = points[faces[near & ~(corners[:, 0] & corners[:, 1] & corners[:, 2])]]
    for axis in range(3):
        triangles = _clipped(triangles, axis, low[axis], 1.0)
        triangles = _clipped(triangles, axis, high[axis], -1.0)
    first = np.maximum(low, 0).astype(int)
    cells = inside[tuple(slice(a, b + 1) for a, b in zip(first, np.minimum(high, inside.shape).astype(int)))]
    layer, row = np.nonzero(cells.any(2))       # the two ends of each row of cells are enough
    taken = cells[layer, row]
    ends = [np.stack([layer, row, column], 1) + first for column in
            (taken.argmax(1), cells.shape[2] - 1 - taken[:, ::-1].argmax(1))] if len(layer) else []
    return np.concatenate([points[within], triangles.reshape(-1, 3), *ends])


def _joined(hulls: list[Hull], worth: float) -> list[Hull]:
    """The hulls joined two by two, those first that take in the least empty space by it, until at most MAX_PARTS are
    left and each is worth being apart."""
    parts = dict(enumerate((hull, _volume(hull)) for hull in hulls))

    def join(a: int, b: int) -> tuple[float, Hull, float]:
        hull = _hull(np.concatenate([parts[a][0][0], parts[b][0][0]]))
        volume = _volume(hull)
        return volume - parts[a][1] - parts[b][1], hull, volume

    joins = {(a, b): join(a, b) for b in parts for a in range(b)}
    while joins:
        a, b = min(joins, key=lambda pair: joins[pair][0])
        lost, hull, volume = joins[a, b]
        if lost >= worth and len(parts) <= MAX_PARTS:
            break
        parts[a] = (hull, volume)
        del parts[b]
        joins = {pair: value for pair, value in joins.items() if a not in pair and b not in pair}
        joins |= {(min(a, k), max(a, k)): join(a, k) for k in parts if k != a}
    return [hull for hull, _ in parts.values()]


def _clipped(triangles: np.ndarray, axis: int, at: float, side: float) -> np.ndarray:
    """The triangles (n, 3, 3) cut at a plane across `axis`: what lies above it (side 1) or below it (-1)."""
    if not np.isfinite(at):
        return triangles
    height = (triangles[..., axis] - at) * side
    kept = (height >= 0).sum(1)
    out = [triangles[kept == 3]]
    for count in (1, 2):
        some, tall = triangles[kept == count], height[kept == count]
        rows = np.arange(len(some))
        lone = ((tall >= 0) == (count == 1)).argmax(1)          # the corner alone on its side
        a, b, c = (some[rows, (lone + k) % 3] for k in range(3))
        ta, tb, tc = (tall[rows, (lone + k) % 3] for k in range(3))
        ab, ac = (a + (ta / (ta - t))[:, None] * (p - a) for p, t in ((b, tb), (c, tc)))
        ab[:, axis] = ac[:, axis] = at
        out += [np.stack([a, ab, ac], 1)] if count == 1 else [np.stack([ab, b, c], 1), np.stack([ab, c, ac], 1)]
    return np.concatenate(out)


# Nearly along the axes, but no side of a model lies square to them: the farthest point that way is a corner.
_SKEW = np.array([[1.0, 0.0137, 0.0071], [0.0113, 1.0, 0.0173], [0.0061, 0.0193, 1.0]])


def _hull(points: np.ndarray, piece: bool = False) -> Hull | None:
    """The convex hull of the points in at most MAX_VERTICES of them: the farthest outside it goes in next, until none
    is farther off than CLOSE (of a thin hull: a share of its thickness). None when they are all in one plane; a
    `piece` of a model that is not is given a thickness then. The points are a model's at unit size."""
    points = _outermost(points)
    corners = _simplex(points)
    if corners is None:
        if not piece or not len(points):
            return None
        points = np.concatenate([points + side for side in np.eye(3) * SHEET / 2] +
                                [points - side for side in np.eye(3) * SHEET / 2])
        corners = _simplex(points)
    # Every point a hair off its place: no more than three lie in one plane then, which keeps the triangles simple.
    # (moved, far, face: the points still outside the hull, how far, and of which triangle)
    moved = points + (np.arange(len(points))[:, None] * _UNEVEN % 1.0 - 0.5) * 1e-9
    vertices, chosen = moved[corners], points[corners]
    faces = np.array([(0, 1, 2), (0, 2, 3), (0, 3, 1), (1, 3, 2)])
    if np.linalg.det(vertices[1:] - vertices[0]) > 0:
        faces = faces[:, ::-1]
    normals, offsets = _planes(vertices, faces)
    face, far = _farthest(normals, offsets, moved)
    close = CLOSE
    while len(vertices) < MAX_VERTICES:
        outside = far > 0
        if outside.sum() < 0.8 * len(points):
            points, moved, face, far = points[outside], moved[outside], face[outside], far[outside]
        if len(points) and far.max() <= close:
            thickness = float((offsets[:, None] - normals @ vertices.T).max(1).min())
            close = min(CLOSE, thickness / 50)
        if not len(points) or far.max() <= close:
            break
        # (a little slanted: of a side's many points, all as far off, a corner is the farthest then)
        at = (points @ (normals[face[far.argmax()]] + _SKEW[0] * close / 100)).argmax()
        seen = normals @ moved[at] - offsets > 0
        edges = np.concatenate([faces[seen][:, [k, (k + 1) % 3]] for k in range(3)]).tolist()
        back = {(b, a) for a, b in edges}
        new = np.array([(a, b, len(vertices)) for a, b in edges if (a, b) not in back])
        vertices, chosen = np.vstack([vertices, moved[at]]), np.vstack([chosen, points[at]])
        planes = _planes(vertices, new)
        number = np.cumsum(~seen) - 1
        faces = np.concatenate([faces[~seen], new])
        normals, offsets = (np.concatenate([old[~seen], made]) for old, made in zip((normals, offsets), planes))
        loose = np.flatnonzero(seen[face])
        face = number[face]
        face[loose], far[loose] = _farthest(*planes, moved[loose])
        face[loose] += number[-1] + 1
        under = loose[far[loose] <= 0]          # (such a point may still be outside a triangle that stayed)
        face[under], far[under] = _farthest(normals, offsets, moved[under])
    used, faces = np.unique(faces, return_inverse=True)
    return chosen[used], faces.reshape(-1, 3)


def _farthest(normals: np.ndarray, offsets: np.ndarray, points: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """(which plane each point is farthest outside of, how far)."""
    away = normals @ points.T - offsets[:, None]
    face = away.argmax(0)
    return face, away[face, np.arange(len(points))]


def _outermost(points: np.ndarray) -> np.ndarray:
    """Many points without most of those inside their hull (inside the hull of the farthest ones in each direction), and
    one of those that lie closer together than CLOSE / 2."""
    if len(points) <= 4096:
        return points
    ends = points[np.unique([(points @ direction).argmax() for direction in _DIRECTIONS])]
    hull = _hull(ends)
    if hull is None:
        return points
    normals, offsets = _planes(*hull)
    out = [part[(normals @ part.T - offsets[:, None]).max(0) > 0]
           for part in (points[k:k + POINTS_AT_ONCE] for k in range(0, len(points), POINTS_AT_ONCE))]
    points = np.concatenate(out)
    cells = np.floor((points - points.min(0)) * 4 / CLOSE).astype(np.int64) if len(points) else points.astype(np.int64)
    return np.concatenate([ends, points[np.unique(cells @ (1, 1 << 21, 1 << 42), return_index=True)[1]]])


def _simplex(points: np.ndarray) -> np.ndarray | None:
    """The places of four of the points far apart, or None when all are (nearly) in one plane."""
    if not len(points):
        return None
    slanted = points @ _SKEW.T
    ends = np.r_[slanted.argmax(0), slanted.argmin(0)]
    apart = np.linalg.norm(points[ends][:, None] - points[ends], axis=2)
    first, second = ends[list(np.unravel_index(apart.argmax(), apart.shape))]
    a, b = points[first], points[second]
    if apart.max() <= FLAT:
        return None
    line = (b - a) / apart.max()
    off = points - a
    away = np.linalg.norm(off - np.outer(off @ line, line), axis=1)
    third = (away + slanted[:, 0] * 1e-5).argmax()      # (a corner of those as far off)
    if away.max() <= FLAT:
        return None
    normal = np.cross(line, off[third])
    normal /= np.linalg.norm(normal)
    height = off @ normal
    if height.max() < -height.min():
        height = -height
    return np.array([first, second, third, (height + slanted[:, 0] * 1e-5).argmax()]) if np.ptp(height) > FLAT else None


def _planes(vertices: np.ndarray, faces: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    a, b, c = (vertices[faces[:, k]] for k in range(3))
    normals = np.cross(b - a, c - a)
    normals /= np.maximum(np.linalg.norm(normals, axis=1), 1e-300)[:, None]
    return normals, (normals * a).sum(1)


def _volume(hull: Hull) -> float:
    a, b, c = (hull[0][hull[1][:, k]] - hull[0][0] for k in range(3))
    return float((a * np.cross(b, c)).sum()) / 6
