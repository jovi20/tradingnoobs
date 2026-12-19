#!/bin/bash
# Run on the original Mac. Pipe the result to pg_restore against a fresh database.
set -euo pipefail
umask 077
if [[ -t 1 ]]; then
  echo "请将输出通过管道传给 pg_restore，避免把数据库内容打印到终端。" >&2
  exit 1
fi
# Authenticate the whole file before streaming any plaintext to pg_restore.
file=${1:?supply the encrypted journal .cms file}
key() {
  "$(dirname "$0")/../../backend/venv/bin/python" - <<'PYKEY'
import ctypes as c
import sys
security = c.CDLL('/System/Library/Frameworks/Security.framework/Security')
service, account = b'tn.101465.xyz backup', b'journal'
size, data = c.c_uint32(), c.c_void_p()
status = security.SecKeychainFindGenericPassword(
    None, len(service), service, len(account), account, c.byref(size), c.byref(data), None)
if status:
    raise SystemExit(f'Keychain error {status}')
sys.stdout.buffer.write(c.string_at(data, size.value))
PYKEY
}
decrypt() {
  openssl cms -decrypt -binary -inform DER -in "$file" \
    -inkey <(key)
}
decrypt >/dev/null
decrypt
