"""Read a volume file of an old Shamela library without loading it into memory.

Powered by `fastjet.FastVolumeReader`: scans page headers in 8 MB chunks via
strided `memoryview` slices (~0.25 s per 640 MB in ~8 MB RAM, vs ~27 s with
construct), caches the page map alongside the volume, and parses individual
`b<bkid>` / `t<bkid>` tables on demand with zero third-party dependencies.
"""

import fastjet

SYSTEM_TABLE_FLAGS = fastjet.SYSTEM_TABLE_FLAGS


class VolumeReader(fastjet.FastVolumeReader):
    """Drop-in fast, page-on-demand reader for multi-hundred-MB shelf volumes."""

    def __init__(self, path, cache_path=None):
        super().__init__(path, cache_path=cache_path, decode_cp1256=False)
