"""Execute the published decoder and compile its exact payload in Luau.

Run: python tests/test_protected_loader.py /path/to/luau [protected-build]
Only payload execution is stubbed; no Roblox APIs or key verification run.
"""
import base64
from pathlib import Path
import re
import subprocess
import sys
import tempfile

build = Path(sys.argv[2]) if len(sys.argv) > 2 else Path(__file__).resolve().parents[1] / "StorageHunters"
wrapper = build.read_text()
encoded = base64.b64decode("".join(re.findall(r'^"([A-Za-z0-9+/=]+)"', wrapper, re.M)))
key = b"SYNDICATE40"
expected = bytes((byte - key[i % len(key)] - (i + 1) % 251) % 256 for i, byte in enumerate(encoded)).decode()
delimiter = "======"
while "]" + delimiter + "]" in expected:
    delimiter += "="

harness = "local expected=[" + delimiter + "[" + expected + "]" + delimiter + "]\n" + r'''
local compile=loadstring
local loads,runs=0,0
local loadstring=function(source)
 loads+=1
 assert(source==expected,'Protected decoder changed the payload bytes')
 local chunk,message=compile(source)
 assert(chunk,message or 'Decoded payload did not compile')
 local nested=0
 for name,embedded in source:gmatch('local (__SYNDICATE_[A-Z_]+_SOURCE)=%[====%[(.-)%]====%]') do
  local inner,innerError=compile(embedded)
  assert(inner,innerError or (name..' did not compile'))
  nested+=1
 end
 assert(nested==2,'Expected both key gate and backend to compile')
 return function() runs+=1 end
end
''' + wrapper + r'''
assert(loads==1 and runs==1,'Protected loader must compile and run the payload once')
print('PASS protected loader: '..#expected..' exact bytes, payload and embedded compilation, one execution')
'''

with tempfile.TemporaryDirectory() as directory:
    path = Path(directory) / "protected-loader.luau"
    path.write_text(harness)
    subprocess.run([sys.argv[1], str(path)], check=True)
