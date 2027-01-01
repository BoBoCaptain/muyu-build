import json,os,re,sys,tomllib
from pathlib import Path

def require(test):
    if not test:
        raise ValueError('board mismatch')

def adapt(src):
    before=tomllib.loads(src)
    original=before['payload']
    retired={'RamBlock','VirtioMmioBlock'}
    selected=before['components']['include']
    require(retired.issubset(selected))
    require(not any('component:'+item in before['kernel']['archives'] for item in retired))
    for item in sorted(retired):
        src=src.replace('"'+item+'", ','',1)
    after=tomllib.loads(src)
    require(after['components']['include']==[x for x in selected if x not in retired])
    require('VirtioMmioConsole' in after['components']['include'])
    require(any(x.startswith('build-sheng-source-storage.py ') for x in after['kernel']['archives']))
    require(original['adt']['owned_memory_size']=='0x100000000')
    args=original['kernel_args']
    require(all(args.count(s)==1 for s in ['touch=4','backlight=0','edge-prime-cpu=6','native-source-storage=0','native-ufs-root=0','data-persist=0']))
    require('disable-watchdogd=1' not in args and 'uke-stall-off=1' not in args)
    require(original['adt']['cpu_regs']=='0,0x100,0x300,0x400,0x500,0x600,0x700')
    remove={'disable-watchdogd','-no_slto_panic','uke-stall-off','no-lc','cs-lazy','pmgr','aks','aks-sls'}
    force={'touch':'4','backlight':'0','adsp':'0','ethernet':'0','uke-wifi':'0','bluetooth':'0','keyboard':'0','native-source-storage':'0','native-ufs-root':'0','data-persist':'0','log':'0','sheng-log':'0'}
    filtered=[]
    for arg in args:
        key=arg.split('=')[0]
        if key not in remove:
            filtered.append(key+'='+force[key] if key in force else arg)
    require(len(filtered)==len({s.split('=')[0] for s in filtered}))
    require(all(filtered.count(k+'='+v)==1 for k,v in force.items()))
    src=src[:src.index('kernel_args = [')]+'kernel_args = '+json.dumps(filtered)+'\ntext_fixups = []\n\n'+src[src.index('[payload.adt]'):]
    src=re.sub(r'(?m)^owned_memory_size = .*$', 'owned_memory_size = "0x100000000"',src)
    src=re.sub(r'(?m)^persistent_data = .*$', 'persistent_data = false',src)
    final=tomllib.loads(src)['payload']
    require(final['kernel_args']==filtered and final['text_fixups']==[])
    require(final['adt']['owned_memory_size']=='0x100000000' and final['adt']['persistent_data'] is False)
    require(final['adt']['packed_data_ramdisk'] is True)
    return src

if __name__=='__main__':
    require(os.environ.get('MUYU_TOUCH_PANEL')=='tm')
    path=Path(sys.argv[1])
    path.write_text(adapt(path.read_text()))
