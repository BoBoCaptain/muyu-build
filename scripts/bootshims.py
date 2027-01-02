"""Compile only the unmodified pinned user-space tools on Apple silicon."""
import json
import platform
import re
import subprocess as sp
import tarfile
import tempfile
from pathlib import Path
from run import MAC_AGE, ROOT, check, digest, seal

CORE = 'bc3205393ccc6815a19c00a9d4c866a9aa9d5114'
PINS = {
    'macos-boot-shims/apfs_boot_util.c': '5aef2d6f3c493de88820fd758707d726340ed474',
    'absent-service/build.py': '45e557835b4e66382f13f2947f99cd39a851c399',
    'absent-service/absentd.c': '1c091572d20cd397e048c13ca08aac3b12df4512',
}

def fetch(url, dest):
    sp.run(['curl', '-fsSL', '--retry', '3', '--proto', '=https', '--proto-redir', '=https',
            url, '-o', dest], check=True)

def output(*args):
    return sp.check_output(args, stderr=sp.STDOUT, text=True).strip()

def verify(binary, ident):
    check(binary.is_file() and not binary.is_symlink())
    sp.run(['codesign', '--verify', '--strict', binary], check=True)
    info = output('codesign', '--display', '--verbose=4', binary).splitlines()
    check('Identifier=' + ident in info and 'Page size=4096' in info)
    check(output('xcrun', 'lipo', '-archs', binary) == 'arm64e')
    cd, = [s[7:] for s in info if re.fullmatch(r'CDHash=[0-9a-f]{40}', s)]
    sha = digest(binary)
    print(binary.name, 'strict PASS arm64e SHA256', sha, 'CDHash', cd, flush=True)
    return sha, cd

def build(w):
    check(platform.system() == 'Darwin' and platform.machine() == 'arm64')
    print('Source', CORE, flush=True)
    for name, blob in PINS.items():
        dest = w / Path(name).name
        fetch(f'https://raw.githubusercontent.com/yym108/UniXNU/{CORE}/scripts/{name}', dest)
        check(output('git', 'hash-object', '--no-filters', dest) == blob)
    sdk = output('xcrun', '--sdk', 'macosx', '--show-sdk-path')
    a = w / 'apfs_boot_util'
    sp.run(['xcrun', '--sdk', 'macosx', 'clang', '-target', 'arm64e-apple-macos27.0',
            '-isysroot', sdk, '-O2', '-Wall', '-Werror', 'apfs_boot_util.c', '-o', a.name],
           cwd=w, check=True)
    sp.run(['codesign', '--force', '--sign', '-', '--pagesize', '4096', '--identifier',
            'org.unixnu.apfs_boot_util', a.name], cwd=w, check=True)
    verify(a, 'org.unixnu.apfs_boot_util')
    out = w / 'out'
    sp.run(['python3', '-I', '-B', 'build.py', out, 'macos27'], cwd=w, check=True)
    b = out / 'bin/unixnu-absentd'
    sha, cd = verify(b, 'org.unixnu.absentd')
    result = json.loads((out / 'report.json').read_text())
    check(result['cdhash'] == cd and result['files']['bin/unixnu-absentd'] == sha)
    bundle = w / 'bundle.tar'
    with tarfile.open(bundle, 'x') as tar:
        for binary in (a, b):
            entry = tarfile.TarInfo(binary.name)
            entry.size = binary.stat().st_size
            entry.mode = 0o755
            with binary.open('rb') as f:
                tar.addfile(entry, f)
    tool = w / 'tool.tgz'
    fetch('https://github.com/FiloSottile/age/releases/download/v1.4.0/age-v1.4.0-darwin-arm64.tar.gz', tool)
    check(digest(tool) == MAC_AGE)
    age = w / 'age-cli'
    with tarfile.open(tool) as tar:
        entry = tar.getmember('age/age')
        check(entry.isfile())
        age.write_bytes(tar.extractfile(entry).read())
    age.chmod(0o700)
    seal(w, age, ROOT / 'recipient.txt', ROOT / 'sealed/bootshims.tar.age', bundle)
    print('Sealed PASS', flush=True)

if __name__ == '__main__':
    with tempfile.TemporaryDirectory() as tmp:
        build(Path(tmp))
