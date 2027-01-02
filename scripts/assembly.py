"""Capture prelink inputs for the encrypted D02 bundle only."""
from pathlib import Path
import hashlib,json,subprocess,shutil,re,tarfile
def ld_lines(path):
    # ld can emit raw literal bytes. Escape invalid bytes without losing the record.
    raw=path.read_bytes()
    lines=raw.decode('utf8','backslashreplace').split('\n')
    return [re.sub(r'[\x00-\x08\x0b-\x1f\x7f-\x9f\u2028\u2029]',lambda m:ascii(m[0])[1:-1],x.rstrip('\r')) for x in lines]
def require(ok):
    if not ok: raise ValueError('assembly check failed at line %d' % __import__('sys')._getframe(1).f_lineno)
def digest(path):
    h=hashlib.sha256()
    with path.open('rb') as f:
        for part in iter(lambda:f.read(1048576),b''):h.update(part)
    return h.hexdigest()

def instrument(core):
    p=core/'scripts/unixnu/kernel.py'
    src=p.read_text('utf8')
    marker="            run(command + ['--output', candidate], cwd=ctx.tree, log_file=ctx.logs / 'prelink.log')"
    require(src.count(marker)==1)
    body="""            from .devicetree import compile_hardware
            compile_hardware(ctx)
            argv = [str(x) for x in command + ['--output', candidate]]
            names = {str(kernel): '$NATIVE', str(cache): '$CACHE', str(candidate): '$OUTPUT', str(ctx.tree / spec['tool']): '$TOOL'}
            record_inputs = {'argv': [names.get(x,x) for x in argv], 'cwd':'$TREE',
                             'cache_sha256':sha256_file(cache),'tool_sha256':sha256_file(ctx.tree / spec['tool']),
                             'native_sha256':sha256_file(kernel),'adt_input':{k:ctx.board[k] for k in ('payload','adt')}}
            (output.parent / 'assembly.json').write_text(json.dumps(record_inputs))
            shutil.copyfile(kernel, output.parent / 'native.macho')
"""
    final="    build_archives(ctx, env)\n"
    require(src.count(final)==1)
    hook="""    link_map=ctx.tree / 'd02-final.map'
    if link_map.exists():
        raise ValueError('stale link map')
    env['XNU_EXTRA_LD_ARCHIVES']=env.get('XNU_EXTRA_LD_ARCHIVES','')+' -Wl,-map,'+str(link_map)
"""
    updated=src.replace(final,final+hook).replace(marker,body+marker)
    compile(updated,'kernel.py','exec')
    p.write_text(updated,'utf8')

def check_symbols(symbols):
    for tag in ('firmware','sqe_firmware','zap'):
        name='_native_adreno_'+tag+'_image'
        for suffix in ('','_size'):
            require(symbols.count(name+suffix)==1)

def check_touch_slot(raw):
    marker=b'UKEFW_TCH_SLOT0\x00'
    require(raw.count(marker)==1)
    require(raw.startswith(marker.ljust(245760,b'\x00'),raw.index(marker)))

