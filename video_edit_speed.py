"""A linear-in-playback-time speed ramp anchored to the original source cut."""
from dataclasses import dataclass
from math import sqrt


@dataclass(frozen=True)
class Speed:
    start: int
    end: int
    first: int
    last: int

    def __post_init__(self):
        if any(type(rate) is not int or not 25 <= rate <= 400 for rate in (self.start, self.end)):
            raise ValueError('Nhập tốc độ đầu và cuối bằng số nguyên 25–400%.')
        if type(self.first) is not int or type(self.last) is not int or not 0 <= self.first < self.last <= 2**31-1:
            raise ValueError('Mốc nguồn của đường tốc độ không hợp lệ.')

    @property
    def span(self):
        return (self.last - self.first) * 200 / (self.start + self.end)

    def rate(self, source):
        fraction = min(1, max(0, (source - self.first) / (self.last - self.first)))
        return sqrt(self.start**2 + (self.end**2 - self.start**2) * fraction) / 100

    def clock(self, source):
        # Distance = time × mean speed. Keep the endpoint rates when extending a trim.
        if source > self.last:
            return self.span + (source - self.last) * 100 / self.end
        return 2 * (source - self.first) / (self.start / 100 + self.rate(source))

    def source(self, clock):
        if clock > self.span:
            return self.last + (clock - self.span) * self.end / 100
        return self.first + clock * (self.start + (self.end-self.start)*max(0, clock)/(2*self.span)) / 100

    def pts_expression(self, cut):
        """FFmpeg source PTS → local playback PTS, including extended trims."""
        if self.start == self.end:
            return f'PTS*100/{self.start}'
        x = f'(PTS*TB*1000+{cut}-{self.first})'
        length = self.last - self.first
        rate = f'sqrt({self.start**2}+({self.end**2-self.start**2})*clip({x}/{length},0,1))'
        elapsed = (f'if(gt({x},{length}),{self.span}+({x}-{length})*100/{self.end},'
                   f'200*{x}/({self.start}+{rate}))')
        return f'({elapsed}-({self.clock(cut)}))/(1000*TB)'

    def source_expression(self, cut, elapsed):
        """FFmpeg local playback milliseconds → source milliseconds for keyframes."""
        t = f'(({elapsed})+({self.clock(cut)}))'
        return (f'if(gt({t},{self.span}),{self.last}+({t}-{self.span})*{self.end}/100,'
                f'{self.first}+{t}*({self.start}+({self.end-self.start})*max(0,{t})/{2*self.span})/100)')
