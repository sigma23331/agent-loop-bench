"""Extract only selected original numeric HDF5 groups from the public SciCode file."""
import hashlib
import io
import json
from pathlib import Path
import re
import sys

import h5py
import requests

TOTAL = 1049345865
BLOCK = 1024 * 1024
BUDGET = 128 * 1024 * 1024
URL = ('https://drive.usercontent.google.com/download'
       '?id=17G_k65N_6yFFZ2O-jQH00Lh6iaw3z-AW&export=download&confirm=t')


class RangeFile(io.RawIOBase):
    def __init__(self):
        self.position = 0
        self.session = requests.Session()
        self.blocks = {}
        self.evidence = {}
        self.total_received = 0

    def seekable(self):
        return True

    def readable(self):
        return True

    def seek(self, offset, whence=0):
        bases = (0, self.position, TOTAL)
        self.position = bases[whence] + offset
        if self.position < 0:
            raise ValueError('negative HDF5 seek')
        return self.position

    def tell(self):
        return self.position

    def chunk(self, start):
        if start not in self.blocks:
            end = min(TOTAL, start + BLOCK) - 1
            if self.total_received + end - start + 1 > BUDGET:
                raise OSError('SciCode range budget reached')
            headers = {'Range': f'bytes={start}-{end}', 'Accept-Encoding': 'identity'}
            with self.session.get(URL + f'&source_range={start}', headers=headers, timeout=25, stream=True) as response:
                actual = response.headers.get('Content-Range', '')
                if response.status_code != 206 or actual != f'bytes {start}-{end}/{TOTAL}':
                    raise OSError(f'Unverified upstream range at {start}: status {response.status_code}, range {actual}')
                content = response.content
            if len(content) != end - start + 1:
                raise OSError(f'Incomplete SciCode range at {start}')
            self.total_received += len(content)
            self.blocks[start] = content
            self.evidence[start] = {'offset': start, 'end_inclusive': end,
                                    'sha256': hashlib.sha256(content).hexdigest()}
        return self.blocks[start]

    def readinto(self, output):
        initial = self.position
        stop = min(TOTAL, self.position + len(output))
        while self.position < stop:
            block_begin = self.position // BLOCK * BLOCK
            block = self.chunk(block_begin)
            block_offset = self.position - block_begin
            size = min(len(block) - block_offset, stop - self.position)
            written = self.position - initial
            output[written:written + size] = block[block_offset:block_offset + size]
            self.position += size
        return self.position - initial


def main():
    csv = Path(sys.argv[1]).read_text().splitlines()
    root = Path(sys.argv[2]); root.mkdir(exist_ok=True)
    data = {str(item['problem_id']): item for line in Path(sys.argv[3]).read_text().splitlines()
            if (item := json.loads(line))}
    with RangeFile() as contents:
        with h5py.File(contents, 'r') as original:
            for line in csv:
                identifier = line.split('\t', 1)[0]
                row = data[identifier]
                target = root / f'{identifier}.h5'
                with h5py.File(target, 'w') as output:
                    for step in row['sub_steps']:
                        label = step['step_number']
                        assert re.fullmatch(r'\d+\.\d+', label)
                        assert len(original[label]) == len(step['test_cases'])
                        original.copy(label, output)
                print('copied', identifier, target.stat().st_size, flush=True)
        evidence = {'source': URL, 'total_official_file_bytes': TOTAL, 'downloaded_bytes': contents.total_received,
                    'full_file_sha256_verified': False, 'byte_ranges': list(contents.evidence.values())}
        (root / 'ranges.json').write_text(json.dumps(evidence, indent=2) + '\n')


if __name__ == '__main__':
    main()
