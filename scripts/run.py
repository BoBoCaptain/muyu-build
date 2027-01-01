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

def seal(work, age, recipient, output, bundle=None):
    check(not output.exists() and not output.is_symlink())
    check(not recipient.is_symlink() and digest(recipient) == RECIPIENT)
    if bundle is not None:
        check(bundle==work/'bundle.tar' and bundle.is_file() and not bundle.is_symlink())
    else:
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

# Use the reviewed run blocks from yym108/UniXNU-muyu at the pinned revision.
import re
from collections import deque
DEVICE='83e837f353f249105f61619ca2f64ceee3ff79dd'
CORE='bc3205393ccc6815a19c00a9d4c866a9aa9d5114'
CI='2c22383c7149f72e6b4a5eba5b8cac9539d7f8b0e7e39df0173ea4bf107371f3'
def block(lines,start,end):
    body=[]
    for row in lines[start-1:end]:
        if not row.strip() or row.lstrip().startswith('#') or row.strip()=='set -x':
            continue
        check(row.startswith('          '))
        body.append(row[10:])
    code='\n'.join(body).replace('${{ env.UKE_DEFCONFIG }}','muyu-macos_defconfig').replace('${{ env.UKE_SKIP_PRELINK }}','false')
    check('${{' not in code)
    return code+'\n'

def clean(line):
    line=re.sub(r'(?i)(?:https?://)[^/\s@]+@','https://[redacted]@',line)
    line=re.sub(r'(?i)(github\.com[/:]|/(?:Users|home)/)[^/\s]+',r'\1[account]',line)
    line=re.sub(r'(?i)\b[\w.+-]+@[\w.-]+|\b(?:runner|yym108|TongHuaQWQ|Allenwdk)\b','[account]',line)
    line=re.sub(r'(?i)(?:gh[pousr]_|github[_]pat_)[\w-]+','[redacted]',line)
    line=re.sub(r'(?i)(?:authorization|password|token|signature|secret|bearer|x-amz-|[?])[^\n]*','[redacted]',line)
    return line.replace('\x1b','').rstrip()

def fetch(project,rev,directory):
    return f"""git init -q {directory}
git -C {directory} remote add origin https://github.com/{project}.git
git -C {directory} fetch -q --depth=1 origin {rev}
git -C {directory} checkout -q --detach {rev}
test "$(git -C {directory} rev-parse HEAD)" = "{rev}"
"""

def integrate(core,board):
    import tomllib
    scripts=ROOT/'scripts'
    for name in ('01-board.patch','03-touch.patch','02-H-guard.patch','04-gpu-empty.patch'):
        print('BEGIN',name,flush=True)
        for flags in (['--check'],[]):
            subprocess.run(['git','-C',str(board),'apply',*flags,str(scripts/name)],check=True)
        print('END',name,'exit=0',flush=True)
    for owner in ('I','D'):
        print('BEGIN',owner,flush=True)
        for folder,kind in [(core,'core'),(board,'device')]:
            patch=scripts/(owner+'-'+kind+'.patch')
            for flags in (['--check'],[]):
                subprocess.run(['git','-C',str(folder),'apply',*flags,str(patch)],check=True)
        print('END',owner,'exit=0',flush=True)
    for name in ('D02Read.c','D02Read.h'):
        dst=board/'package'/name
        check(not dst.exists() and not dst.is_symlink())
        shutil.copyfile(scripts/name,dst)
    spec=tomllib.loads((board/'board.toml').read_text(encoding='utf8'))
    payload=spec['payload']
    for flag in ('muyu-ro-root=1','native-source-storage=0','native-ufs-root=0','data-persist=0','log=0','sheng-log=0'):
        check(payload['kernel_args'].count(flag)==1)
    check(payload['adt']['persistent_data'] is False)
    conf=(board/'configs/muyu-macos_defconfig').read_text(encoding='utf8').splitlines()
    for cfg in ('CONFIG_XNU_NATIVE_UFS=n','CONFIG_XNU_SOURCE_STORAGE=y','CONFIG_XNU_BOOT_LOG=n'):
        check(conf.count(cfg)==1)
    code=(board/'scripts/build-macos27-legacy-display.py').read_text(encoding='utf8')
    check("if (KITS / 'AdspProbe.cpp').is_file()" not in code)
    compile(code,'display','exec')
    compile((core/'scripts/build-sheng-source-storage.py').read_text(encoding='utf8'),'storage','exec')

