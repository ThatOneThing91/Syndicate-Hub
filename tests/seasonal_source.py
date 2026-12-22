"""Read the existing shipped hub format for seasonal regression tests."""
import base64
from pathlib import Path
import re


def read_source(path=None):
    target=Path(path) if path else Path(__file__).resolve().parents[1]/'StorageHunters'
    text=target.read_text()
    if 'local __parts={' not in text:
        return text
    encoded=base64.b64decode(''.join(re.findall(r'^"([A-Za-z0-9+/=]+)"',text,re.M)))
    key=b'SYNDICATE40'
    return bytes((byte-key[i%len(key)]-(i+1)%251)%256 for i,byte in enumerate(encoded)).decode()


def section(source,start,end):
    first=source.index(start)
    return source[first:source.index(end,first)]
