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


# Edits apply after the board patches. Exact source hashes guard every range.
OFFLINE_FILES = {
    "MinimalAppleSEPRegistry.c": "027b1747693d22f20d3ee58215d3acb01ea26417fabecbcbc8c1f736d6d6d5ce",
    "NativeLegacyDisplay.cpp": "bd1769f4a45930dbf6b537d8277f208d61502a799f8a264c2a40ade410511eee",
    "NativeAdrenoPublish.cpp": "4489acc64451611e5791e5bdeb7de336c4cf1c5680c9228744bdefc5d014c3e9",
    "UkeDpu9Sysctl.c": "bf045f95b36981faa8267b88e8ad0af60fe0fb959b8e902c8a21c21e71a7cefc",
    "UkeSleep.cpp": "cda196f57e3db0f113580346eb163a8e77cc1e9116cb3be6b8c5ecf5a599a328",
    "LegacyDisplayProbe.cpp": "40280c8f02024015636c84c758f4cfd33430ebb49e2f9a565695812daf2c5857",
    "CpuFreqProbe.cpp": "45010c4645e1d11f8632e0417d3401cda4abb97d34bcde8c7a8b4af745c944f0",
    "GpuPowerProbe.cpp": "12cbea67a19d60c2a1df0abcfd32bbeaa9de93812704d5a2383b0f33fb1d46fe",
    "TouchProbe.cpp": "b9cc7c856ac22a6fa1ff5d3a177372d8507d363a1d1bc9c4abc032903fe58e85",
    "UkeUsbBoard.cpp": "c71bade5a392244f312a9413bb0aff95505eae06210ed755ba0bbd80a7af571a",
    "build-macos27-legacy-display.py": "f1aa86dfa982742efe35958f51cc590a5306d25399a3f742d4494523ddc9483b"
}
def offline(board):
    drivers={'MinimalAppleSEPRegistry.c':'package/minimal-applesep','NativeAdrenoPublish.cpp':'drivers/Adreno740','NativeLegacyDisplay.cpp':'drivers/GopFramebuffer'}
    changes={
        'MinimalAppleSEPRegistry.c':[],
        'NativeAdrenoPublish.cpp':[(1223,1223),(1237,1238),(1248,1265)],
        'NativeLegacyDisplay.cpp':[(395,397)],
        'UkeDpu9Sysctl.c':[(39,61),(244,346),(348,490)],
        'UkeSleep.cpp':[(27,34),(40,46),(50,50),(153,153),(161,163),(193,202),
                        (206,214),(229,229),(261,264),(301,304),(319,319),(331,331)],
        'LegacyDisplayProbe.cpp':[(569,572),(575,575),(578,580),(587,587),(605,611),(674,674)],
        'CpuFreqProbe.cpp':[(46,46),(681,681)],
        'GpuPowerProbe.cpp':[(1842,1842),(1911,1912),(2113,2114),(2169,2176)],
        'TouchProbe.cpp':[(31,31),(738,738)],
        'UkeUsbBoard.cpp':[(5,6),(30,32),(1817,1832)],
        'build-macos27-legacy-display.py':[(1022,1085)]}
    for name,ranges in changes.items():
        path=board/drivers.get(name,'scripts' if name.endswith('.py') else 'package')/name
        src=path.read_text(encoding='utf8')
        if hashlib.sha256(src.encode()).hexdigest()!=OFFLINE_FILES[name]:
            raise ValueError('offline source mismatch: '+name)
        rows=src.splitlines(keepends=True)
        for start,end in ranges:
            rows[start-1:end]=['']*(end-start+1)
        if name=='UkeSleep.cpp':
            rows[152]=rows[160]='    return 0;\n'
            rows[172]=rows[172].replace('*messageArgument','*')
            rows[318]='        uke_sleep_power_is_blanked()) return false;\n'
        if name=='UkeUsbBoard.cpp':
            # No DP window. Fail before training or allocating slots, including on explicit requests.
            rows[29]='static constexpr bool d02ExternalWindow=false;\n'
            rows[30]='static uint32_t d02ExternalMapDenied(unsigned,const uint64_t *,unsigned){return 0;}\n'
            rows[1097]='        const uint32_t fsr = ~0u;\n'
            rows[1199]='        return false;\n'
            rows[1200]=''
            rows[1976]=rows[1976].replace('if (bytes ==','if (d02ExternalWindow && bytes ==')
            rows=[x.replace('!&uke_ufs_dpu_map_external','!d02ExternalWindow').replace('uke_ufs_dpu_map_external(', 'd02ExternalMapDenied(').replace('native_ufs_dpu_live(1)','~0u') for x in rows]
        if name=='TouchProbe.cpp':
            rows[737]='                    const bool lidClosed = false;\n'
        if name=='GpuPowerProbe.cpp':
            check(' bt(st=' in rows[2161] and rows[2167].rstrip().endswith(','))
            rows=[x.replace('if (&native_ufs_dpu_state || &native_legacy_direct)','if (&native_legacy_direct)').replace('smmu=%x flips=', 'flips=') if 'native_ufs_dpu_state' not in x or 'if (&native_ufs_dpu_state' in x else '' for x in rows]
            rows[2161]=rows[2161].split(' bt(st=')[0]+'\\n",\n'
            rows[2167]=rows[2167].rstrip()[:-1]+');\n'
        if name=='MinimalAppleSEPRegistry.c':
            # Static build without a bridge. Keep the upstream unsupported results.
            check(src.count('__attribute__((weak))')==3)
            rows=[x.replace('__attribute__((weak)) ', '') for x in rows]
        if name=='NativeAdrenoPublish.cpp':
            # No shared mapping lock. Treat any unexpected scanout as busy.
            rows[1247]='    (void)offset; (void)bytes;\n    return active[0].first ? active[0].first : ~uint64_t(0);\n'
        if name=='NativeLegacyDisplay.cpp':
            # No DPU mapping provider on this read-only board. Never arm scanout.
            rows[394]='static constexpr bool d02HasDpuWindow=false;\nstatic uint32_t d02RejectMap(unsigned,const uint64_t *,unsigned){return 0;}\n'
            rows[1685]='        if(mode<2 || !d02HasDpuWindow || !primary)return;\n'
            rows[1686]=''
            rows[2916]='           scan!=2 || pm!=1 || phase!=4 || !d02HasDpuWindow ||\n'
            rows[2917]='           !&uke_dpu9_pair_backing || !&uke_dpu9_pair_flush ||\n'
            rows=[x.replace('!&uke_ufs_dpu_map_external','!d02HasDpuWindow').replace('uke_ufs_dpu_map_external(', 'd02RejectMap(').replace('native_ufs_dpu_map(', 'd02RejectMap(') for x in rows]
        if name.endswith('.py'):
            check('remoteproc = device_kit' in rows[777] and 'if False:' in rows[778])
            rows[777]+="compile_cpp(remoteproc / 'Sm7675Scm.cpp', OUT / 'Sm7675Scm.o', ('-I', str(remoteproc), '-I', str(KITS)))\nextra_objects.append(OUT / 'Sm7675Scm.o')\n"
            check('sep_bridge.is_file()' in rows[1007] and 'sep_bridge.is_file()' in rows[1016])
            rows[1007]="    sep_reg_flags = ('-Oz', '-I', str(sep_dir))\n"
            rows[1016:1020]=['','','',"    print('MinimalAppleSEP: no optional storage bridge')\n"]
        data=''.join(rows)
        if name in drivers or name=='UkeUsbBoard.cpp':
            check(not re.search(r'\b(?:native|uke)_ufs_dpu_',re.sub(r'//[^\n]*','',data)))

        if name.endswith('.py'):
            check(data.count('if False:  # D02 offline profile')==3 and 'kb_enabled = False' in data)
            compile(data,name,'exec')
        else:
            check(not re.search(r'\b(?:vt_host_|vt_paravirt_|uke_iris_|uke_wifi_|nw_wifi_|native_wifi_|uke_keyboard_|native_keyboard_|native_bluetooth_|native_audio_|muyu_audio_|uke_bluetooth_|uke_audio_|uke_video_|sheng_adsp_|sheng_wifi_|uke_wpss_|native_adsp_|native_bt_|sheng_battery_)\w*',data))
            check(data.count('{')==data.count('}'))
        path.write_text(data,encoding='utf8')
        print('offline checked',name,flush=True)

