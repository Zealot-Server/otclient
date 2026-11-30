#!/usr/bin/env python3
"""Verify a map/minimap bundle before publishing either artifact."""
import argparse
import json
from pathlib import Path
from map_pipeline import digest, validate_otmm

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('bundle', type=Path)
parser.add_argument('--version', required=True)
args = parser.parse_args()
root = args.bundle.resolve()
manifest = json.loads((root / 'manifest.json').read_text())
if not args.version or manifest.get('version') != args.version:
    raise SystemExit('bundle version mismatch')
for key, name in [('map', 'map.otbm'), ('minimap', 'minimap.otmm')]:
    info = manifest.get(key, {})
    file = root / name
    if info.get('name') != name or not file.is_file() or digest(file) != info.get('sha256'):
        raise SystemExit(f'{key} missing or hash mismatch')
blocks = validate_otmm(root / 'minimap.otmm')
if blocks != manifest['minimap'].get('blocks'):
    raise SystemExit('minimap block count mismatch')
print(f'Verified {args.version}: map and minimap hashes match; {blocks} minimap blocks')
