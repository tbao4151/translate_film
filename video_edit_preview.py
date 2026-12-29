"""Local video-only preview for the basic timeline editor."""
from fractions import Fraction
from PIL import Image

from video_edit_effects import filters
from video_edit_project import VIDEO_FORMATS


class PreviewDecoder:
    """Used by one worker so nearby playback positions can reuse a decoder."""

    def __init__(self):
        self.source = self.file = self.container = None
        self.frame = self.next_frame = None
        self.position = -1

    def close(self):
        try:
            if self.container is not None:
                self.container.close()
        finally:
            if self.file is not None:
                self.file.close()
            self.__init__()

    def read(self, source, position_ms, width, height, effect='none', strength=100, timed=None, *, layer=False):
        import av

        try:
            if self.source != source:
                self.close()
                self.file = source.open('rb')
                self.container = av.open(self.file, mode='r', options={
                    'format_whitelist': VIDEO_FORMATS, 'protocol_whitelist': 'file',
                })
                self.stream = self.container.streams.video[0]
                self.stream.thread_count = 2
                self.source = source
            position = Fraction(position_ms, 1000)
            base = self.stream.time_base
            origin = self.stream.start_time or 0
            target = origin + int(position / base)
            if not 0 <= position_ms - self.position <= 700 or self.position == -1:
                self.container.seek(target, stream=self.stream, backward=True)
                self.frames = iter(self.container.decode(self.stream))
                self.frame = self.next_frame = None
            if self.next_frame is None:
                self.next_frame = next(self.frames, None)
            while self.next_frame is not None and (self.next_frame.pts is None or self.next_frame.pts <= target):
                self.frame, self.next_frame = self.next_frame, next(self.frames, None)
            chosen = self.frame or self.next_frame
            if chosen is None:
                raise ValueError('Không giải mã được khung hình ở mốc này.')
            self.position = position_ms
            ratio = self.stream.sample_aspect_ratio or 1
            display_width = float(ratio * chosen.width)
            scale = min(width / display_width, height / chosen.height)
            rotation = getattr(chosen, 'rotation', 0)
            turns = (rotation // 90) % 4 if rotation % 90 == 0 else 0
            if turns % 2:
                scale = min(height / display_width, width / chosen.height)
            w, h = max(1, round(display_width * scale)), max(1, round(chosen.height * scale))
            chain = filters(effect, strength)
            if timed is not None:
                chain += filters(*timed)
            if layer and any(component.is_alpha for component in chosen.format.components):
                pixels = chosen.reformat(width=w, height=h, format='rgba').to_ndarray()
                if turns:
                    import numpy as np
                    pixels = np.rot90(pixels, turns)
                return _image_effects(Image.fromarray(pixels), chain)
            frame = chosen.reformat(width=w, height=h, format='yuv420p' if chain and w % 2 == h % 2 == 0 else 'rgb24')
            if chain:
                key = (chain, w, h, frame.format.name, frame.time_base)
                if key != getattr(self, '_effect_key', None):
                    graph = av.filter.Graph()
                    graph.threads = 1
                    graph.link_nodes(graph.add_buffer(template=frame),
                                     *(graph.add(name, args) for name, args in chain),
                                     graph.add('buffersink'))
                    graph.configure()
                    self._effect_graph, self._effect_key = graph, key
                self._effect_graph.push(frame)
                frame = self._effect_graph.pull()
            pixels = frame.to_ndarray(format='rgb24')
            if turns:
                import numpy as np

                pixels = np.rot90(pixels, turns)
            if layer:
                return Image.fromarray(pixels).convert('RGBA')
            h, w = pixels.shape[:2]
            return f'P6\n{w} {h}\n255\n'.encode('ascii') + pixels.tobytes()
        except Exception:
            self.close()
            raise


def _image_effects(image, chain):
    if not chain:
        return image
    import av
    frame = av.VideoFrame.from_image(image.convert('RGB'))
    frame.time_base, frame.pts = Fraction(1, 30), 0
    graph = av.filter.Graph()
    graph.threads = 1
    graph.link_nodes(graph.add_buffer(template=frame),
                     *(graph.add(name, args) for name, args in chain), graph.add('buffersink'))
    graph.configure()
    graph.push(frame)
    result = graph.pull().to_image()
    if 'A' in image.getbands():
        result.putalpha(image.getchannel('A'))
    return result


class ScenePreview:
    """One decoder per active clip, including both sides of a transition."""

    def __init__(self):
        self.decoders = {}
        self._stills = {}

    def close(self):
        for decoder in self.decoders.values():
            decoder.close()
        self.decoders.clear()
        self._stills.clear()

    def _still(self, path, size, chain):
        info = path.stat()
        key = (path, info.st_ino, info.st_size, info.st_mtime_ns, size, chain)
        image = self._stills.pop(key, None)
        if image is None:
            with Image.open(path, formats=('PNG', 'JPEG')) as source:
                if source.width * source.height > 32_000_000:
                    raise ValueError('Ảnh quá lớn.')
                factor = min(size[0] / source.width, size[1] / source.height)
                image = source.convert('RGBA').resize(tuple(max(1, round(n * factor)) for n in source.size))
            image = _image_effects(image, chain)
        # Cache only resized RGBA pixels, at most eight entries and 12 MiB per editor.
        self._stills[key] = image
        while (len(self._stills) > 8 or
               sum(im.width * im.height * 4 for im in self._stills.values()) > 12 * 1024**2):
            del self._stills[next(iter(self._stills))]
        return image

    def read(self, layers, width, height, timed, composite, caption=''):
        if not composite and len(layers) == 1:
            if any(key != 0 for key in self.decoders) or self._stills:
                self.close()
            clip, media, position = layers[0]
            if 0 not in self.decoders:
                self.decoders[0] = PreviewDecoder()
            return self.decoders[0].read(media.path, position, width, height,
                                         clip.effect, clip.effect_strength, timed)
        unit = max(1, min(width // 16, height // 9))
        width, height = unit * 16, unit * 9
        canvas = Image.new('RGB', (width, height))
        active = {c.id for c, media, _ in layers if not media.image}
        for key in set(self.decoders) - active:
            self.decoders.pop(key).close()
        for c, media, position in layers:
            size = max(1, round(width * c.scale / 100)), max(1, round(height * c.scale / 100))
            if media.image:
                image = self._still(media.path, size, filters(c.effect, c.effect_strength))
            else:
                if c.id not in self.decoders:
                    self.decoders[c.id] = PreviewDecoder()
                image = self.decoders[c.id].read(media.path, position, *size, c.effect, c.effect_strength, layer=True)
            x = round(width * c.x / 100 - image.width / 2)
            y = round(height * c.y / 100 - image.height / 2)
            alpha = image.getchannel('A').point(lambda a: a * c.opacity / 100)
            elapsed = c.elapsed_at(position)
            if 0 <= elapsed < c.overlap_ms:
                incoming = Image.new('RGB', canvas.size)
                incoming.paste(image, (x, y), alpha)
                fraction = elapsed / c.overlap_ms
                if c.transition == 'fade':
                    canvas = Image.blend(canvas, incoming, fraction)
                else:
                    box = (round(width * (1 - fraction)), 0, width, height)
                    canvas.paste(incoming.crop(box), box)
            else:
                canvas.paste(image, (x, y), alpha)
        if timed:
            canvas = _image_effects(canvas, filters(*timed))
        if caption:
            from video_edit_captions import subtitle_strip
            strip = subtitle_strip(caption).resize((width, round(height * .3)), Image.Resampling.LANCZOS)
            canvas.paste(strip, (0, height - strip.height), strip)
        return f'P6\n{width} {height}\n255\n'.encode('ascii') + canvas.tobytes()
