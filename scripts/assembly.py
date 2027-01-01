"""Capture prelink inputs for the encrypted D02 bundle only."""
from pathlib import Path
import hashlib,json,subprocess,shutil,re,tarfile
def require(ok):
    if not ok: raise ValueError('assembly check failed')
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
    updated=src.replace(marker,body+marker)
    compile(updated,'kernel.py','exec')
    p.write_text(updated,'utf8')

def check_symbols(symbols):
    for tag in ('firmware','sqe_firmware','zap'):
        name='_native_adreno_'+tag+'_image'
        for suffix in ('','_size'):
            require(symbols.count(name+suffix)==1)

def pack(out,work,versions):
    root=out/'kernel'
    native=root/'native.macho'
    files={'native.macho':native,'kernel.macho':root/'kernel.macho','assembly.json':root/'assembly.json','hardware.dtb':out/'device-tree/hardware.dtb'}
    for p in files.values():
        require(p.resolve().is_relative_to(out.resolve()) and not p.is_symlink() and p.is_file() and p.stat().st_size>0)
    obj=json.loads(files['assembly.json'].read_text())
    require(obj['native_sha256']==digest(native))
    require(all(obj['argv'].count(x)==1 for x in ['$NATIVE','$CACHE','$TOOL','$OUTPUT']))
    require(all(not x.startswith('/') and not re.search(r'[\\/](Users|home)[\\/]',x) for x in obj['argv']))
    require(all(re.fullmatch('[a-f0-9]{40}',versions[k]) for k in ('device','core','build')))
    require(re.fullmatch('[0-9]+',versions['run']) and versions['cpu'] in ('arm64','x86_64'))
    symbols=subprocess.check_output(['xcrun','nm','-j','-U',native],text=True).splitlines()
    check_symbols(symbols)
    raw=native.read_bytes()
    for role in ('GMU','SQE','ZAP'):
        require(raw.count(('UKEFW_'+role+'_SLOT0\0').encode())==1)
    files['versions.json']=work/'versions.json'
    files['versions.json'].write_text(json.dumps(versions,sort_keys=True))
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
