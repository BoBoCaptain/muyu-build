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

def summary(work):
    import re
    labels = ('git','not allowed','unknown option','unknown argument','not found','no such file',
        'missing','failed to apply','patch failed','cannot apply','patch does not apply',
        'undefined symbols','fatal error','requires','no rule','refused','unsupported',
        'unexpected','permission denied','not a git repository','availability','cmake error',
        'no space','not installed','not supported','bad interpreter','no module','dirty',
        'unrecognized','no matches','malformed','not available','must be','no target',
        'already exists','submodule','is required','failed','missing required','not valid')
    for p in [work/'trace',*(work/'UniXNU/out').glob('**/logs/kernel*.log')]:
        if not p.is_file() or p.is_symlink():
            continue
        with p.open('rb') as f:
            f.seek(max(0,p.stat().st_size-200000))
            lines = f.read().decode(errors='ignore').splitlines()
        print('trace type', int(p.name=='trace'), 'size',p.stat().st_size)
        for line in lines[-24:]:
            low=line.lower()
            tags=[tag for tag in labels if tag in low]
            numbers=re.findall(r'(?:line |\.sh:|\.py:|\.c:|\.h:)(\d{1,5})\b',low)
            tools=[name for name in ('git','xnu','clang','unifdef','libdispatch','make','ninja','linker','xcode','python','cmake','patch','arm64','https','sdk','toolchain','kernel','prelink','availability','dyld','driverkit','trustcache','libplatform','bootstrap','corecrypto') if name in low]
            if tags or numbers or 'error' in low:
                print('diagnostic',tags,tools,numbers[:4])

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
            with (work/'trace').open('xb') as f:
                subprocess.run(['/bin/bash', ROOT/'scripts/build.sh',work],env=env,
                               stdout=f,stderr=subprocess.STDOUT,check=True)
        except subprocess.CalledProcessError:
            summary(work)
            raise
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
