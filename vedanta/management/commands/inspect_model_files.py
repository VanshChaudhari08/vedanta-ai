"""Inspect trusted application weights outside the web request/inference worker."""
import hashlib
import json
import os
import platform
import statistics
import tempfile
import time
from datetime import datetime,timezone
from pathlib import Path
from django.core.management.base import BaseCommand,CommandError
from vedanta.model_inspection import manifest_path


class Command(BaseCommand):
    help='Inspect local YOLO class metadata; optionally measure synthetic CPU prediction latency.'

    def add_arguments(self,parser):
        parser.add_argument('--benchmark',action='store_true')
        parser.add_argument('--runs',type=int,default=5)

    def handle(self,*args,**options):
        from vedanta import ai_engine
        from ultralytics import YOLO,__version__ as ultralytics_version
        import numpy as np
        import torch
        if not 3<=options['runs']<=30:raise CommandError('--runs must be between 3 and 30.')
        root=ai_engine.MODELS_DIR.resolve()
        records={};failures=[]
        torch.set_num_threads(min(4,os.cpu_count() or 1))
        for filename in ai_engine.discover_model_files():
            path=Path(filename).resolve()
            if not path.is_relative_to(root) or not path.is_file():continue
            name=path.relative_to(root).as_posix()
            try:
                stat=path.stat()
                model=YOLO(str(path))
                names=model.names
                classes=list(names.values()) if isinstance(names,dict) else list(names)
                record={'size':stat.st_size,'mtime_ns':stat.st_mtime_ns,
                    'sha256':hashlib.sha256(path.read_bytes()).hexdigest(),
                    'classes':[str(label) for label in classes],
                    'architecture':f'YOLO / {model.task}',
                    'inspected_at':datetime.now(timezone.utc).isoformat()}
                if options['benchmark']:
                    try:
                        image=np.zeros((640,640,3),dtype=np.uint8)
                        model.predict(source=image,imgsz=640,device='cpu',verbose=False,save=False)  # warm up
                        durations=[]
                        for _ in range(options['runs']):
                            start=time.perf_counter()
                            model.predict(source=image,imgsz=640,device='cpu',verbose=False,save=False)
                            durations.append((time.perf_counter()-start)*1000)
                        record['benchmark']={'median_ms':statistics.median(durations),
                            'mean_ms':statistics.mean(durations),'samples_ms':durations,
                            'runs':options['runs'],'warmups':1,'device':'cpu','threads':torch.get_num_threads(),
                            'input':'synthetic black image','width':640,'height':640,
                            'scope':'predict call including preprocessing and postprocessing; excludes loading',
                            'torch':torch.__version__,'ultralytics':ultralytics_version,
                            'platform':platform.platform(),'measured_at':datetime.now(timezone.utc).isoformat()}
                    except Exception as error:
                        failures.append(name+' benchmark: '+type(error).__name__)
                if path.stat().st_mtime_ns!=stat.st_mtime_ns or path.stat().st_size!=stat.st_size:
                    raise ValueError('Weight file changed during inspection')
                records[name]=record
                self.stdout.write(f'{name}: {len(classes)} class labels inspected')
            except Exception as error:
                failures.append(name+': '+type(error).__name__)
        target=manifest_path();target.parent.mkdir(parents=True,exist_ok=True)
        temporary=None
        try:
            with tempfile.NamedTemporaryFile(mode='w',encoding='utf-8',dir=target.parent,delete=False) as stream:
                temporary=stream.name
                json.dump({'version':1,'models':records},stream,ensure_ascii=False,indent=2)
            os.replace(temporary,target)
        finally:
            if temporary and os.path.exists(temporary):os.unlink(temporary)
        self.stdout.write(f'Inspection saved for {len(records)} model files.')
        if failures:raise CommandError('; '.join(failures))
