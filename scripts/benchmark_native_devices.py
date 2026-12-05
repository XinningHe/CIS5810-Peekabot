"""Actual local-model device/latency probe; no synthetic input or fallback."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
import json
import os
from pathlib import Path
import platform
import resource
import time
import numpy as np


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--image",required=True)
    p.add_argument("--person-crop",required=True)
    p.add_argument("--device",choices=["auto","cpu","mps","cuda"],default="auto")
    p.add_argument("--component",choices=["all","yolo","osnet","depth"],default="all")
    p.add_argument("--concurrent",action="store_true")
    p.add_argument("--repeats",type=int,default=20)
    p.add_argument("--output",required=True)
    p.add_argument("--osnet",default=".venv-runtime/models/osnet_x0_25_msmt17.pth")
    a=p.parse_args()
    if not 1<=a.repeats<=1000: p.error("repeats must be 1–1000")
    os.environ["PYTORCH_ENABLE_MPS_FALLBACK"]="0"
    import cv2, torch, torchvision
    from peekabot.depth.backend import checkpoint_hash
    device=a.device
    if device=="auto":
        device="mps" if torch.backends.mps.is_available() else ("cuda" if torch.cuda.is_available() else "cpu")
    def rgb(path):
        im=cv2.imread(path)
        if im is None: raise ValueError("Cannot read "+path)
        return cv2.cvtColor(im,cv2.COLOR_BGR2RGB)
    def sync():
        if device=="mps": torch.mps.synchronize()
        if device=="cuda": torch.cuda.synchronize()
    im,crop=rgb(a.image),rgb(a.person_crop)
    report=dict(device_requested=a.device,device_resolved=device,architecture=platform.machine(),
                torch=torch.__version__,torchvision=torchvision.__version__,
                mps_fallback=os.environ["PYTORCH_ENABLE_MPS_FALLBACK"],
                image_sha256=checkpoint_hash(a.image),crop_sha256=checkpoint_hash(a.person_crop),
                concurrent=a.concurrent,components={},failures={})
    jobs={}; modules={}; seen={}; handles=[]
    output=Path(a.output)
    if output.exists() or output.with_suffix(".npz").exists(): raise FileExistsError(output)
    names=["yolo","osnet","depth"] if a.component=="all" else [a.component]
    arrays={}
    for name in names:
        try:
            if name=="yolo":
                from peekabot.detector import DetectorConfig,YoloDetector
                cfg=DetectorConfig.from_yaml("configs/detector_baseline.yaml")
                cfg=replace(cfg,detector=replace(cfg.detector,device=device,half_precision=False))
                model=YoloDetector(cfg); modules[name]=model._model.model
                report["components"][name]={"checkpoint_metadata":dict(model.runtime_versions)}
                def call_yolo(m=model):
                    return np.array([[*x.bbox_xyxy,x.score,x.class_id] for x in m._run_predictor(im)],float).reshape(-1,6)
                jobs[name]=call_yolo
            elif name=="osnet":
                from peekabot.identity import TorchreidOSNetBackend
                model=TorchreidOSNetBackend(a.osnet,device=device)
                modules[name]=model._extractor.model
                report["components"][name]={"checkpoint_sha256":model.checkpoint_sha256}
                jobs[name]=lambda m=model:m.embed([crop])
            else:
                from peekabot.depth.backend import MetricBackend
                from peekabot.depth.contracts import Frame
                model=MetricBackend(device=device)
                modules[name]=model.model
                report["components"][name]={"checkpoint_sha256":model.checkpoint_id}
                jobs[name]=lambda m=model:m.infer(Frame("probe","image",0,time.perf_counter_ns(),"image",im)).z_m
            seen[name]=set()
            def hook(mod,inputs,n=name):
                for x in inputs:
                    if isinstance(x,torch.Tensor): seen[n].add(str(x.device))
            handles.append(modules[name].register_forward_pre_hook(hook))
            jobs[name]();sync()
            devices=sorted({str(v.device) for v in modules[name].parameters()})
            report["components"][name].update(parameter_devices=devices,forward_input_devices=sorted(seen[name]))
            if not devices or not seen[name] or any(x.split(":")[0]!=device for x in devices+list(seen[name])):
                raise RuntimeError("Requested device not verified by parameter and forward-input probes")
        except Exception as exc:
            report["failures"][name]=repr(exc);jobs.pop(name,None)
    timings={n:[] for n in jobs}
    def measured(n):
        try:
            t=time.perf_counter(); result=jobs[n](); sync()
            return n,result,(time.perf_counter()-t)*1000,None
        except Exception as exc:
            return n,None,None,repr(exc)
    start=time.perf_counter()
    with ThreadPoolExecutor(max_workers=max(1,len(jobs))) as pool:
        for _ in range(a.repeats):
            names=[n for n in jobs if n not in report["failures"]]
            results=list(pool.map(measured,names)) if a.concurrent else [measured(n) for n in names]
            for n,result,ms,error in results:
                if error: report["failures"][n]=error
                else: arrays[n]=result;timings[n].append(ms)
    elapsed=time.perf_counter()-start
    for n,ts in timings.items():
        if ts: report["components"][n].update(n=len(ts),p50_ms=float(np.percentile(ts,50)),p95_ms=float(np.percentile(ts,95)))
    report.update(elapsed_s=elapsed,aggregate_calls_per_s=sum(map(len,timings.values()))/max(elapsed,1e-9),
                  peak_rss_mb=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss/(1024**2 if platform.system()=="Darwin" else 1024))
    if device=="mps" and torch.backends.mps.is_available():
        report["mps_current_allocated_bytes"]=torch.mps.current_allocated_memory()
        report["mps_driver_allocated_bytes"]=torch.mps.driver_allocated_memory()
    for h in handles: h.remove()
    output.write_text(json.dumps(report,indent=2))
    np.savez_compressed(output.with_suffix(".npz"),**arrays)
    print(json.dumps(report,indent=2))
    if report["failures"]: raise SystemExit(1)


if __name__=="__main__":
    main()
