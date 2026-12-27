from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace as N
from contextlib import redirect_stderr
from io import StringIO
import unittest
from automatic_call import normalize,evaluate_words,detect_call,effective_timing


def segment(words):return N(words=words,no_speech_prob=.01,avg_logprob=-.2)
def word(name='Deniz!',a=.4,b=1.1,p=.95):return N(word=name,start=a,end=b,probability=p)


class AudioTests(unittest.TestCase):
    def test_explicit_audio_device_and_cuda_failure_never_retry_cpu(self):
        with TemporaryDirectory() as root:
            path=Path(root)
            for f in ('model.bin','config.json','tokenizer.json'):(path/f).touch()
            for device,compute in [('cuda','int8_float16'),('cpu','int8')]:
                calls=[]
                def factory(*a,**kw):
                    calls.append(kw)
                    return N(model=N(device=device,compute_type='int8_float32' if device=='cpu' else compute),
                        transcribe=lambda *a,**k:(iter([segment([word()])]),None))
                result=detect_call('video',path,7,factory,device=device)
                self.assertEqual(result['status'],'accepted')
                self.assertEqual(len(calls),1)
                self.assertEqual(calls[0],dict(device=device,compute_type=compute,cpu_threads=4,local_files_only=True))
                self.assertEqual(result['runtime']['device'],device)
                self.assertEqual(result['runtime']['computeType'],'int8_float32' if device=='cpu' else compute)
            for failure in ('load','generator','fallback'):
                calls=[]
                def broken(*a,**kw):
                    calls.append(kw)
                    if failure=='load':raise RuntimeError('CUDA DLL missing')
                    def segments():raise RuntimeError('CUDA inference failed');yield None
                    return N(model=N(device='cpu' if failure=='fallback' else 'cuda',compute_type='int8_float16'),
                        transcribe=lambda *a,**k:(segments(),None))
                log=StringIO()
                with redirect_stderr(log):result=detect_call('video',path,7,broken,device='cuda')
                self.assertEqual(result['code'],'audio_cuda_failed')
                self.assertEqual(len(calls),1)
                self.assertIn('no CPU fallback',log.getvalue())
                self.assertIsNone(effective_timing(result,None,None)['startS'])

    def test_three_core_files_load_offline_without_preprocessor_config(self):
        with TemporaryDirectory() as root:
            path=Path(root)
            for f in ('model.bin','config.json','tokenizer.json'):(path/f).touch()
            self.assertFalse((path/'preprocessor_config.json').exists())
            calls=[]
            def factory(model_path,**kwargs):
                calls.append(model_path)
                self.assertTrue(kwargs['local_files_only'])
                return N(transcribe=lambda *a,**k: (iter([segment([word()])]),None))
            result=detect_call('video',path,7,factory)
            self.assertEqual(calls,[str(path)])
            self.assertEqual(result['status'],'accepted')
            for filename in ('model.bin','config.json','tokenizer.json'):
                with self.subTest(missing=filename):
                    (path/filename).unlink()
                    result=detect_call('video',path,7,factory)
                    self.assertEqual(result['code'],'audio_not_configured')
                    self.assertEqual(len(calls),1)
                    (path/filename).touch()
    def test_same_turkish_exact_name_normalisation(self):
        self.assertEqual(normalize(' DENİZ! '),'deniz')
        r=evaluate_words([segment([word()])],7)
        self.assertEqual((r['status'],r['startS'],r['endS']),('accepted',.4,1.1))
    def test_missing_ambiguous_low_confidence_do_not_create_times(self):
        for words,status in [([word('Denizli')],'not_found'),([word(),word()],'ambiguous'),([word(p=.79)],'low_confidence'),([word(b=9)],'low_confidence')]:
            r=evaluate_words([segment(words)],7)
            self.assertEqual(r['status'],status);self.assertIsNone(r['startS']);self.assertIsNone(r['endS'])
    def test_local_only_and_generator_failure_is_nonfatal(self):
        with TemporaryDirectory() as root:
            path=Path(root)
            for f in ('model.bin','config.json','tokenizer.json','preprocessor_config.json'):(path/f).touch()
            def factory(*args,**kw):
                self.assertTrue(kw['local_files_only'])
                class Model:
                    def transcribe(self,*a,**k):
                        def broken():raise RuntimeError('controlled');yield None
                        return broken(),None
                return Model()
            self.assertEqual(detect_call('video',path,7,factory)['status'],'failed')
        self.assertEqual(detect_call('video',None,7)['status'],'unavailable')
    def test_requested_name_and_cpu_runtime(self):
        result=evaluate_words([segment([word('Ece')])],7,name='Ece')
        self.assertEqual(result['status'],'accepted')
        self.assertEqual(result['name'],'Ece')
        self.assertEqual(evaluate_words([segment([word('Deniz')])],7,name='Ece')['status'],'not_found')
        audio=detect_call('video',None,7,name='Ece')
        self.assertIsNone(audio['runtime']['device'])
        self.assertEqual(audio['runtime']['requestedDevice'],'cpu')
        self.assertEqual(effective_timing(audio,.2,.8)['name'],'Ece')

    def test_manual_precedence_and_unknown_stays_null(self):
        audio=evaluate_words([],7)
        self.assertEqual(effective_timing(audio,.2,.8)['source'],'manual_user_input')
        self.assertIsNone(effective_timing(audio,None,None)['startS'])


if __name__=='__main__':unittest.main()
