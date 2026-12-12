"""Konuşmacı tutarlılığı (seri üretim kalite kontrolü): SpeechBrain ECAPA (VoxCeleb) gömmeleri ile
aynı videonun farklı parçalarındaki konuşmaların aynı kişiye ait olup olmadığını ölçer.

Kullanım (komut satırı):
    python konusmaci.py VIDEO "etiket:bas:bit" ...      (etiketin ilk harfi grup, ör. 1_Deniz, 2_Kalemi)
Modül: benzerlik_matrisi(video, [(etiket, bas, bit), ...]) -> (etiketler, matris)
"""
import os
import sys

import numpy as np

MODEL_DIR = os.environ.get("ECAPA_DIR", "")   # speechbrain/spkrec-ecapa-voxceleb ağırlık klasörü
SR = 16000
_enc = None


def ses_yukle(video: str, sr: int = SR) -> np.ndarray:
    import av
    c = av.open(video)
    rs = av.AudioResampler(format="fltp", layout="mono", rate=sr)
    x = np.concatenate([r.to_ndarray()[0] for f in c.decode(audio=0) for r in rs.resample(f)])
    c.close()
    return x.astype(np.float32)


def _encoder():
    """ECAPA-TDNN'i hyperparams.yaml'daki ayarlarla doğrudan kurar ve yerel ağırlığı yükler
    (SpeechBrain'in Hugging Face indirme mekanizması atlanır; internet gerekmez)."""
    global _enc
    if _enc is None:
        if not MODEL_DIR or not os.path.isfile(os.path.join(MODEL_DIR, "embedding_model.ckpt")):
            raise SystemExit("ECAPA_DIR ortam değişkenine speechbrain/spkrec-ecapa-voxceleb klasörünü verin")
        import torch
        from speechbrain.lobes.features import Fbank
        from speechbrain.lobes.models.ECAPA_TDNN import ECAPA_TDNN
        from speechbrain.processing.features import InputNormalization
        dev = "cuda" if torch.cuda.is_available() else "cpu"
        model = ECAPA_TDNN(input_size=80, channels=[1024, 1024, 1024, 1024, 3072], kernel_sizes=[5, 3, 3, 3, 1],
                           dilations=[1, 2, 3, 4, 1], attention_channels=128, lin_neurons=192)
        model.load_state_dict(torch.load(os.path.join(MODEL_DIR, "embedding_model.ckpt"), map_location="cpu"))
        _enc = dict(fbank=Fbank(n_mels=80).to(dev), norm=InputNormalization(norm_type="sentence", std_norm=False).to(dev),
                    model=model.to(dev).eval(), dev=dev)
    return _enc


def gomme(x: np.ndarray) -> np.ndarray:
    import torch
    m = _encoder()
    with torch.no_grad():
        w = torch.from_numpy(x)[None].to(m["dev"])
        feats = m["fbank"](w)
        feats = m["norm"](feats, torch.ones(1, device=m["dev"]))
        v = m["model"](feats, torch.ones(1, device=m["dev"])).squeeze().float().cpu().numpy()
    return v / (np.linalg.norm(v) + 1e-9)


def benzerlik_matrisi(video, parcalar):
    x = ses_yukle(video)
    E = [gomme(x[int(a * SR):int(b * SR)]) for _, a, b in parcalar]
    return [p[0] for p in parcalar], np.array([[float(e1 @ e2) for e2 in E] for e1 in E])


def ozet(etiketler, M):
    """Grup içi (aynı parça) ve gruplar arası (farklı parça) kosinüs benzerliği."""
    ic = [M[i, j] for i in range(len(M)) for j in range(i + 1, len(M)) if etiketler[i][0] == etiketler[j][0]]
    ara = [M[i, j] for i in range(len(M)) for j in range(i + 1, len(M)) if etiketler[i][0] != etiketler[j][0]]
    return dict(grup_ici=float(np.mean(ic)) if ic else None, gruplar_arasi=float(np.mean(ara)) if ara else None,
                gruplar_arasi_min=float(np.min(ara)) if ara else None)


if __name__ == "__main__":
    video, specs = sys.argv[1], sys.argv[2:]
    parcalar = [(s.rsplit(":", 2)[0], float(s.rsplit(":", 2)[1]), float(s.rsplit(":", 2)[2])) for s in specs]
    et, M = benzerlik_matrisi(video, parcalar)
    print(" " * 22 + "".join(f"{e[:10]:>11}" for e in et))
    for i, e in enumerate(et):
        print(f"{e[:22]:22s}" + "".join(f"{M[i, j]:11.2f}" for j in range(len(et))))
    print(ozet(et, M))
