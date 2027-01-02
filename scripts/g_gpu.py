"""GPU-only build entry for F's isolated hosted macOS job. No upload step."""
from pathlib import Path
import hashlib, shutil, tomllib, difflib, json, os, struct, subprocess, sys, zlib
DEVICE="83e837f353f249105f61619ca2f64ceee3ff79dd"
MESA="85fda3b36405bcaea8bffc64aa4f2651dc90770d"
TREE="b72ff1eb2138026ed6aba524770899faabf7d7c8"
MIRROR="https://chromium.googlesource.com/external/gitlab.freedesktop.org/mesa/mesa"
TRANSLATOR="87a869f7fc4b73265d4812c40d8cccb6a83c7b17"
PINS={
 ".":("yym108/UniXNU","bc3205393ccc6815a19c00a9d4c866a9aa9d5114"),
 ".cache/muyu":("yym108/UniXNU-muyu",DEVICE),
 "drivers/AdrenoMetal":("UniXNU/AdrenoMetal","a4f768f65f08cd7c1b1e33588a1d600774641049"),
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
    if sha==DEVICE:
        run("git","-C",path,"config","remote.origin.url",url)
        run("git","-C",path,"config","remote.origin.promisor","true")
        run("git","-C",path,"config","remote.origin.partialclonefilter","blob:none")
        run("git","-C",path,"fetch","-q","--filter=blob:none","--depth=1","--no-tags","origin",sha)
        run("git","-C",path,"sparse-checkout","set","--no-cone","/feeds.toml","/board.toml",
            "/drivers/Adreno740/*.h","/drivers/Adreno740/*.inc","/drivers/GopFramebuffer/*.h","/drivers/GopFramebuffer/*.inc")
    else:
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
def board_headers():
    device=Path(".cache/muyu")
    cfg=tomllib.loads((device/"board.toml").read_text(encoding="utf-8"))["gpu"]
    need(cfg["model"]=="Adreno735" and int(cfg["chip_id"],16)==0x43030b00,"unexpected GPU")
    feeds=(device/"feeds.toml").read_text(encoding="utf-8")
    need(PINS["drivers/AdrenoMetal"][1] in feeds and 'local = "drivers/Adreno740"' in feeds,"feed mismatch")
    for sub in ("drivers/Adreno740","drivers/GopFramebuffer"):
        dest=Path(sub)
        dest.mkdir(parents=True,exist_ok=True)
        need(not any(dest.iterdir()),"nonempty gitlink")
        for f in (device/sub).rglob("*"):
            if f.is_dir(): continue
            need(f.is_file() and not f.is_symlink() and f.suffix in (".h",".inc"),"unexpected driver input")
            target=dest/f.relative_to(device/sub)
            target.parent.mkdir(exist_ok=True,parents=True)
            shutil.copyfile(f,target)
    abi=Path("drivers/Adreno740/NativeAdrenoABI.h")
    need(hashlib.sha256(abi.read_bytes()).hexdigest()=="472d8e5ec9dc8029954a6c74a565bc1d48ecfafec506cbf1a3e4f4334a1ac687","ABI mismatch")
    print("stage: paired ABI verified",flush=True)
def bridge_text(text,series):
    need(len(series)==14 and all(x.startswith("%04d-"%i) and x.endswith(".patch") for i,x in enumerate(series,1)),"patch series mismatch")
    a=text.index("PATCHES = [")
    b=text.index("def git_tree(",a)
    need("0040-unixnu-runtime-on-development-555b13d5.patch" in text[a:b],"bridge anchor mismatch")
    text=text[:a]+"PATCHES = [ROOT / 'drivers/AdrenoMetal/bridge/patches' / n for n in "+repr(series)+"]\n\n"+text[b:]
    for anchor,change in (
        ("current = git_tree(['add', '-A'])","if states[-1] != 'bc325ab89dbc22fcd76acf113a61eb5cbe10057a': raise SystemExit('runtime tree mismatch')\ncurrent = git_tree(['add', '-A'])"),
        ("manifest = out / 'Cargo.toml'","ycbcr = out / 'ycbcr_convert.air'\nassemble_fixture(ROOT / 'drivers/AdrenoMetal/shaders/ycbcr_convert.ll', ycbcr)\nmanifest = out / 'Cargo.toml'"),
        ("env = dict(os.environ, NMB_RUNTIME_ID=", "env = dict(os.environ, NMB_COMPONENT_ID='"+PINS["drivers/AdrenoMetal"][1]+"', NMB_YCBCR_AIR=str(ycbcr), NMB_RUNTIME_ID=")):
        need(text.count(anchor)==1,"bridge source drift")
        text=text.replace(anchor,change)
    return text
def pair_runtime():
    root=Path("drivers/AdrenoMetal")
    need(TRANSLATOR in (root/"README.md").read_text(encoding="utf-8"),"frontend pin")
    meta=Path("scripts/data/gpu-metal-vulkan-inputs.json")
    spec=json.loads(meta.read_bytes())
    need(spec["translator"]["commit"]=="555b13d57e09bff70996a88cff64f1275256d5cf","original translator mismatch")
    tx=Path(".cache/gpu-reference/metal2vulkan")
    files={"README.md":"3a55bba6073a8e4f04aae8f9d5af3c0b6d52ca424c44614c63bd969fc411ca37",
           "Cargo.toml":"090d2566d14917532391d8b3c614825d4a38b4b8f86ec7bd0877072faadfccbd"}
    for f,sha in files.items(): need(hashlib.sha256((tx/f).read_bytes()).hexdigest()==sha,"translator mismatch")
    spec["translator"]=dict(repository="https://github.com/UniXNU/metal2vulkan",commit=TRANSLATOR,files=files)
    meta.write_text(json.dumps(spec,indent=2)+"\n")
    series=sorted(f.name for f in (root/"bridge/patches").glob("*.patch"))
    p=Path("scripts/build-adreno-metal-bridge.py")
    p.write_text(bridge_text(p.read_text(encoding="utf-8"),series))
def v15_memory(text):
    # Check the actual Darwin connection and enumeration paths, including both exits.
    field="device->has_cached_coherent_memory = !!(info->flags & NativeAdrenoDeviceCachedCoherent);"
    seq=("dw_open_connection(struct tu_instance *instance)",
         "kr = dw_call(NativeAdrenoMethodQuery, NULL, 0, &dw.params, sizeof(dw.params));",
         "if (kr == KERN_SUCCESS && dw.params.abi_version != NativeAdrenoAbiVersion)",
         "kr = kIOReturnUnsupported;", "if (kr == KERN_SUCCESS)",
         "kr = dw_call(NativeAdrenoMethodGetDeviceInfo, NULL, 0, &dw.info, sizeof(dw.info));",
         "if (kr != KERN_SUCCESS)", "return vk_startup_errorf(", "dw.open = true;", "return VK_SUCCESS;",
         "VkResult result = dw_open_connection(instance);","if (result != VK_SUCCESS)",
         "return result;", "const NativeAdrenoAbiDeviceInfo *info = &dw.info;",field,
         "result = tu_physical_device_init(device, instance);")
    at=0
    for item in seq:
        index=text.find(item,at)
        need(index>=0,"Darwin query order drift")
        at=index+len(item)
    need(text.count(field)==1,"Darwin memory anchor")
    return text.replace(field,"""device->has_cached_coherent_memory =
      !!(info->flags & NativeAdrenoDeviceCachedCoherent) ||
      !!(dw.params.flags & NativeAdrenoParamsOwnedCoherent);""")

V15_ROWS=r"""            const char *why = nmb_last_error();
            std::string detail = why ? why : "";
            const char prefix[] = "no bundled Vulkan device meets the runtime contract: ";
            if (detail.compare(0, 14, "native-metal: ") == 0) detail.erase(0, 14);
            if (detail.compare(0, sizeof(prefix) - 1, prefix) == 0) detail.erase(0, sizeof(prefix) - 1);
            if (detail.empty()) detail = "UNKNOWN";
            for (char &ch : detail)
                if (static_cast<unsigned char>(ch) < 32 || ch == 127) ch = ' ';
            // streamText takes 63 bytes. Leave nine for "68f2 1/6 ".
            std::string parts[6];
            unsigned count = 0;
            size_t at = 0;
            while (at < detail.size() && count < 6) {
                const bool cut = count == 5 && detail.size() - at > 54;
                size_t end = at + (cut ? 51 : 54);
                if (end > detail.size()) end = detail.size();
                while (end > at && end < detail.size() &&
                       (static_cast<unsigned char>(detail[end]) & 0xc0) == 0x80) --end;
                if (end == at) { parts[count++] = "..."; break; }
                parts[count++] = detail.substr(at, end - at);
                if (cut) parts[count - 1] += "...";
                at = end;
            }
            for (unsigned i = 0; i < count; ++i) {
                const std::string row = "68f2 " + std::to_string(i + 1) + "/" +
                                        std::to_string(count) + " " + parts[i];
                if (i == 0) streamText(*gpu, row.c_str());
                else {
                    auto *target = gpu;
                    dispatch_after(dispatch_time(DISPATCH_TIME_NOW, int64_t(i) * 4 * NSEC_PER_SEC),
                                   dispatch_get_global_queue(QOS_CLASS_UTILITY, 0),
                                   ^{streamText(*target, row.c_str());});
                }
            }"""
def v15_plugin(text):
    mark="            gpu->mark(0x68f2);"
    tail="""            char text[64];
            snprintf(text, sizeof text, "PUB no device: %.40s", nmb_last_error());
            streamText(*gpu, text);"""
    old=mark+"\n"+tail
    need(text.count(old)==1 and text.count(mark)==1,"68f2 anchor")
    return text.replace(old,mark+"\n"+V15_ROWS)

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
    need("0x43030b00" in (mesa/"src/freedreno/common/freedreno_devices.py").read_text(encoding="utf-8").lower(),"unknown ID")
    unit="src/freedreno/vulkan/tu_knl_darwin.cc"
    old=(mesa/unit).read_text(encoding="utf-8")
    new=v15_memory(turnip(old))
    rel="patches/mesa/turnip-muyu-a735.patch"
    delta=difflib.unified_diff(old.splitlines(True),new.splitlines(True),"a/"+unit,"b/"+unit)
    with open(rel,"x") as f: f.write(f"diff --git a/{unit} b/{unit}\n"+"".join(delta))
    apply(rel)
    need((mesa/unit).read_text(encoding="utf-8")==new,"wrong Turnip mapping")
    cfg["patches"].append(rel)
    pins.write_text(json.dumps(cfg,indent=2)+"\n")
    p=Path("scripts/build-turnip-darwin.py")
    p.write_text(include_flags(p.read_text(encoding="utf-8")))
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
    board_headers()
    pair_runtime()
    plugin_src=Path("drivers/AdrenoMetal/NativeAdrenoMetalPlugin.mm")
    plugin_src.write_text(v15_plugin(plugin_src.read_text(encoding="utf-8")),encoding="utf-8")
    print("stage: Mesa patches",flush=True)
    prepare()
    print("stage: V15 Darwin memory and 68f2 rows",flush=True)
    print("stage: plugin",flush=True)
    driver="""import importlib.util,sys
sys.path.insert(0,'scripts')
spec=importlib.util.spec_from_file_location('runtime','scripts/build-boot-runtime.py')
b=importlib.util.module_from_spec(spec)
spec.loader.exec_module(b)
b.build_plugin('macos27')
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
