"""Manual hosted macOS wrapper. Print only stage, pin, tool names and classified errors."""
import hashlib,os,platform,re,shutil,subprocess,sys,tarfile,tempfile
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
RECIPIENT="4d8ae2eeab74e0dc8ec6633ea7dcd648f7de2fee24867fbe11a1a41ed576a67d"
AGE={"arm64":"4df1e454ac5385da12332df159e74c1c834cd59aac80dc084d0dcac3a9ce4876",
     "amd64":"1e85787809b37cd1917f67029f47f47ee9c9940545beb1f60e08ee5feac3fade"}
def digest(path): return hashlib.sha256(path.read_bytes()).hexdigest()
def check(x):
    if not x: raise RuntimeError("check")
def run(label,*argv):
    print("BEGIN",label,flush=True)
    recent=[]
    with subprocess.Popen(argv,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,errors="replace") as proc:
        for line in proc.stdout:
            if re.fullmatch(r"stage: [A-Za-z0-9 ./_-]+\s*",line):
                print(line.strip(),flush=True)
            if re.search("error|failed|fatal|not found|missing|exception|denied|invalid|unexpected|mismatch|drift|requires|timeout|unable",line,re.I):
                terms=re.findall(r"\b(?:[45][0-9]{2}|error|failed|fatal|denied|invalid|missing|mismatch|drift|timeout|rustup|cargo|rustc|brew|git|network|tls|http|curl|checkout|fetch|age|codesign|bison|llvm|bridge|mesa|clang|linker|cmake|ninja|meson|python|pip|import|module|file|symbol|architecture|turnip|bundle|SDK|arm64e|unsupported|not found|undefined|hash|patch|xcrun|app|path|toolchain|No such file)\b",line,re.I)
                recent=(recent+[" ".join(terms[:14])])[-12:]
            loc=re.search(r'File "[^"]*/([A-Za-z0-9_-]+\.py)", line (\d+)',line)
            if loc and loc[1] in ("g_gpu.py","build-adreno-metal-plugin.py","build-boot-runtime.py","build-turnip-darwin.py","build-adreno-metal-bridge.py"):
                recent=(recent+[loc[1]+" "+loc[2]])[-12:]
        if proc.wait():
            for entry in recent: print("diagnostic",entry)
            raise RuntimeError(label)
    print("OK",label,flush=True)
def main():
    check(sys.platform=="darwin" and os.getenv("RUNNER_ENVIRONMENT")=="github-hosted")
    check(os.getenv("GITHUB_REF")=="refs/heads/upstream-G" and os.getenv("GITHUB_EVENT_NAME")=="workflow_dispatch")
    recipient=ROOT/"recipient.txt"
    check(not recipient.is_symlink() and digest(recipient)==RECIPIENT)
    out=ROOT/"sealed"
    out.mkdir()
    os.environ.update(HOMEBREW_NO_AUTO_UPDATE="1",HOMEBREW_NO_INSTALL_CLEANUP="1",GIT_TERMINAL_PROMPT="0")
    with tempfile.TemporaryDirectory() as tmp:
        work=Path(tmp)
        os.chdir(work)
        tools=["llvm","glslang","shaderc","spirv-tools","bison","flex","ninja","pkg-config"]
        if not shutil.which("rustup"): tools.append("rustup")
        run("tools","brew","install",*tools)
        prefix=Path(subprocess.check_output(["brew","--prefix"],text=True).strip())
        os.environ["PATH"]=os.pathsep.join([str(prefix/"opt"/p/"bin") for p in ("llvm","bison","flex","rustup")]+[str(Path.home()/".cargo/bin"),os.environ["PATH"]])
        run("rust","rustup","toolchain","install","1.98.0","--profile","minimal","--component","rust-src")
        run("rust-check","cargo","+1.98.0","--version")
        run("compile",sys.executable,"-u","-B","-I",str(ROOT/"scripts/g_gpu.py"))
        blob=work/"gpuaddon-base.bin"
        check(blob.is_file() and not blob.is_symlink() and blob.stat().st_nlink==1)
        sha=digest(blob)
        print("GPU SHA256",sha,flush=True)
        host={"x86_64":"amd64","arm64":"arm64"}[platform.machine()]
        tool=work/"age.tgz"
        run("age","curl","-fsSL","--retry","3","--proto","=https","--proto-redir","=https",
            "https://github.com/FiloSottile/age/releases/download/v1.4.0/age-v1.4.0-darwin-"+host+".tar.gz","-o",tool)
        check(digest(tool)==AGE[host])
        exe=work/"age-cli"
        with tarfile.open(tool) as src,exe.open("xb") as f:
            member=src.getmember("age/age")
            check(member.isfile())
            shutil.copyfileobj(src.extractfile(member),f)
        exe.chmod(0o700)
        sums=work/"SHA256SUMS"
        with sums.open("x") as f: f.write(sha+"  "+blob.name+"\n")
        with tarfile.open("gpu.tar","x") as tar:
            for file in (blob,sums):
                info=tarfile.TarInfo(file.name)
                info.size=file.stat().st_size
                with file.open("rb") as h: tar.addfile(info,h)
        check(digest(recipient)==RECIPIENT and digest(blob)==sha)
        run("seal",exe,"-R",recipient,"-o","gpu.age","gpu.tar")
        with open("gpu.age","rb") as f: check(f.readline(64)==b"age-encryption.org/v1\n")
        check(not any(out.iterdir()) and not out.is_symlink())
        shutil.copyfile("gpu.age",out/"gpu.tar.age")
if __name__=="__main__":
    try: main()
    except Exception as e:
        import traceback
        print("Stopped",type(e).__name__,[x.lineno for x in traceback.extract_tb(e.__traceback__) if x.filename==__file__])
        sys.exit(1)
