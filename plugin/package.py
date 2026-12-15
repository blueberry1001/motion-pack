"""Package the tested x64 plugin and the exact same script as the Pages bundle."""
import gzip
import hashlib
import json
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED
from shutil import copyfile
import os

root = Path(__file__).resolve().parents[1]

name = 'MotionPack-Search-0.1.0.au2pkg.zip'
dll = (root/'work/MotionPack.aux2').read_bytes()
assert dll.startswith(b'MZ') and len(dll)>1_000_000
for encoding in ['ascii', 'utf-16-le']:
    for value in ['C:\\Users\\', 'ghp_', 'github_pat_', os.environ.get('USERPROFILE', r'C:\Users')]:
        assert value.lower().encode(encoding) not in dll.lower()
scripts = json.loads(gzip.decompress((root/'docs/scripts.bin').read_bytes()))
ids = [m['id'] for m in json.loads((root/'docs/catalog.json').read_text(encoding='utf8'))]
assert len(ids) == 782 and set(ids) == scripts.keys()
combined = ''.join('@'+k+'\r\n'+scripts[k].rstrip()+'\r\n\r\n' for k in ids).encode('utf8')
assert combined.count(b'\r\n--script:lua\r\n--label:MotionPack\\') == len(ids)
pack = root/'MotionPack-Release/@MotionPack.anm2'
if pack.is_file():
    assert combined == pack.read_bytes()
dest=root/'docs'/name
with ZipFile(dest,'w',ZIP_DEFLATED,compresslevel=7) as z:
    z.writestr('package.ini', '[package]\r\nid=MotionPackSearch\r\nname=MotionPack Search\r\ninformation=MotionPack Search 0.1.0 preview\r\n')
    z.writestr('package.txt', (root/'plugin/notice.txt').read_text(encoding='utf8').replace('\n','\r\n').encode('utf8'))
    z.writestr('Plugin/MotionPack/MotionPack.aux2', dll)
    z.writestr('Plugin/MotionPack/SDK-License.txt',(root/'work/sdk-license.txt').read_bytes())
    z.writestr('Script/MotionPack/@MotionPack.anm2', combined)
with ZipFile(dest) as z:
    assert z.testzip() is None
    print(z.namelist())
if pack.is_file():
    copyfile(dest,pack.parent/name)
digest=hashlib.sha256(dest.read_bytes()).hexdigest()
(root/'docs'/(name+'.sha256')).write_text(digest+'  '+name+'\n',encoding='ascii',newline='\n')
print(dest.stat().st_size, digest)
