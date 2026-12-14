"""Windows volume identifiers are local to the archive operator."""
from pathlib import Path
import json
import re

config = Path(__file__).with_name('drives.local.json')
if not config.is_file():
    raise RuntimeError('Configure work/drives.local.json using drives.example.json first')
vols = json.loads(config.read_text(encoding='utf-8-sig'))
if 'E' not in vols or any(not re.fullmatch('[A-Z]', k) or not re.fullmatch('[0-9A-F]{8}', v)
                         for k, v in vols.items()):
    raise ValueError('Expected drive letters and eight-digit uppercase volume serial numbers')
