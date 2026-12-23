"""Read single blocks of the cloud-optimised GeoTIFF files of ESA WorldCover, without GDAL.

Only what those files use: little-endian TIFF, square blocks, DEFLATE, 8 or 16 bits, all the headers at the start
of the file, then the overviews from small to large.
"""
import struct
import zlib

import numpy as np

FORMATS = {3: "H", 4: "I", 12: "d"}
WIDTH, BITS, COMPRESSION, BANDS, PLANAR, PREDICTOR, BLOCK, OFFSETS, SIZES = 256, 258, 259, 277, 284, 317, 322, 324, 325


def directories(head):
    """The tags of each image in the file, full size first."""
    if head[:4] != b"II*\0":
        raise ValueError("not a little-endian TIFF")
    at = struct.unpack_from("<I", head, 4)[0]
    while at:
        count = struct.unpack_from("<H", head, at)[0]
        tags = {}
        for entry in range(at + 2, at + 2 + 12 * count, 12):
            tag, kind, n = struct.unpack_from("<HHI", head, entry)
            if kind not in FORMATS:
                continue
            layout = f"<{n}{FORMATS[kind]}"
            inline = struct.calcsize(layout) <= 4
            tags[tag] = struct.unpack_from(layout, head, entry + 8 if inline else struct.unpack_from("<I", head, entry + 8)[0])
        yield tags
        at = struct.unpack_from("<I", head, at + 2 + 12 * count)[0]


class Cog:
    def __init__(self, head):
        """head: the first bytes of the file, enough to hold every directory."""
        try:
            images = list(directories(head))
        except struct.error as e:
            raise ValueError("the headers do not fit in the bytes given") from e
        first = images[0]
        self.block, self.bands = first[BLOCK][0], first.get(BANDS, (1,))[0]
        self.predictor = first.get(PREDICTOR, (1,))[0]
        self.dtype = {8: np.dtype("u1"), 16: np.dtype("<u2")}.get(first[BITS][0])
        if first[COMPRESSION][0] not in (8, 32946) or self.predictor not in (1, 2) or self.dtype is None \
                or first.get(PLANAR, (1,))[0] != 1:
            raise ValueError("a kind of TIFF this script does not read")
        self.widths = [i[WIDTH][0] for i in images]
        self.blocks = [(i[OFFSETS], i[SIZES]) for i in images]

    def level(self, width):
        """The smallest overview at least this wide, 0 being the full size."""
        return max((i for i, w in enumerate(self.widths) if w >= width), default=0)

    def position(self, level, column, row):
        """(offset, size) of a block in the file. Size 0: nothing there."""
        across = -(-self.widths[level] // self.block)
        offsets, sizes = self.blocks[level]
        return offsets[row * across + column], sizes[row * across + column]

    def decode(self, data):
        pixels = np.frombuffer(zlib.decompress(data), self.dtype).reshape(self.block, self.block, self.bands)
        return np.cumsum(pixels, axis=1, dtype=self.dtype) if self.predictor == 2 else pixels
