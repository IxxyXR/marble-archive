"""Windows volume identifiers are local to the archive operator."""
from pathlib import Path
import json
import ctypes as ct
import re

config = Path(__file__).with_name('drives.local.json')
if not config.is_file():
    raise RuntimeError('Configure work/drives.local.json using drives.example.json first')
vols = json.loads(config.read_text(encoding='utf-8-sig'))
if 'E' not in vols or any(not re.fullmatch('[A-Z]', k) or not re.fullmatch('[0-9A-F]{8}', v)
                         for k, v in vols.items()):
    raise ValueError('Expected drive letters and eight-digit uppercase volume serial numbers')

# Keep the metadata volume last, regardless of local configuration order.
vols['E'] = vols.pop('E')

def reserve_bytes(k):
    return 20_000_000_000 if k == 'E' else 10_000_000_000

def drive(k):
    p=Path(f'{k}:/')
    serial=ct.c_uint()
    if not ct.windll.kernel32.GetVolumeInformationW(str(p),None,0,ct.byref(serial),None,None,None,0) or f'{serial.value:08X}'!=vols[k]:
        raise RuntimeError(f'Drive {k} absent or changed')
    return p/'MarbleArchive'