def missing_symbols(lines):
    found=set()
    for line in lines:
        for pattern in (r'^\s*"(.+?)", referenced from:',r'(?:undefined symbol:|Undefined symbol:|undefined reference to)\s*[\x60\x27"]?(.+?)[\x27"]?\s*$'):
            m=re.search(pattern,line)
            if m:
                found.add(clean(m.group(1)))
                break
    return sorted(found)

def evidence(out):
    import json
    cfg=out/'.config'
    stamp=out/'xnu-inputs.json'
    order=out/'xnu-patches.list'
    if cfg.is_file():
        print('CONFIG-SHA256',digest(cfg),flush=True)
        for line in cfg.read_text().splitlines():
            if re.fullmatch(r'CONFIG_XNU_(?:NATIVE_UFS|SOURCE_STORAGE|OWNER_ROOT_TRUST|OWNER_ROOT_AUDIT|TRUST_CACHE_RUNTIME|BRINGUP_OWNER_CACHE|OWNER_CACHE_MOUNT|VERIFIED_ROOT_PROBE)=[yn01]',line):
                print('CONFIG-CHECK',line,flush=True)
    if stamp.is_file() and order.is_file():
        applied=json.loads(stamp.read_text())['patches']
        check(order.read_text().splitlines()==[x['path'] for x in applied])
        print('XNU-APPLIED',len(applied),flush=True)
        for i,item in enumerate(applied):
            name=Path(item['path']).name
            check(re.fullmatch(r'[a-zA-Z0-9_.+-]+\.patch',name) and re.fullmatch('[0-9a-f]{64}',item['sha256']))
            print('XNU-PATCH',i,clean(name),item['sha256'],flush=True)
    flags=set()
    for mode in (out/'tree/build/xnu').rglob('.owner-root-probe-mode'):
        m=re.fullmatch(r'([01]):([01]):([01])(?::[01])+',mode.read_text().strip())
        if m:flags.add(m.groups())
    for group in sorted(flags):
        print('XNU-STAMP probe audit trust',*group,flush=True)
    if not flags:print('XNU-STAMP UNKNOWN',flush=True)


