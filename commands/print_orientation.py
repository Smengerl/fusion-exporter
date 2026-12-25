"""Turn an exported binary STL so that a chosen face lies on the print bed.

Pure Python without adsk, so it can be checked outside Fusion:  python3 commands/print_orientation.py
"""
import math
import struct
from pathlib import Path


def _rotation_to_down(normal):
    """3x3 matrix (rows) that turns the unit vector `normal` onto -Z."""
    x, y, z = normal
    length = math.sqrt(x * x + y * y + z * z)
    x, y, z = x / length, y / length, z / length
    c = -z  # cosine of the angle between normal and -Z
    if c < -0.999999:  # normal points straight up: half turn about X
        return ((1, 0, 0), (0, -1, 0), (0, 0, -1))
    # Rodrigues for a -> b with v = a x b = (-y, x, 0)
    k = 1 / (1 + c)
    vx, vy = -y, x
    return ((1 - vy * vy * k, vx * vy * k, vy),
            (vx * vy * k, 1 - vx * vx * k, -vx),
            (-vy, vx, 1 - (vx * vx + vy * vy) * k))


def orient_stl(source: Path, target: Path, normal) -> None:
    """Write `source` to `target`, rotated so the face with outward `normal` is down, standing at Z=0, centred in X/Y."""
    data = Path(source).read_bytes()
    count = struct.unpack_from('<I', data, 80)[0] if len(data) >= 84 else -1
    if len(data) != 84 + 50 * count:
        raise ValueError(f'Not a binary STL: {source}')
    matrix = _rotation_to_down(normal)

    def turn(v):
        return [row[0] * v[0] + row[1] * v[1] + row[2] * v[2] for row in matrix]

    triangles = []
    for i in range(count):
        values = struct.unpack_from('<12f', data, 84 + 50 * i)
        triangles.append([turn(values[k:k + 3]) for k in (0, 3, 6, 9)])  # facet normal + 3 corners

    corners = [p for t in triangles for p in t[1:]]
    low = [min(p[a] for p in corners) for a in range(3)]
    high = [max(p[a] for p in corners) for a in range(3)]
    shift = ((low[0] + high[0]) / 2, (low[1] + high[1]) / 2, low[2])

    out = bytearray(data[:80]) + struct.pack('<I', count)
    for n, *points in triangles:
        moved = [p[a] - shift[a] for p in points for a in range(3)]
        out += struct.pack('<12fH', *n, *moved, 0)
    Path(target).write_bytes(out)


def _self_check() -> None:
    import tempfile
    tri = struct.pack('<12fH', 0, 0, 1, 0, 0, 0, 1, 0, 0, 0, 1, 0, 0)
    with tempfile.TemporaryDirectory() as tmp:
        src, dst = Path(tmp) / 'a.stl', Path(tmp) / 'b.stl'
        src.write_bytes(bytes(80) + struct.pack('<I', 1) + tri)
        for normal in ((0, 0, 1), (0, 0, -1), (1, 0, 0), (0, 0.866, -0.5), (1, 2, 3)):
            orient_stl(src, dst, normal)
            values = struct.unpack_from('<12f', dst.read_bytes(), 84)
            length = math.sqrt(sum(c * c for c in normal))
            turned = [sum(r * c / length for r, c in zip(row, normal)) for row in _rotation_to_down(normal)]
            assert all(abs(a - b) < 1e-5 for a, b in zip(turned, (0, 0, -1))), (normal, turned)
            assert abs(min(values[5], values[8], values[11])) < 1e-6, values
    print('ok')


if __name__ == '__main__':
    _self_check()
