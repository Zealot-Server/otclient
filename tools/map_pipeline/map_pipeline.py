#!/usr/bin/env python3
"""Export and validate a versioned OTMM from an OTBM using a configured RME."""
import argparse
import hashlib
import json
import os
import shutil
import struct
import subprocess
import tempfile
import zlib
from pathlib import Path


def digest(path):
    value = hashlib.sha256()
    with path.open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            value.update(chunk)
    return value.hexdigest()


def validate_otmm(path):
    data = path.read_bytes()
    if len(data) < 27 or data[:4] != b'OTMM':
        raise ValueError('invalid OTMM signature or truncated header')
    offset, version = struct.unpack_from('<HH', data, 4)
    if version != 1 or offset < 14 or offset > len(data) - 5:
        raise ValueError('invalid OTMM version or data offset')
    count = 0
    positions = set()
    while True:
        if offset + 5 > len(data):
            raise ValueError('missing OTMM terminator')
        x, y, floor = struct.unpack_from('<HHB', data, offset)
        offset += 5
        if (x, y, floor) == (65535, 65535, 255):
            if offset != len(data) or count == 0:
                raise ValueError('empty OTMM or trailing bytes')
            return count
        if floor > 15 or x % 64 or y % 64 or (x, y, floor) in positions:
            raise ValueError('invalid or duplicate OTMM block position')
        positions.add((x, y, floor))
        if offset + 2 > len(data):
            raise ValueError('truncated OTMM block header')
        length = struct.unpack_from('<H', data, offset)[0]
        offset += 2
        if not length or offset + length > len(data):
            raise ValueError('invalid OTMM block length')
        decompressor = zlib.decompressobj()
        block = decompressor.decompress(data[offset:offset + length], 64 * 64 * 3 + 1)
        if len(block) != 64 * 64 * 3 or not decompressor.eof or decompressor.unused_data or decompressor.unconsumed_tail:
            raise ValueError('invalid OTMM compressed block')
        offset += length
        count += 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--editor', type=Path, required=True)
    parser.add_argument('--editor-dir', type=Path, required=True, help='RME directory containing the configured rme.cfg')
    parser.add_argument('--map', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True, help='new output directory')
    parser.add_argument('--version', required=True)
    args = parser.parse_args()
    editor, editor_dir, source, output = (p.resolve() for p in (args.editor, args.editor_dir, args.map, args.output))
    if not args.version.strip() or not editor.is_file() or not source.is_file() or not (editor_dir / 'rme.cfg').is_file():
        parser.error('version, editor, map and configured RME directory are required')
    if output.exists():
        parser.error('output directory already exists')
    source_hash = digest(source)
    with tempfile.TemporaryDirectory(prefix='zealot-map-') as tmp:
        minimap = Path(tmp) / 'minimap.otmm'
        env = os.environ.copy()
        env['ZEALOT_OTMM_OUTPUT'] = str(minimap)
        result = subprocess.run([str(editor), str(source)], cwd=editor_dir, env=env,
                                capture_output=True, timeout=300)
        if result.returncode or not minimap.is_file():
            raise RuntimeError(f'RME export failed (exit {result.returncode})')
        if digest(source) != source_hash:
            raise RuntimeError('source map changed during export')
        blocks = validate_otmm(minimap)
        manifest = {'version': args.version, 'map': {'name': 'map.otbm', 'sha256': source_hash},
                    'minimap': {'name': 'minimap.otmm', 'sha256': digest(minimap), 'blocks': blocks}}
        output.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix='.zealot-bundle-', dir=output.parent) as staged:
            bundle = Path(staged) / 'bundle'
            bundle.mkdir()
            shutil.copyfile(source, bundle / 'map.otbm')
            if digest(bundle / 'map.otbm') != source_hash:
                raise RuntimeError('source map changed while assembling bundle')
            shutil.copyfile(minimap, bundle / 'minimap.otmm')
            (bundle / 'manifest.json').write_text(json.dumps(manifest, indent=2) + '\n')
            bundle.rename(output)
        print(json.dumps(manifest, indent=2))


if __name__ == '__main__':
    main()
