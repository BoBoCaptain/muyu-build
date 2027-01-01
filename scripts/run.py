import hashlib, os, subprocess, sys, tempfile, tarfile, shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RECIPIENT = '4d8ae2eeab74e0dc8ec6633ea7dcd648f7de2fee24867fbe11a1a41ed576a67d'
MAC_AGE = '4df1e454ac5385da12332df159e74c1c834cd59aac80dc084d0dcac3a9ce4876'

def digest(path):
    with path.open('rb') as stream:
        h = hashlib.sha256()
        for chunk in iter(lambda: stream.read(1048576), b''):
            h.update(chunk)
        return h.hexdigest()

def check(ok):
    if not ok:
        raise ValueError('validation failed')

def quiet(cmd, **kwargs):
    subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True, **kwargs)

def seal(work, age, recipient, output):
    check(not output.exists() and not output.is_symlink())
    check(not recipient.is_symlink() and digest(recipient) == RECIPIENT)
    kernel = work / 'kernel.macho'
    check(kernel.is_file() and not kernel.is_symlink() and kernel.stat().st_size > 0)
    manifest = work / 'SHA256SUMS'
    with manifest.open('xb') as f:
        f.write((digest(kernel) + '  kernel.macho\n').encode('ascii'))
    bundle = work / 'bundle.tar'
    with tarfile.open(bundle, 'x') as archive:
        for item in (kernel, manifest):
            info = tarfile.TarInfo(item.name)
            info.size = item.stat().st_size
            with item.open('rb') as f:
                archive.addfile(info, f)
    tmp = work / 'sealed.tmp'
    check(not tmp.exists() and not tmp.is_symlink())
    quiet([age, '-R', recipient, '-o', tmp, bundle])
    with tmp.open('rb') as f:
        check(f.readline(64) == b'age-encryption.org/v1\n')
    check(tmp.stat().st_size > bundle.stat().st_size)
    output.parent.mkdir(exist_ok=False)
    shutil.copyfile(tmp, output)

def main():
    check(sys.platform == 'darwin' and os.uname().machine == 'arm64')
    with tempfile.TemporaryDirectory() as td:
        work = Path(td)
        tool = work / 'tool.tar.gz'
        print('age verification', flush=True)
        quiet(['curl','-fsSL','--proto','=https','--proto-redir','=https','--retry','2',
               'https://github.com/FiloSottile/age/releases/download/v1.4.0/age-v1.4.0-darwin-arm64.tar.gz','-o',tool])
        check(digest(tool) == MAC_AGE)
        age = work / 'age-cli'
        with tarfile.open(tool) as t, age.open('xb') as f:
            member = t.getmember('age/age')
            check(member.isfile())
            shutil.copyfileobj(t.extractfile(member),f)
        age.chmod(0o700)
        env = {k:os.environ[k] for k in ('PATH','HOME','LANG','TMPDIR','DEVELOPER_DIR') if k in os.environ}
        print('bootstrap', flush=True)
        try:
            quiet(['/bin/bash', ROOT/'scripts/build.sh',work],env=env)
        finally:
            phase = work/'phase'
            if phase.is_file() and not phase.is_symlink() and phase.stat().st_size < 32:
                stage = phase.read_text().strip()
                if stage in ('tools','sources','dependencies','compile'):
                    print('last stage:',stage,flush=True)
        print('encrypt',flush=True)
        seal(work,age,ROOT/'recipient.txt',ROOT/'sealed/bootstrap.tar.age')

if __name__ == '__main__':
    try:
        main()
    except Exception:
        sys.exit('Stopped. No artifact authorized.')
