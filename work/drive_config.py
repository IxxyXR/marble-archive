"""Windows volume identifiers are local to the archive operator."""
from pathlib import Path
import json
import ctypes as ct
import re
import time

config = Path(__file__).with_name('drives.local.json')
if not config.is_file():
    raise RuntimeError('Configure work/drives.local.json using drives.example.json first')
vols = json.loads(config.read_text(encoding='utf-8-sig'))
shares = {}
for k, entry in vols.items():
    if isinstance(entry, dict):
        share = Path(entry['share'])
        if k == 'E' or not share.drive.startswith('\\\\') or share != Path(share.anchor):
            raise ValueError(f'Expected a mapped UNC share root for {k}')
        shares[k] = share
        vols[k] = entry['serial']
if 'E' not in vols or any(not re.fullmatch('[A-Z]', k) or not re.fullmatch('[0-9A-F]{8}', v)
                         for k, v in vols.items()):
    raise ValueError('Expected drive letters and eight-digit uppercase volume serial numbers')

# Operators can set a local destination order, including a local drive
# that should only be used after the network shares.
order_file = config.with_name('drives.order.local.json')
if order_file.is_file():
    order = json.loads(order_file.read_text(encoding='utf-8-sig'))
    if (not isinstance(order, list) or any(not isinstance(k, str) for k in order)
            or len(order) != len(vols) or set(order) != set(vols)):
        raise ValueError('List every configured drive once in drives.order.local.json')
    vols = {k: vols[k] for k in order}
else:
    vols['E'] = vols.pop('E')
    for k in shares:
        vols[k] = vols.pop(k)

def reserve_bytes(k):
    return 20_000_000_000 if k == 'E' else 10_000_000_000

def drive(k):
    p=Path(f'{k}:/')
    if k in shares and p.resolve(strict=True) != shares[k]:
        raise RuntimeError(f'Drive {k} mapped to another share')
    serial=ct.c_uint()
    if not ct.windll.kernel32.GetVolumeInformationW(str(p),None,0,ct.byref(serial),None,None,None,0) or f'{serial.value:08X}'!=vols[k]:
        raise RuntimeError(f'Drive {k} absent or changed')
    return p/'MarbleArchive'

retry_after = {}

def destinations():
    for k in vols:
        if time.monotonic() < retry_after.get(k, 0):
            continue
        try:
            root = drive(k)
        except (OSError, RuntimeError) as exc:
            if k not in shares:
                raise
            retry_after[k] = time.monotonic() + 300
            print(f'Skipping unavailable share {k} for five minutes: {exc}', flush=True)
            continue
        yield k, root
