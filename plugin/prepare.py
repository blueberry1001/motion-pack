"""Generate private build inputs. Run from the MotionPack repository root."""
import json
import re
from pathlib import Path
from hashlib import sha256

work = Path('work')
if sha256((work/'aviutl2_sdk.zip').read_bytes()).hexdigest() != 'e91079b55b5715143963a80b6022cfbf3e1e1aff3dd1cf1683ad41e192bd52e6':
    raise ValueError('Use the 2026-12-12 official AviUtl2 SDK')
from zipfile import ZipFile
with ZipFile(work/'aviutl2_sdk.zip') as sdk:
    (work/'plugin2.h').write_text(sdk.read('plugin2.h').decode('cp932').replace('\r\n','\n'), encoding='utf8')
    (work/'sdk-license.txt').write_bytes(sdk.read('license.txt'))

items = json.loads(Path('docs/catalog.json').read_text(encoding='utf8'))
posters = json.loads((work/'posters.json').read_text(encoding='utf8'))
assert len(items)==len(posters)==782
def quote(s):
    return 'L'+json.dumps(s,ensure_ascii=False)

with (work/'entries.inc').open('w', encoding='utf8') as header, (work/'previews.rc').open('w') as rc:
    for i,m in enumerate(items):
        slug=m['id']
        assert re.fullmatch('[a-z0-9_-]+',slug)
        art=work/'sprites'/(slug+'.png')
        assert art.read_bytes().startswith(b'\x89PNG')
        print(f'{i+1000} RCDATA "{art.as_posix()}"',file=rc)
        fields=[slug,m['name'],m['group'],' '.join(m['tags']),
                ' '.join([slug,m['name'],m['category'],m['group'],*m['tags'],*m['params']])]
        poster=posters[slug]
        assert isinstance(poster,int) and 0 <= poster <= 19
        print('{'+','.join(map(quote,fields))+','+str(m['ms'])+','+str(poster)+'},',file=header)
