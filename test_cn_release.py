import hashlib, json, os, sys, tempfile
from pathlib import Path
from unittest.mock import patch
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.exceptions import InvalidSignature
from src import cn_update as u
key=Ed25519PrivateKey.generate()
u.PUBLIC=key.public_key().public_bytes_raw().hex()
data=b"test data"
info=dict(product="MTGA-Draft-CN-win64",build=2,size=len(data),sha256=hashlib.sha256(data).hexdigest())
payload=json.dumps(info).encode()
doc=dict(payload=payload.hex(),signature=key.sign(payload).hex())
assert u.verify(json.dumps(doc))==info
try:
 u.verify(json.dumps({**doc,"payload":(payload+b" ").hex()}))
 raise AssertionError()
except InvalidSignature:pass
with tempfile.TemporaryDirectory() as d,patch.object(u.requests,"get") as get:
 folder=Path(d)
 old=folder/"previous.exe"
 old.write_bytes(b"previous")
 mock=get.return_value.__enter__.return_value
 for bad in [b"test",b"test datA",b"test data."]:
  mock.iter_content.return_value=[bad]
  try:u.download("a/b",info,folder);raise AssertionError()
  except ValueError:pass
  assert list(folder.iterdir())==[old]
 mock.iter_content.return_value=[data]
 dest=u.download("a/b",info,folder)
 assert dest.read_bytes()==data and old.read_bytes()==b"previous"
 assert u.download("a/b",info,folder)==dest
 dest.write_bytes(b"other")
 try:u.download("a/b",info,folder);raise AssertionError()
 except FileExistsError:pass
 assert dest.read_bytes()==b"other"
print("PASS")
