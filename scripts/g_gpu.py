"""GPU-only build entry for F's isolated hosted macOS job. No upload step."""
from pathlib import Path
import difflib, json, os, struct, subprocess, sys, zlib
DEVICE="83e837f353f249105f61619ca2f64ceee3ff79dd"
MESA="85fda3b36405bcaea8bffc64aa4f2651dc90770d"
TREE="b72ff1eb2138026ed6aba524770899faabf7d7c8"
MIRROR="https://chromium.googlesource.com/external/gitlab.freedesktop.org/mesa/mesa"
TRANSLATOR="87a869f7fc4b73265d4812c40d8cccb6a83c7b17"
PINS={
 ".":("UniXNU/UniXNU","4a9aab78c1f42c1819ad8e994da7743e4ad1e14a"),
 "drivers/Adreno740":("Allenwdk/Adreno735","712b83d4af7cbcac6b3f82f3da302720f91099c2"),
 "drivers/AdrenoMetal":("UniXNU/AdrenoMetal","a28c12ee2abee7ad6297c43f54a2629a6c3c33d1"),
 "drivers/GopFramebuffer":("UniXNU/GopFramebuffer","c24022f03d812b2d7637825fe3e91896d6bba100"),
 "kits/AdrenoPM4":("UniXNU/AdrenoPM4","282606b528b2595bc4274ea7490b62b323f35a5f"),
 ".cache/gpu-reference/metal2vulkan":("UniXNU/metal2vulkan",TRANSLATOR),
 ".cache/mesa-work":(MIRROR,MESA)}
NAME="NativeAdrenoMetal"
FILES={"Contents/MacOS/"+NAME,"Contents/MacOS/libvulkan_freedreno.dylib",
       "Contents/Info.plist","Contents/Resources/gpu-build.json","Contents/_CodeSignature/CodeResources"}
PREFIX="GPUBundles/"+NAME
def need(ok,label):
    if not ok: raise ValueError(label)
def run(*args,**kw):
    return subprocess.run(list(map(str,args)),check=True,**kw)
def read(*args):
    return run(*args,stdout=subprocess.PIPE,text=True).stdout.strip()
def checkout(path,url,sha):
    path.mkdir(parents=True,exist_ok=True)
    need(not any(path.iterdir()),"nonempty checkout")
    run("git","init","-q",path)
    run("git","-C",path,"fetch","-q","--depth=1","--no-tags",url,sha)
    run("git","-C",path,"checkout","-q","--detach","FETCH_HEAD")
    need(read("git","-C",path,"rev-parse","HEAD")==sha,"source mismatch")
def turnip(text):
    anchor="   if (info->chip_id == 0x43050a01)\n      device->dev_id.gpu_id = 740;\n"
    need(text.count(anchor)==1 and "0x43030b00" not in text.lower(),"Turnip anchor drift")
    return text.replace(anchor,anchor+"   else if (info->chip_id == 0x43030b00)\n      device->dev_id.gpu_id = 735;\n")
def include_flags(text):
    key="'-fstack-protector-strong']"
    need(text.count(key)==1,"compiler flags drift")
    return text.replace(key,key[:-1]+", '-DHAVE_DLFCN_H=1', '-D_DARWIN_C_SOURCE=1']")
def prepare():
    mesa=Path(".cache/mesa-work")
    pins=Path("scripts/data/adreno-compiler-inputs.json")
    cfg=json.loads(pins.read_bytes())
    tr=json.loads(Path("scripts/data/gpu-metal-vulkan-inputs.json").read_bytes())["translator"]
    need((cfg["mesa"]["commit"],cfg["mesa"]["tree"],cfg["mesa"]["mirror"],tr["commit"])==
         (MESA,TREE,MIRROR,TRANSLATOR),"manifest drift")
    need(read("git","-C",mesa,"rev-parse","HEAD^{tree}")==TREE,"Mesa tree mismatch")
    def apply(rel):
        path=Path(rel).resolve()
        need(path.is_relative_to(Path("patches/mesa").resolve()),"patch scope")
        run("git","-C",mesa,"apply",path)
    for rel in cfg["patches"]: apply(rel)
    need("0x43030b00" in (mesa/"src/freedreno/common/freedreno_devices.py").read_text().lower(),"unknown ID")
    unit="src/freedreno/vulkan/tu_knl_darwin.cc"
    old=(mesa/unit).read_text()
    new=turnip(old)
    rel="patches/mesa/turnip-muyu-a735.patch"
    delta=difflib.unified_diff(old.splitlines(True),new.splitlines(True),"a/"+unit,"b/"+unit)
    with open(rel,"x") as f: f.write(f"diff --git a/{unit} b/{unit}\n"+"".join(delta))
    apply(rel)
    need((mesa/unit).read_text()==new,"wrong Turnip mapping")
    cfg["patches"].append(rel)
    pins.write_text(json.dumps(cfg,indent=2)+"\n")
    p=Path("scripts/build-turnip-darwin.py")
    p.write_text(include_flags(p.read_text()))
