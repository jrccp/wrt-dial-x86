#!/usr/bin/env python3
"""Extract the actual final SquashFS partition for artifact checks, not root.orig."""
import gzip, pathlib, struct, sys

image, out = map(pathlib.Path, sys.argv[1:])
with gzip.open(image, 'rb') as src:
    hdr = src.read(1024 * 1024)
    assert hdr[512:520] == b'EFI PART', 'missing GPT'
    entry_lba, count, size = struct.unpack_from('<QII', hdr, 512+72)
    assert count >= 2 and size >= 128
    start, end = struct.unpack_from('<QQ', hdr, entry_lba*512+size+32)
    assert end >= start > 0
    src.seek(start*512)
    sb = src.read(96)
    assert sb[:4] == b'hsqs', 'actual partition is not SquashFS'
    used = struct.unpack_from('<Q', sb, 40)[0]
    assert 96 < used <= (end-start+1)*512
    src.seek(start*512)
    with out.open('wb') as dst:
        remaining = used
        while remaining:
            data = src.read(min(remaining, 1024*1024))
            assert data, 'truncated SquashFS'
            dst.write(data)
            remaining -= len(data)
print(f'Final GPT partition 2: {start}..{end}; SquashFS bytes={used}')
