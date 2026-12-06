"""Bounded disk-backed local trial archives and exact exported-log cleanup."""
import json
import stat
import zipfile
from pathlib import Path
from uuid import UUID

CHUNK=1024*1024
MAX_UPLOAD=512*CHUNK
MAX_HEADER=64*1024
MAX_SOURCE=2*1024*CHUNK


def ident(value):
    if not isinstance(value,str) or str(UUID(value))!=value:
        raise ValueError("Invalid run identifier")
    return value


def regular(path):
    try:
        return stat.S_ISREG(path.lstat().st_mode)
    except FileNotFoundError:
        return False


def signature(path):
    s=path.stat()
    return (s.st_dev,s.st_ino,s.st_size,s.st_mtime_ns)


def copy_bytes(src,dst,n):
    while n:
        data=src.read(min(n,CHUNK))
        if not data:
            raise ValueError("Export source changed")
        dst.write(data)
        n-=len(data)


def complete_size(src):
    src.seek(0,2)
    end=src.tell()
    while end:
        start=max(0,end-CHUNK)
        src.seek(start)
        i=src.read(end-start).rfind(b"\n")
        if i>=0:
            return start+i+1
        end=start
    return 0


def scene_files(folder,runs=None):
    for name in ("session.json","cloud.json","voxels_demo.npz","pose.json","plan.json","job.log"):
        yield folder/name,False
    logs=sorted((p for p in folder.glob("beliefs-*.jsonl") if regular(p)),key=lambda p:p.stat().st_mtime_ns)
    for log in (logs[-8:] if runs is None else logs):
        manifest=folder/("trial-"+log.stem.removeprefix("beliefs-")+".json")
        if runs is not None:
            if not regular(manifest) or manifest.stat().st_size>CHUNK:
                continue
            try:
                source=json.loads(manifest.read_text()).get("camera",{}).get("source_id")
            except (ValueError,AttributeError,OSError):
                continue
            if source not in {"webcam:"+r for r in runs}:
                continue
        yield log,True
        yield manifest,True


class Export:
    def __init__(self,z):
        self.z=z
        self.remaining=MAX_SOURCE
        self.included=[]
        self.missing=[]
        self.cleanup=[]

    def add(self,path,name,deletable=False):
        if not regular(path):
            self.missing.append(name)
            return
        before=signature(path)
        with path.open("rb") as src:
            n=complete_size(src) if path.suffix==".jsonl" else before[2]
            if n>self.remaining:
                raise ValueError("Source logs exceed 2 GiB; export fewer trials")
            src.seek(0)
            with self.z.open(name,"w",force_zip64=True) as dst:
                copy_bytes(src,dst,n)
        self.remaining-=n
        self.included.append(name)
        # Never delete growing or partially written logs.
        if deletable and n==before[2] and signature(path)==before:
            self.cleanup.append((path,before))

    def manifest(self,**kwargs):
        self.z.writestr("bundle.json",json.dumps(dict(included=self.included,missing=self.missing,**kwargs)))


def diagnostics(output,folder,run):
    with zipfile.ZipFile(output,"w",compression=zipfile.ZIP_DEFLATED,compresslevel=3) as z:
        e=Export(z)
        for path,_ in scene_files(folder):
            e.add(path,path.name)
        e.manifest(schema="peekabot-debug-bundle/2",run=run,included_trials=sum(n.startswith("beliefs-") for n in e.included))


def trial_archive(upload,output,scene_root,episode_root):
    with upload.open("rb") as src,zipfile.ZipFile(output,"w",compression=zipfile.ZIP_DEFLATED,compresslevel=3) as z:
        raw=src.readline(MAX_HEADER+1)
        if len(raw)>MAX_HEADER or not raw.endswith(b"\n"):
            raise ValueError("Invalid archive header")
        h=json.loads(raw)
        if not isinstance(h,dict) or h.get("schema")!="peekabot-export/1":
            raise ValueError("Invalid archive schema")
        records,files=h.get("recordings"),h.get("files")
        if not isinstance(records,list) or not 1<=len(records)<=64 or not isinstance(files,list) or len(files)>1024:
            raise ValueError("Invalid archive manifest")
        groups={}
        for r in records:
            if not isinstance(r,dict):
                raise ValueError("Invalid recording")
            n=r.get("recording")
            if type(n)is not int or not 1<=n<=1000000 or n in groups:
                raise ValueError("Invalid recording number")
            groups[n]=(ident(r["scene_run"]) if r.get("scene_run") else None,ident(r["camera_run"]) if r.get("camera_run") else None)
        e=Export(z)
        total=0
        for i,f in enumerate(files,1):
            if not isinstance(f,dict):
                raise ValueError("Invalid recording file")
            n,kind,ext,size=(f.get(k) for k in ("recording","kind","ext","size"))
            if type(n)is not int or n not in groups or (kind,ext) not in (("ui","jsonl"),("replay","webm"),("replay","mp4"),("screen","webm"),("screen","mp4"),("segments","json")) or type(size)is not int or not 0<size<=MAX_UPLOAD:
                raise ValueError("Invalid recording file")
            total+=size
            if total>MAX_UPLOAD-MAX_HEADER:
                raise ValueError("Browser recordings exceed export limit")
            name=f"recording-{n:04d}/{kind}-{i:04d}.{ext}"
            info=zipfile.ZipInfo(name)
            info.compress_type=zipfile.ZIP_DEFLATED if ext in ("jsonl","json") else zipfile.ZIP_STORED
            with z.open(info,"w",force_zip64=True) as dst:
                copy_bytes(src,dst,size)
            e.included.append(name)
        if src.read(1):
            raise ValueError("Unexpected archive payload")
        for camera in sorted({c for _,c in groups.values() if c}):
            name=f"browser-{camera}.system.jsonl"
            e.add(Path(episode_root)/name,"inference/"+name,True)
        for scene in sorted({s for s,_ in groups.values() if s}):
            folder=Path(scene_root)/scene
            if folder.is_symlink() or not folder.is_dir():
                e.missing.append("scene/"+scene)
                continue
            matches={c for s,c in groups.values() if s==scene and c}
            sources=list(scene_files(folder,matches))
            if not any(p.name.startswith("beliefs-") for p,_ in sources):
                e.missing.append("scene/"+scene+"/matching spatial trials")
            for p,deletable in sources:
                e.add(p,"scene/"+scene+"/"+p.name,deletable)
        e.manifest(schema="peekabot-trial-archive/1",recordings=records,
                   notes="Scene pose/plan/job are latest snapshots; trial manifests contain initial settings. Missing entries are explicit.")
        return e.cleanup


def clear_exported(entries):
    removed=0
    retained=0
    snapshots=dict(entries)
    for path,before in entries:
        if path.name.startswith("trial-") and path.suffix==".json":
            belief=path.with_name("beliefs-"+path.stem.removeprefix("trial-")+".jsonl")
            if belief not in snapshots or regular(belief):
                retained+=1
                continue
        if not regular(path):
            continue
        if signature(path)!=before:
            retained+=1
            continue
        path.unlink()
        removed+=1
    return dict(removed=removed,retained=retained)
