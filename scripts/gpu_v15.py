"""One hosted ARM job, one encrypted GPU-only artifact."""
from pathlib import Path
import os, platform, re, shutil, subprocess, sys, tarfile, tempfile
from collections import deque

sys.path.insert(0, str(Path(__file__).resolve().parent))
from run import ROOT, RECIPIENT, MAC_AGE, check, digest, seal
from bootshims import fetch

GPU = '03a74a93e1f1d54f0400bf4cebb1de992c3a7b4706d9815016653245b4fe6c07'

def step(label, *cmd):
    print('BEGIN', label, flush=True)
    errors = deque(maxlen=50)
    with subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                          text=True, errors='replace') as p:
        for line in p.stdout:
            if re.fullmatch(r'stage: [A-Za-z0-9 ./_-]+\s*', line):
                print(line.strip(), flush=True)
            elif re.search(r'error|fatal|failed|denied|mismatch|drift|undefined|not found|missing|exception|invalid|unexpected|requires|timeout|unable', line, re.I):
                text = re.sub(r'(?i)https?://\S+|[\w.+-]+@[\w.-]+|[a-zA-Z0-9_=-]{32,}', '<redacted>', line.strip().replace(str(Path.home()), '<home>'))
                errors.append(text[:400])
        rc = p.wait()
    print('END', label, 'exit='+str(rc), flush=True)
    if rc:
        for error in errors:
            print('diagnostic', error, flush=True)
        raise SystemExit(rc)

def package(work):
    blob = work / 'gpuaddon-base.bin'
    check(blob.is_file() and not blob.is_symlink() and blob.stat().st_nlink == 1)
    check(24 < blob.stat().st_size < 256*1024*1024)
    with blob.open('rb') as f:
        check(f.read(12) == b'NGPUADD2\x06\x00\x00\x00')
    sha = digest(blob)
    print('GPU SHA256', sha, flush=True)
    sums = work / 'SHA256SUMS'
    with sums.open('xb') as f:
        f.write((sha+'  '+blob.name+'\n').encode('ascii'))
    bundle = work / 'bundle.tar'
    with tarfile.open(bundle, 'x') as tar:
        for item in (blob, sums):
            entry = tarfile.TarInfo(item.name)
            entry.size = item.stat().st_size
            with item.open('rb') as f:
                tar.addfile(entry, f)
    check(digest(blob) == sha)
    return bundle

def main(work):
    check(sys.platform == 'darwin' and platform.machine() == 'arm64' and sys.version_info[:2] == (3,13))
    check(os.getenv('RUNNER_ENVIRONMENT') == 'github-hosted' and os.getenv('GITHUB_EVENT_NAME') == 'workflow_dispatch')
    check(os.getenv('GITHUB_REF') == 'refs/heads/main' and os.getenv('GITHUB_REPOSITORY') == 'BoBoCaptain/muyu-build')
    script = ROOT / 'scripts/g_gpu.py'
    recipient = ROOT / 'recipient.txt'
    check(not script.is_symlink() and digest(script) == GPU)
    check(not recipient.is_symlink() and digest(recipient) == RECIPIENT)
    os.chdir(work)
    os.environ.update(HOMEBREW_NO_AUTO_UPDATE='1', HOMEBREW_NO_INSTALL_CLEANUP='1', GIT_TERMINAL_PROMPT='0')
    archive = work / 'age.tgz'
    fetch('https://github.com/FiloSottile/age/releases/download/v1.4.0/age-v1.4.0-darwin-arm64.tar.gz', archive)
    check(digest(archive) == MAC_AGE)
    age = work / 'age-cli'
    with tarfile.open(archive) as t, age.open('xb') as f:
        member = t.getmember('age/age')
        check(member.isfile())
        shutil.copyfileobj(t.extractfile(member), f)
    age.chmod(0o700)
    age_sha = digest(age)
    tools = ['llvm','glslang','shaderc','spirv-tools','bison','flex','ninja','pkg-config']
    if not shutil.which('rustup'):
        tools.append('rustup')
    step('tools', 'brew', 'install', *tools)
    prefix = Path(subprocess.check_output(['brew','--prefix'], text=True).strip())
    os.environ['PATH'] = os.pathsep.join([str(prefix/'opt'/p/'bin') for p in ('llvm','bison','flex','rustup')]
                                         + [str(Path.home()/'.cargo/bin'), os.environ['PATH']])
    step('rust', 'rustup', 'toolchain', 'install', '1.98.0', '--profile', 'minimal', '--component', 'rust-src')
    step('rust-check', 'cargo', '+1.98.0', '--version')
    check(all(shutil.which(x) for x in ('llvm-as','bison','flex','cargo','xcrun')))
    step('compile', sys.executable, '-u', '-B', '-I', str(script))
    bundle = package(work)
    check(digest(age) == age_sha)
    seal(work, age, recipient, ROOT/'sealed/gpu.tar.age', bundle)
    print('GPU encrypted', flush=True)

if __name__ == '__main__':
    original = Path.cwd()
    with tempfile.TemporaryDirectory() as tmp:
        try:
            main(Path(tmp).resolve())
        finally:
            os.chdir(original)