def chained_imports(raw):
    # Diagnostic only: never change the image, its fixups or prelink validation.
    import struct
    u=struct.unpack_from
    magic,_,_,_,count,size=u('<6I',raw)
    check(magic==0xfeedfacf and 32+size<=len(raw))
    at=32
    for _ in range(count):
        cmd,length=u('<II',raw,at)
        check(length>=8 and at+length<=32+size)
        if cmd==0x80000034:
            check(length>=16)
            start,n=u('<II',raw,at+8)
            check(n>=28 and start+n<=len(raw))
            ver,_,table,pool,total,fmt,compression=u('<7I',raw,start)
            if not total:return []
            check(ver==compression==0 and fmt in (1,2,3))
            stride=(0,4,8,16)[fmt]
            check(28<=table and table+stride*total<=pool<n)
            imports=[]
            for i in range(total):
                word=u('<Q' if fmt==3 else '<I',raw,start+table+i*stride)[0]
                pos=start+pool+(word>>(32 if fmt==3 else 9))
                end=raw.index(b'\0',pos,start+n)
                name=raw[pos:end].decode('ascii')
                check(re.fullmatch(r'[a-zA-Z_.$][a-zA-Z0-9_.$]*',name))
                imports.append(name)
            return imports
        at+=length
    raise ValueError('no chained fixups command')