def build(work,env,variant):
    core=work/'UniXNU'
    board=work/'UniXNU-uke'
    meta=work/'vars'
    paths=work/'paths'
    env.update(GITHUB_ENV=str(meta),GITHUB_PATH=str(paths),GIT_TERMINAL_PROMPT='0',
               HOMEBREW_NO_AUTO_UPDATE='1',HOMEBREW_NO_INSTALL_CLEANUP='1',
               UKE_DEFCONFIG='muyu-macos_defconfig',UKE_SKIP_PRELINK='false')
    binpath=work/'bin'
    binpath.mkdir()
    (binpath/'python3').symlink_to(sys.executable)
    env['PATH']=str(binpath)+':'+env['PATH']
    failures=[]
    def step(name,cmd,cwd=work,optional=False,make=False):
        print('BEGIN',name,flush=True)
        log=deque(maxlen=50)
        rc=1
        try:
            with subprocess.Popen(['/bin/bash','-e','-c',cmd],cwd=cwd,
                    env=dict(env,**({'MAKEFLAGS':'-k'} if make else {})),
                    stdout=subprocess.PIPE,stderr=subprocess.STDOUT) as proc:
                for raw in proc.stdout:
                    line=raw.decode('utf-8','replace').rstrip()
                    if name=='toolchain' and re.match(r'^\[\d+/\d+\]',line):
                        current,total=re.match(r'^\[(\d+)/(\d+)\]',line).groups()
                        if int(current)%250==0: print('LLVM',current,'of',total,flush=True)
                    if line and not re.match(r'^\s*(?:\d+\s*\||\||\^)',line):
                        log.append(line)
                rc=proc.wait()
        except OSError as exc:
            log.append(str(exc))
        print('END',name,'exit='+str(rc),flush=True)
        if rc:
            for row in log:
                print('> '+clean(row),flush=True)
            if not optional:
                failures.append(name)
        return rc==0
    print('device',DEVICE,'core',CORE,flush=True)
    device_ok=step('device',fetch('yym108/UniXNU-muyu',DEVICE,'UniXNU-uke'))
    core_ok=step('core',fetch('yym108/UniXNU',CORE,'UniXNU'))
    source=board/'.github/workflows/build-kernel-min.yml'
    check(device_ok and digest(source)==CI)
    lines=source.read_text().splitlines()
    def run(name,start,end,cwd=work,**kw):
        return step(name,block(lines,start,end),cwd,**kw)
    linux=sys.platform=='linux'
    if linux:
        run('environment',106,106,optional=True)
        step('host','uname -m && nproc && free -h && df -h .')
        step('dependencies','sudo apt-get update && sudo env DEBIAN_FRONTEND=noninteractive apt-get install -y build-essential git patch flex bison bzip2 cpio rsync curl wget ca-certificates tcsh unifdef cmake clang lld mtools pkg-config ninja-build python3 python3-dev xz-utils libssl-dev zlib1g-dev libbsd-dev uuid-dev llvm-dev libclang-dev device-tree-compiler autoconf automake libtool libblocksruntime-dev')
        step('check-host','python3 scripts/linux/setup-toolchain.py --check',core)
    else:
        run('environment',101,106,optional=True)
    step('contract','python3 scripts/check-core-contract.py --core ../UniXNU --defconfig muyu-macos_defconfig',board)
    step('patch-copies','python3 scripts/check-patch-copies.py',board)
    run('component-checks',148,150,board,optional=True)
    if not linux: run('tools',162,172)
    if paths.exists():
        env['PATH']=':'.join(paths.read_text().splitlines()[::-1])+':'+env['PATH']
    run('wifi-sources',185,185)
    run('wifi-prepare',186,186)
    run('bluetooth-prepare',187,187)
    if not linux: run('verify-tools',191,199)
    run('soc',203,218)
    run('clang-compatibility',238,269)
    if core_ok:
        run('references',274,276,core)
        if linux:
            step('lzfse',fetch('lzfse/lzfse','e634ca58b4821d9f3d560cdc6df5dec02ffc93fd','lzfse-src')+
                 'make -C lzfse-src install INSTALL_PREFIX="$PWD/lzfse-prefix" CC=cc')
            env['PATH']=str(work/'lzfse-prefix/bin')+':'+env['PATH']
            step('verify-decoder','command -v lzfse')
        run('ipsw',281,282,core)
        if linux:
            step('target-check','./unixnu defconfig muyu-macos_defconfig -D ../UniXNU-uke',core)
            step('tree-check','./unixnu tree -D ../UniXNU-uke',core)
            setup=core/'scripts/linux/setup-toolchain.py'
            script=setup.read_text()
            for tag,sha in [('1030.6.3-ld64-956.6','627072c3720a03efd0ce061161c10b0ca09b8fc7'),('swift-6.4.0-RELEASE','024805abec6daa9cdda569fd736b9c7686dfd735'),('bootstrap_cmds-138','c71d2d72f48995baaea76148f61002e5299841de')]:
                check(repr(tag) in script)
                script=script.replace(repr(tag),repr(sha))
                print('tool revision',tag,sha,flush=True)
            setup.write_text(script)
            step('toolchain','sudo /usr/bin/python3 -u scripts/linux/setup-toolchain.py --package-manager none -j 4',core)
            step('verify-toolchain','/opt/unixnu-linux/llvm/bin/clang --version && /opt/unixnu-linux/CommandLineTools/usr/bin/ld -v',core,optional=True)
        bs=run('bootstrap',297,309,core,make=True)
        def refresh():
            if meta.exists():
                for line in meta.read_text().splitlines():
                    k,_,v=line.partition('=')
                    if k in ('UKE_BS_DIR','UKE_OUT_DIR') and Path(v).resolve().is_relative_to(core.resolve()):
                        env[k]=v
        refresh()
        if bs and env.get('UKE_BS_DIR'):
            if variant=='d02':
                print('BEGIN storage',flush=True)
                integrate(core,board)
                import importlib.util
                module=importlib.util.spec_from_file_location('assembly',ROOT/'scripts/assembly.py')
                assembly=importlib.util.module_from_spec(module)
                module.loader.exec_module(assembly)
                assembly.instrument(core)
                print('END storage exit=0',flush=True)
                env['MUYU_TOUCH_PANEL']='tm'
                step('board','python3 -I -B "'+str(ROOT/'scripts/board.py')+'" board.toml',board)
                env.pop('MUYU_TOUCH_PANEL')
                step('contract-adjusted','python3 scripts/check-core-contract.py --core ../UniXNU --defconfig muyu-macos_defconfig',board)
                step('touch-test','xcrun clang -std=c11 -O2 NvtTouchCore.c Test/touch-core.c -o ../../touch-test && ../../touch-test',board/'drivers/NativeNovatekTouch')
            stage=run('target',314,361,core)
            refresh()
            if stage and env.get('UKE_OUT_DIR'):
                run('link-prelink',465,479,core,make=True)
                refresh()
        else:
            step('target-check','./unixnu defconfig muyu-macos_defconfig -D ../UniXNU-uke',core)
            step('tree-check','./unixnu tree -D ../UniXNU-uke',core)
    for folder in sorted(work.rglob('.git')):
        rel=folder.parent.relative_to(work)
        sha=subprocess.run(['git','-C',str(folder.parent),'rev-parse','HEAD'],capture_output=True,text=True,env=env).stdout.strip()
        if re.fullmatch('[0-9a-f]{40}',sha):
            print('revision',clean(str(rel)),sha)
    if failures:
        print('failed steps:',', '.join(failures),flush=True)
    check(not failures and 'UKE_OUT_DIR' in env)
    kernel=Path(env['UKE_OUT_DIR'])/'kernel/kernel.macho'
    check(kernel.resolve().is_relative_to(core.resolve()) and not kernel.is_symlink())
    import struct
    with kernel.open('rb') as f:
        magic,cpu,subtype=struct.unpack('<III',f.read(12))
    print('Mach-O cpu',cpu,'subtype',subtype&0xffffff,flush=True)
    check(magic==0xfeedfacf and cpu==0x0100000c)
    if not linux:
        check(step('architecture','xcrun lipo -info kernel.macho',kernel.parent))
    if variant=='d02':
        print('BEGIN assembly',flush=True)
        bundle=assembly.pack(kernel.parent.parent,work,dict(device=DEVICE,core=CORE,
            build=os.environ['GITHUB_SHA'],run=os.environ['GITHUB_RUN_ID'],
            attempt=os.environ['GITHUB_RUN_ATTEMPT'],cpu=os.uname().machine))
        print('END assembly exit=0',flush=True)
        return bundle
    shutil.copyfile(kernel,work/'kernel.macho')