def link_evidence(out, native):
    """Keep final ld object indices. Input lists are supplementary, not a live-object verdict."""
    tree=out/'tree'
    src=tree/'d02-final.map'
    require(src.is_file() and not src.is_symlink() and 0<src.stat().st_size<256*1024*1024)
    image=tree/'build/xnu/ios-obj/DEVELOPMENT_ARM64_BCM2837/mach.development.bcm2837.unstripped.noctf'
    require(digest(image)==digest(native))
    lines=ld_lines(src)
    require(sum(x.startswith('# Path:') for x in lines)==1 and '# Object files:' in lines and '# Symbols:' in lines)
    objects={}
    normalized=[]
    section=False
    def base(x):
        x=x.strip()
        # ld-prime path may be lib.a[23](member.o) or lib.a(member.o)
        m=re.fullmatch(r'(.*\.a(?:\[\d+\])?)\((.+)\)',x)
        if m:return Path(m[1]).name+'('+Path(m[2]).name+')'
        return Path(x).name
    for line in lines:
        if line.startswith('# Path:'):
            target=base(line[7:])
            require(target.startswith('mach.development.bcm2837'))
            line='# Path: '+target
        if line.startswith('# '):section=line=='# Object files:'
        if section and not line.startswith('#') and line.strip():
            m=re.fullmatch(r'\s*\[\s*(\d+)\]\s+(.+)',line)
            require(m is not None)
            i=int(m[1])
            require(i not in objects)
            objects[i]=base(m[2])
            line='[{:3d}] {}'.format(i,objects[i])
        # Also redact embedded literals, including single-component paths and spaces.
        line=re.sub(r'/(?:Users|home|private/var|Volumes|var/folders|tmp)/[^\n]*','<build>',line)
        normalized.append(line)
    require(not any('d02-layout-only' in x for x in lines))
    require(any('JUsb.o' in x for x in objects.values()))
    live='\n'.join(lines).split('# Symbols:\n',1)[1].split('# Dead Stripped Symbols:',1)[0]
    for name in ('_d02_usb_armed','_d02_usb_log_char','_j_log'):
        hits=re.findall(r'^0x\w+\s+(0x\w+)\s+\[\s*(\d+)\]\s+'+name+r'$',live,re.M)
        require(len(hits)==1 and 'JUsb.o' in objects[int(hits[0][1])])
        require(int(hits[0][0],16)>=(524288 if name=='_j_log' else 4))
    hook=re.findall(r'^0x\w+\s+0x\w+\s+\[\s*(\d+)\]\s+_d02_h_usb_next$',live,re.M)
    require(len(hook)==1 and 'ArmCpu.o' in objects[int(hook[0])])
    print('F32 H telemetry and J26 live hooks with 512 KiB log verified',flush=True)
    require(objects and any('d02_ufs_bind' in line for line in lines)
            and any('d02_ufs_read' in line for line in lines)
            and any('d02_ufs_window' in line for line in lines))
    files={}
    files['link.map']=out/'kernel/link.map'
    files['objects.txt']=out/'kernel/objects.txt'
    files['inputs.json']=out/'kernel/inputs.json'
    lists=[]
    objdir=image.parent
    for p in sorted(objdir.rglob('*.filelist')):
        if p.is_file() and not p.is_symlink() and p.stat().st_size<32*1024*1024:
            entries=[base(x) for x in ld_lines(p) if x.strip()]
            lists.append({'name':p.name,'entries':entries})
    archives=[]
    require((tree/'d02-final.inputs').is_file() and not (tree/'d02-final.inputs').is_symlink())
    for line in (tree/'d02-final.inputs').read_text().splitlines():
        if not line.startswith('-Wl,-force_load,'):continue
        p=Path(line.split(',',2)[2])
        if not p.is_absolute():p=tree/p
        if not p.is_file() or not p.resolve().is_relative_to(tree.resolve()) or p.suffix!='.a':continue
        members=subprocess.check_output(['xcrun','ar','-t',str(p)],text=True,errors='backslashreplace',stderr=subprocess.PIPE)
        archives.append({'name':p.name,'members':[base(x) for x in members.splitlines() if x.strip()]})
    record={'native_sha256':digest(native),'kernel_sha256':digest(native.parent/'kernel.macho'),
            'ld_objects':len(objects),'force_load_inputs':archives,'filelists':lists}
    for name,body in [('link.map','\n'.join(normalized)+'\n'),
                      ('objects.txt',''.join(f'{i}\t{x}\n' for i,x in objects.items())),
                      ('inputs.json',json.dumps(record,sort_keys=True))]:
        require(not re.search(r'/(?:Users|home|private/var|Volumes|var/folders|tmp)/',body))
        with files[name].open('x',encoding='utf8') as fp:fp.write(body)
        print(name,'SHA256',digest(files[name]),flush=True)
    print('LINK object rows',len(objects),'archives',len(archives),'filelists',len(lists),flush=True)
    return files


def pack(out,work,versions):
    root=out/'kernel'
    native=root/'native.macho'
    files={'native.macho':native,'kernel.macho':root/'kernel.macho','assembly.json':root/'assembly.json','hardware.dtb':out/'device-tree/hardware.dtb'}
    for p in files.values():
        require(p.resolve().is_relative_to(out.resolve()) and not p.is_symlink() and p.is_file() and p.stat().st_size>0)
    obj=json.loads(files['assembly.json'].read_text())
    require(obj['native_sha256']==digest(native))
    args=obj['adt_input']['payload']['kernel_args']
    require(not any(x.lstrip('-').split('=')[0]=='muyu-account' for x in args))
    require(not any(x.lstrip('-').split('=')[0] in ('no-lc','native-ufs-allow-unverified') for x in args))
    require(all(args.count(x)==1 for x in ('muyu-ro-root=1','native-source-storage=0','native-ufs-root=0','data-persist=0')))
    require(all(obj['argv'].count(x)==1 for x in ['$NATIVE','$CACHE','$TOOL','$OUTPUT']))
    require(all(not x.startswith('/') and not re.search(r'[\\/](Users|home)[\\/]',x) for x in obj['argv']))
    require(all(re.fullmatch('[a-f0-9]{40}',versions[k]) for k in ('device','core','build')))
    require(re.fullmatch('[0-9]+',versions['run']) and versions['cpu'] in ('arm64','x86_64'))
    symbols=subprocess.check_output(['xcrun','nm','-j','-U',native],text=True,errors='backslashreplace').splitlines()
    check_symbols(symbols)
    raw=native.read_bytes()
    check_touch_slot(raw)
    check_touch_slot(files['kernel.macho'].read_bytes())
    for role in ('GMU','SQE','ZAP'):
        require(raw.count(('UKEFW_'+role+'_SLOT0\0').encode())==1)
    files['versions.json']=work/'versions.json'
    files['versions.json'].write_text(json.dumps(versions,sort_keys=True))
    files.update(link_evidence(out,native))
    sums=''.join(digest(p)+'  '+name+'\n' for name,p in files.items())
    files['SHA256SUMS']=work/'SHA256SUMS'
    files['SHA256SUMS'].write_bytes(sums.encode())
    target=work/'bundle.tar'
    with tarfile.open(target,'x') as t:
        for name,p in files.items():
            meta=tarfile.TarInfo(name)
            meta.size=p.stat().st_size
            with p.open('rb') as f:t.addfile(meta,f)
    print('native SHA256',digest(native),flush=True)
    print('kernel SHA256',digest(files['kernel.macho']),flush=True)
    print('assembly SHA256',digest(target),flush=True)
    return target