def link_report(out):
    native=out/'kernel/native.macho'
    if native.is_file():
        try:
            imports=chained_imports(native.read_bytes())
            print('LD-REPORT chained imports',len(imports),flush=True)
            for name in imports:
                print('LD-IMPORT '+clean(name),flush=True)
        except Exception:
            print('LD-REPORT chained imports UNKNOWN',flush=True)

    logs=sorted(out.rglob('kernel.log')) or sorted(out.parent.parent.rglob('kernel.log'))
    logs+=sorted(out.rglob('prelink.log'))
    if not logs:
        print('LD-REPORT unavailable',flush=True)
    for log in logs:
        with log.open(errors='replace') as f:
            detail=list(f)
            names=missing_symbols(detail)
        for line in detail:
            if names and re.search(r' in .+\.o\)\s*$',line):
                print('LD-REF '+clean(line.strip()),flush=True)
        print('LD-REPORT count',len(names),flush=True)
        for name in names:
            print('LD-MISSING '+name,flush=True)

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
    offline(board)
    for folder,source in ((core,'J-usb-core.patch'),(board,'J-usb-device.patch'),(board,'J26.patch'),(board,'J28.patch'),(board,'F31-cpu.patch'),(board,'F32-log.patch')):
        print('BEGIN',source,flush=True)
        for flags in (['--check'],[]):
            subprocess.run(['git','-C',str(folder),'apply','--whitespace=nowarn',*flags,str(scripts/source)],check=True)
        print('END',source,'exit=0',flush=True)
    check((board/'patches/xnu/series').read_text('utf8').splitlines().count('../xnu-12377/j-d02-usb-panic.patch')==1)
    series=(board/'patches/xnu/series').read_text('utf8').splitlines()
    early='../xnu-12377/j-d02-early-log.patch'
    check(series.count(early)==1 and series.index(early)==series.index('../xnu-12377/j-d02-usb-panic.patch')+1)
    additions=['F31-firmlinks.patch','d02-account.patch']
    series_path=board/'patches/xnu/series'
    check(series[-1]==early)
    for name in additions:
        entry='../xnu-12377/'+name
        dst=board/'patches/xnu-12377'/name
        check(entry not in series and not dst.exists() and not dst.is_symlink())
        shutil.copyfile(scripts/name,dst)
        series.append(entry)
    series_path.write_text('\n'.join(series)+'\n',encoding='utf8')
    print('F31 firmlinks and account v2 staged after USB, no account data',flush=True)
    check('d02_usb_log_char(c);' in (board/'patches/xnu'/early).read_text('utf8'))
    check('d02_usb_armed();' in (board/'drivers/ArmCpu/D02Runtime.inc').read_text('utf8'))
    # The non-bootable RELEASE layout reference links ArmCpu but omits source storage.
    ref=core/'scripts/build-fileset-release-reference.py'
    check(digest(ref)=='24cb62e5d7aae2a93b699e801f89b1aa2b6398f75d908024f0705c138a636e3d')
    original=ref.read_text('utf8')
    point="    (output/f'{mode}-command.json').write_text"
    check(original.count(point)==1)
    shim="""    # Comparison link only. Never add this file to an archive.
    glue=output/'d02-layout-only.c'
    glue.write_text('void d02_usb_request_stop(void){} void d02_usb_stop(void){} '
                    'void d02_usb_armed(void){} void d02_usb_log_char(char c){(void)c;} '
                    'int d02_usb_panic_ready(void){return 0;} void d02_usb_panic(const char *s){(void)s;}')
    ios=subprocess.check_output(['xcrun','--sdk','iphoneos','--show-sdk-path'],text=True).strip()
    subprocess.run(['xcrun','clang','-arch','arm64e','-mkernel','-isysroot',ios,'-c',
                    '-o',str(glue.with_suffix('.o')),str(glue)],check=True)
    idx=next(i for i,v in enumerate(args) if v.startswith('LD_KERNEL_ARCHIVES='))
    args[idx]+=' '+str(glue.with_suffix('.o'))
"""
    revised=original.replace(point,shim+point)
    compile(revised,'layout','exec')
    ref.write_text(revised,'utf8')
    cpu=board/'drivers/ArmCpu/ArmCpu.cpp'
    text=cpu.read_text('utf8')
    marker='static void configureBootSpiIpis (uintptr_t dist)\n{\n  const ml_topology_info_t *topology = ml_get_topology_info ();'
    check(text.count(marker)==1)
    guard="""
  // LIZ selects the matching ADT before signing. Never truncate a live topology.
  unsigned requested = 7, primeSlot = 6;
  PE_parse_boot_argn ("d02-cpus", &requested, sizeof (requested));
  PE_parse_boot_argn ("edge-prime-cpu", &primeSlot, sizeof (primeSlot));
  if ((requested != 4 && requested != 7) || topology->num_cpus != requested ||
      primeSlot != requested - 1) { panic ("D02: CPU profile mismatch"); }
  const unsigned expected[] = {0, 0x100, 0x300, 0x400, 0x500, 0x600, 0x700};
  for (unsigned j = 0; j < requested; ++j) {
    unsigned affinity = expected[j == requested - 1 ? 6 : j];
    if (topology->cpus[j].phys_id != affinity || ml_get_cpu_number (affinity) != static_cast<int> (j))
      panic ("D02: unexpected CPU affinity");
  }
"""
    cpu.write_text(text.replace(marker,marker+guard),'utf8')
    record="""  if [[ "$KERNEL_EXTRA_ARCHIVES" == *"d02-final.map"* ]]; then
    printf '%s\\n' $KERNEL_EXTRA_ARCHIVES > "$ROOT/d02-final.inputs"
  fi
"""
    for folder in (board,core):
        baseline=folder/'scripts/build-xnu-4k-baseline.sh'
        content=baseline.read_text('utf8')
        anchor='  EXTRA_MAKE_ARGS+=("LD_KERNEL_ARCHIVES=$KERNEL_EXTRA_ARCHIVES")'
        check(content.count(anchor)==1)
        baseline.write_text(content.replace(anchor,record+anchor),encoding='utf8')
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
                if not run('link-prelink',465,479,core,make=True):
                    link_report(Path(env['UKE_OUT_DIR']))
                evidence(Path(env['UKE_OUT_DIR']))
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
    if variant=='d02':
        import json
        patches=json.loads((Path(env['UKE_OUT_DIR'])/'xnu-inputs.json').read_text())['patches']
        for offset,name in [(-2,'F31-firmlinks.patch'),(-1,'d02-account.patch')]:
            entries=[x for x in patches if Path(x['path']).name==name]
            check(len(entries)==1 and entries[0]==patches[offset] and entries[0]['sha256']==digest(ROOT/'scripts'/name))
        print('F31 firmlinks and account v2 verified in order',flush=True)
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
