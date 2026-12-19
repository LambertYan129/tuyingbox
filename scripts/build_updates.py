"""Generate the regular portable ZIP and the signed GitHub update sidecar in one pass."""
from __future__ import annotations

import argparse
from pathlib import Path
import sys
import zipfile

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import load_pem_private_key

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
import updates


def build(root, out, version, key):
    root = Path(root).resolve(strict=True)
    out = Path(out).resolve()
    if out.is_relative_to(root):
        raise ValueError('Output must be outside the clean program folder')
    if not isinstance(key, Ed25519PrivateKey) or key.public_key().public_bytes_raw() != updates.PUBLIC_KEY:
        raise ValueError('Unexpected signing key')
    updates.version_tuple(version)
    version = version.lstrip('v')
    archive, sidecar, prefix = updates.package_names(version)
    out.mkdir(exist_ok=True, parents=True)
    tmp = out / (archive + '.part')
    rows = []
    with zipfile.ZipFile(tmp, 'w', zipfile.ZIP_DEFLATED, compresslevel=5) as z:
        for path in sorted(root.rglob('*')):
            name = path.relative_to(root).as_posix()
            if name == updates.MANIFEST:
                continue
            updates.safe_path(name)
            if path.is_symlink() or path.is_junction():
                raise ValueError('Unexpected linked path: ' + name)
            if path.is_dir():
                continue
            if ({p.lower() for p in path.relative_to(root).parts} & {'sessions', 'loginview'} or
                    path.name.lower() in ('settings.json', 'history.json', 'update-private.pem') or
                    'cookies' in path.name.lower() or path.suffix.lower() in ('.log', '.key', '.pfx')):
                raise ValueError('Unexpected private file: ' + name)
            z.write(path, prefix + name)
            info = z.getinfo(prefix + name)
            if info.compress_type != zipfile.ZIP_DEFLATED or info.flag_bits & 8:
                raise ValueError('A seekable deflated ZIP is required.')
            # On a seekable file ZipFile ends at the last compressed byte and has no descriptor.
            rows.append({'path': name, 'size': info.file_size, 'compressed': info.compress_size,
                         'offset': z.fp.tell() - info.compress_size, 'sha256': updates.fingerprint(path)})
        plan = {'format': 'tuyingbox-windows-x64/1', 'version': version, 'files': rows}
        raw = updates.canonical({'manifest': plan, 'signature': key.sign(updates.canonical(plan)).hex()})
        updates.verify(raw, version)
        z.writestr(prefix + updates.MANIFEST, raw)
    if updates.local_manifest(tmp) != raw:
        raise ValueError('Manifest self-check failed.')
    with zipfile.ZipFile(tmp) as z:
        bad = z.testzip()
        if bad is not None:
            raise ValueError('Invalid ZIP payload: ' + bad)
    (root / updates.MANIFEST).write_bytes(raw)
    tmp.replace(out / archive)
    (out / sidecar).write_bytes(raw)
    digest = updates.fingerprint(out / archive)
    (out / (archive + '.sha256')).write_text(f'{digest}  {archive}\n', encoding='ascii')
    print(f'{len(rows)} files. Signed update metadata, SHA-256 and ZIP written to {out}.')
    return out / archive


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', required=True, type=Path)
    parser.add_argument('--out', required=True, type=Path)
    parser.add_argument('--version', required=True)
    parser.add_argument('--key', type=Path, required=True)
    args = parser.parse_args()
    key_path = args.key.resolve(strict=True)
    if key_path.is_relative_to(args.root.resolve()) or key_path.is_relative_to(args.out.resolve()):
        parser.error('Keep the private key outside both input and release directories.')
    build(args.root, args.out, args.version, load_pem_private_key(key_path.read_bytes(), password=None))