def main():
    check(sys.platform in ('darwin','linux') and sys.argv[1] in ('stock','d02'))
    osname=sys.platform
    host={'arm64':'arm64','x86_64':'amd64'}[os.uname().machine]
    with tempfile.TemporaryDirectory() as td:
        work = Path(td)
        tool = work / 'tool.tar.gz'
        print('BEGIN age-verification', flush=True)
        quiet(['curl','-fsSL','--proto','=https','--proto-redir','=https','--retry','2',
               f'https://github.com/FiloSottile/age/releases/download/v1.4.0/age-v1.4.0-{osname}-{host}.tar.gz','-o',tool])
        check(digest(tool) == ('63d2f666efd5456eff86c956449ecb322f2b6eb6c5a5af4714ebb318650867cd' if osname=='linux' else MAC_AGE if host=='arm64' else '1e85787809b37cd1917f67029f47f47ee9c9940545beb1f60e08ee5feac3fade'))
        age = work / 'age-cli'
        with tarfile.open(tool) as t, age.open('xb') as f:
            member = t.getmember('age/age')
            check(member.isfile())
            shutil.copyfileobj(t.extractfile(member),f)
        age.chmod(0o700)
        env = {k:os.environ[k] for k in ('PATH','HOME','LANG','TMPDIR','DEVELOPER_DIR') if k in os.environ}
        print('END age-verification exit=0',flush=True)
        bundle=build(work,env,sys.argv[1])
        print('BEGIN encrypt',flush=True)
        try:
            seal(work,age,ROOT/'recipient.txt',ROOT/'sealed/kernel.tar.age',bundle)
        except Exception:
            print('END encrypt exit=1')
            raise
        print('END encrypt exit=0')

if __name__ == '__main__':
    try:
        main()
    except Exception as exc:
        import traceback
        for row in traceback.format_exception_only(type(exc),exc)[-50:]:
            print('> '+clean(row.strip()),flush=True)
        print('pipeline exit=1')
        sys.exit('Stopped. No artifact authorized.')
