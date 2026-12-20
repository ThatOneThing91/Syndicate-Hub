#!/usr/bin/env python3
"""Package existing Discord Worker modules for a content-only Cloudflare upload.

Output is gzip JSON: {main_module, modules:[{name,type,base64}]}. It contains
code/assets only; existing Worker bindings, secrets and schedules stay on Cloudflare.
"""
import base64
import gzip
import json
from pathlib import Path
import sys

source = Path(__file__).resolve().parents[1] / 'src'
modules = []
for path in sorted(source.rglob('*')):
    if not path.is_file():
        continue
    mime = {'.js': 'application/javascript+module', '.mjs': 'application/javascript+module',
            '.wasm': 'application/wasm', '.ttf': 'application/octet-stream'}.get(path.suffix)
    if not mime:
        continue
    modules.append({'name': path.relative_to(source).as_posix(), 'type': mime,
                    'base64': base64.b64encode(path.read_bytes()).decode('ascii')})
package = {'main_module': 'index.js', 'modules': modules}
Path(sys.argv[1]).write_bytes(gzip.compress(json.dumps(package, separators=(',', ':')).encode(), mtime=0))
print(f'Packed {len(modules)} Worker modules to {sys.argv[1]}')
