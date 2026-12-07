import json, os, tempfile, unittest
from pathlib import Path
from types import SimpleNamespace as N
from unittest.mock import patch
from stride4_tracking import Stride4Tracker, load_estimator, SOURCE_FILES
class CudaEvidenceTests(unittest.TestCase):
 def test_provider_absence_is_explicit_failure(self):
  with tempfile.TemporaryDirectory() as root:
   root=Path(root)
   for name in SOURCE_FILES:
    p=root/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_text('fixture')
   model=root/'model.onnx';model.write_bytes(b'fixture')
   fake=N(__file__=str(root/'estimators/hybrid_estimator.py'),CascadePnpRepNetStridedEstimator=lambda **kw:N(repnet=N(onnx_path=None)))
   ort=N(preload_dlls=lambda **kw:None,get_available_providers=lambda:['CPUExecutionProvider'])
   with patch.dict(os.environ,{'D01_REQUIRE_CUDA':'1'}),patch.dict('sys.modules',{'onnxruntime':ort}),patch('stride4_tracking.importlib.import_module',return_value=fake):
    with self.assertRaisesRegex(RuntimeError,'CPU fallback forbidden'):load_estimator(root,model)
 def test_profile_requires_cuda_nodes_and_real_calls(self):
  for calls,nodes,ok in [(0,1,False),(1,0,False),(2,3,True)]:
   with tempfile.TemporaryDirectory() as root:
    profile=Path(root)/'profile.json';profile.write_text(json.dumps([{'args':{'provider':'CUDAExecutionProvider'}}]*nodes))
    tracker=Stride4Tracker.__new__(Stride4Tracker);tracker.provenance={'requireCuda':True};tracker.repnet_calls=calls
    tracker.track=N(close=lambda:None);tracker.estimator=N(reset=lambda:None,repnet=N(session=N(end_profiling=lambda:str(profile))))
    if ok:tracker.close()
    else:
     with self.assertRaisesRegex(RuntimeError,'No actual CUDA'):tracker.close()
    self.assertEqual(json.loads((Path(root)/'cuda_evidence.json').read_text())['cudaNodes'],nodes)
