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

def diagnostic(line):
    import re
    if len(line)>4000 or not line.isascii() or any(ord(c)<32 for c in line):
        return None
    if re.fullmatch(r'(BEGIN [a-z0-9_-]+|END [a-z0-9_-]+ exit=\d+)',line):
        return line
    # No source excerpts, commands, environment, GitHub directives or free-form stdout.
    line=line.strip()
    m=re.match(r"^(?:[^ \t]+:\d+(?::\d+)?: |(?:clang(?:\+\+)?|ld|make(?:\[\d+\])?|git|bash|python3?|unixnu|cmake|ninja|patch|xcrun|sh): )?(?:fatal error:|error:|fatal:|warning:|exception:|[A-Za-z]+Error:|CMake Error|Undefined symbols|ld: |make(?:\[\d+\])?: \*\*\*|ninja: |unixnu: |patch: |[A-Za-z0-9_./-]+\.sh: line \d+: )",line,re.I)
    if not m or re.search(r'(?i)secret|password|authorization|gh[pousr]_|github[_]pat_|age1pq|token|credential|private.key|::[a-z-]+::|\|',line):
        return None
    line=re.sub(r'(?i)https?://\S+|\S+@\S+|[A-Za-z]:\\\S+|(?:[^\s/:]+/)*[^\s/:]*/[^\s:]+','[path]',line)
    line=re.sub(r'(?i)\b(?:runner|[a-z][0-9]{7,})\b','[account]',line)
    line=re.sub(r'(?i)\b[0-9a-f]{24,}\b','[id]',line)
    if re.search(r'(?i)user(?:name)?[= :]|account[= :]|[\\/]|@|[{};#]',line):
        return None
    return 'tool: '+line[:350]

def report(stream,limit):
    count=0
    for line in stream:
        msg=diagnostic(line.decode('utf-8','replace').rstrip('\r\n'))
        if msg and (count<limit or not msg.startswith('tool:')):
            print(msg,flush=True)
            count+=int(msg.startswith('tool:'))

def build(work,env):
    with subprocess.Popen(['/bin/bash',ROOT/'scripts/build.sh',work],env=env,
                          stdout=subprocess.PIPE,stderr=subprocess.STDOUT) as proc:
        report(proc.stdout,60)
        code=proc.wait()
    print('build exit='+str(code),flush=True)
    if code:
        for p in (work/'UniXNU/out').glob('**/logs/*.log'):
            if p.is_file() and not p.is_symlink() and p.resolve().is_relative_to(work.resolve()):
                with p.open('rb') as f:
                    report(f,12)
        raise RuntimeError('compile')

def main():
    check(sys.platform == 'darwin' and os.uname().machine == 'arm64')
    with tempfile.TemporaryDirectory() as td:
        work = Path(td)
        tool = work / 'tool.tar.gz'
        print('BEGIN age-verification', flush=True)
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
        print('END age-verification exit=0',flush=True)
        build(work,env)
        print('BEGIN encrypt',flush=True)
        try:
            seal(work,age,ROOT/'recipient.txt',ROOT/'sealed/bootstrap.tar.age')
        except Exception:
            print('END encrypt exit=1')
            raise
        print('END encrypt exit=0')

if __name__ == '__main__':
    try:
        main()
    except Exception:
        print('pipeline exit=1')
        sys.exit('Stopped. No artifact authorized.')