def collect(bundle):
    result={}
    for f in bundle.rglob("*"):
        need(not f.is_symlink(),"bundle link")
        if f.is_dir(): continue
        rel=f.relative_to(bundle).as_posix()
        need(rel in FILES and f.is_file() and f.stat().st_nlink==1,"unexpected bundle member")
        result[PREFIX+".bundle/"+rel]=(0o755 if rel.startswith("Contents/MacOS/") else 0o644,f.read_bytes())
    need(len(result)==len(FILES),"missing bundle member")
    result[PREFIX+".publish"]=(0o644,b"1\n")
    return result
def pack(expected):
    # NGPUADD2 GPU subset. The general packer also adds a LaunchAgent when cache is absent.
    def aligned(x): return x+bytes(-len(x)%8)
    body=bytearray()
    for name,(mode,data) in expected.items():
        key=name.encode()+bytes(1)
        payload=zlib.compress(data,9)
        body.extend(struct.pack("<IIQQ",len(key),mode,len(data),len(payload)))
        body.extend(aligned(key))
        body.extend(aligned(payload))
    return struct.pack("<8sIIQ",b"NGPUADD2",len(expected),0,24+len(body))+body
def audit(blob,expected):
    need(len(blob)>=24,"short addon")
    magic,count,unused,size=struct.unpack_from("<8sIIQ",blob)
    need((magic,count,unused,size)==(b"NGPUADD2",6,0,len(blob)),"addon header")
    at=24
    left=dict(expected)
    for _ in range(count):
        n,mode,raw,compressed=struct.unpack_from("<IIQQ",blob,at)
        at+=24
        need(1<n<=160 and blob[at+n-1:at+n]==b"\0","path")
        path=blob[at:at+n-1].decode()
        need(path in left,"unexpected addon member")
        m,data=left.pop(path)
        need((mode,raw)==(m,len(data)),"metadata")
        need(not any(blob[at+n:at+((n+7)&~7)]),"path padding")
        at+=(n+7)&~7
        dec=zlib.decompressobj()
        content=dec.decompress(blob[at:at+compressed],raw+1)
        need(content==data and dec.eof and not dec.unused_data and not dec.unconsumed_tail,"payload")
        need(not any(blob[at+compressed:at+((compressed+7)&~7)]),"payload padding")
        at+=(compressed+7)&~7
    need(at==size and not left,"trailing bytes")
def main():
    need(sys.platform=="darwin" and os.getenv("GITHUB_ACTIONS")=="true" and
         os.getenv("RUNNER_ENVIRONMENT")=="github-hosted","hosted macOS only")
    need(sys.version_info[:2]==(3,13),"use Python 3.13")
    out=Path.cwd()/"gpuaddon-base.bin"
    need(not out.exists() and not out.is_symlink(),"new output only")
    root=Path.cwd()/"gpu-source"
    root.mkdir()
    os.chdir(root)
    os.environ.update(UNIXNU_PAGE_SIZE="4096",GIT_TERMINAL_PROMPT="0",PYTHONDONTWRITEBYTECODE="1")
    for folder,(repo,sha) in PINS.items():
        print("stage: source",folder,sha,flush=True)
        checkout(Path(folder),repo if repo==MIRROR else "https://github.com/"+repo+".git",sha)
    need(not Path(".cache/firmware").exists(),"unexpected firmware directory")
    print("stage: Mesa patches",flush=True)
    prepare()
    print("stage: plugin",flush=True)
    driver="""import importlib.util,sys
sys.path.insert(0,'scripts')
spec=importlib.util.spec_from_file_location('runtime','scripts/build-boot-runtime.py')
b=importlib.util.module_from_spec(spec)
spec.loader.exec_module(b)
b.build_plugin('macos27',4096)
"""
    run(sys.executable,"-c",driver)
    plugin=Path("build/adreno-metal-plugin-macos27").resolve()
    bundle=plugin/(NAME+".bundle")
    print("stage: verify",flush=True)
    for f in (bundle/"Contents/MacOS").iterdir():
        need(read("xcrun","lipo","-archs",f)=="arm64e","arm64e expected")
    for f in (bundle/"Contents/MacOS/libvulkan_freedreno.dylib",bundle):
        run("codesign","--verify","--strict",f)
    expected=collect(bundle)
    blob=Path("pending.bin")
    with blob.open("xb") as h: h.write(pack(expected))
    audit(blob.read_bytes(),expected)
    blob.rename(out)
    print("stage: verified GPU-only addon",flush=True)
if __name__=="__main__": main()
