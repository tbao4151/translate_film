"""Linear X, Y and opacity curves in source milliseconds."""
from dataclasses import dataclass


@dataclass(frozen=True)
class Keyframe:
    time: int
    x: int
    y: int
    opacity: int

    def __post_init__(self):
        if type(self.time) is not int or self.time < 0 or any(
                type(v) is not int or not 0 <= v <= 100 for v in self.values):
            raise ValueError('Keyframe cần mốc không âm và X, Y, độ hiện từ 0 đến 100%.')

    @property
    def values(self):
        return self.x, self.y, self.opacity


def interpolate(start, end, time):
    if start.time >= end.time:
        raise ValueError('Các keyframe phải có mốc tăng dần.')
    fraction = min(1, max(0, (time - start.time) / (end.time - start.time)))
    return tuple(a + (b - a) * fraction for a, b in zip(start.values, end.values))


def pose_at(keys, time):
    for left, right in zip(keys, keys[1:]):
        if time <= right.time:
            return interpolate(left, right, time)
    return keys[-1].values


def expression(keys, attr, clock):
    """Sum clamped linear changes, including the held values outside the curve."""
    parts = [str(getattr(keys[0], attr))]
    for left, right in zip(keys, keys[1:]):
        delta = getattr(right, attr) - getattr(left, attr)
        if delta:
            parts.append(f'({delta})*clip((({clock})-{left.time})/{right.time-left.time},0,1)')
    return '+'.join(parts)
