from pathlib import Path
import zipfile
from updates import MANAGED
from version import VERSION
root=Path(__file__).resolve().parent
out=root/'dist'; out.mkdir(exist_ok=True)
with zipfile.ZipFile(out/'MotionPing.zip','w',zipfile.ZIP_DEFLATED) as z:
    for name in MANAGED: z.write(root/name,name)
print(f'Built {VERSION}: {out / "MotionPing.zip"}')
