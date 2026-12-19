"""İnsan referanslı davranış analizi ve ses zamanlama doğruluk değerlendirme aracı (Adım E).

Mustafa'nın `research/d01/label_agreement.py` disiplinini tüm D01–D10 otonom analiz
çıktılarına (`video-analysis-1.0`) uyarlar:
  - Otomatik sistem çıktısı ASLA kendiliğinden yer gerçeği (ground truth) kabul edilmez.
  - `--evaluate` yalnızca `reviewed: true` ve dolu `reviewer` alanı olan, isteğe bağlı
    olarak video SHA-256 doğrulamasından geçen etiket dosyalarını puanlar.
  - Şu 3 doğruluk boyutunu birlikte ölçer:
      1. Ses / seslenme başlangıç zamanı hatası (ms): ham Whisper vs `call_onset` düzeltmesi
      2. Kart bazlı (D01–D10) Precision / Recall / Kaçırılan / Yanlış Kırmızı / Çekimserlik
      3. WP5 Genel Farkındalık (Yeşil / Sarı / Kırmızı / Değerlendirilemedi) 4×4 karışıklık matrisi

Kullanım:
  1) İnsan inceleme şablonu üret (otomatik çıktıyı yalnız `auto_suggestions` alanına koyar):
     python evaluate_accuracy.py --make-template --videos v1.mp4 v2.mp4 --output gt_template.json

  2) İnsan incelemesi (`reviewed: true`) tamamlandıktan sonra puanla:
     python evaluate_accuracy.py --evaluate --ground-truth gt.json --predictions preds_dir/ \
         --output-json report.json --output-md report.md
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import statistics
import sys
from pathlib import Path
from typing import Any, Optional

SCHEMA_VERSION = "accuracy-ground-truth-1.0"
VALID_CARD_STATUSES = {"observed", "not_observed", "uncertain", "not_assessable", "absent"}
VALID_WP5_LEVELS = ("green", "yellow", "red", "inconclusive")


def compute_sha256(path: str | Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def compute_wp5_level(payload: dict[str, Any]) -> str:
    """`backend/awareness_decision.js` WP5 deterministik karar kurallarının birebir Python karşılığı."""
    if isinstance(payload.get("overallLevel"), str) and payload["overallLevel"] in VALID_WP5_LEVELS:
        return payload["overallLevel"]

    scene = payload.get("scene") or {}
    findings = payload.get("findings") or []
    counts = {"observed": 0, "not_observed": 0, "uncertain": 0, "not_assessable": 0}
    for item in findings:
        st = item.get("status", "not_assessable")
        if st not in counts:
            st = "not_assessable"
        counts[st] += 1

    assessable = counts["observed"] + counts["not_observed"] + counts["uncertain"]
    scene_status = str(scene.get("status") or "unknown")
    scene_failed = scene_status in ("no_faces", "ambiguous_roles")

    if scene_failed and assessable == 0:
        return "inconclusive"
    if assessable == 0:
        return "inconclusive"
    if counts["not_observed"] > 0:
        return "red"
    if (
        counts["uncertain"] > 0
        or counts["not_assessable"] > 0
        or scene_status == "single_person_assumed_child"
    ):
        return "yellow"
    return "green"


def make_ground_truth_template(
    video_paths: list[str | Path],
    *,
    predictions_by_id: Optional[dict[str, dict[str, Any]]] = None,
    notes: str = "",
) -> dict[str, Any]:
    """İnsan incelemesi için boş yer-gerçeği şablonu oluşturur (`reviewed: false`)."""
    entries: list[dict[str, Any]] = []
    for raw_p in video_paths:
        p = Path(raw_p)
        vid_id = p.stem
        sha = compute_sha256(p) if p.is_file() else ""
        entry: dict[str, Any] = {
            "id": vid_id,
            "video_path": str(p),
            "video_sha256": sha,
            "expected_overall_level": None,
            "speech_stimuli": [],
            "cards": [],
            "notes": "",
        }
        if predictions_by_id and vid_id in predictions_by_id:
            pred = predictions_by_id[vid_id]
            entry["auto_suggestions_do_not_trust_blindly"] = {
                "predicted_overall_level": compute_wp5_level(pred),
                "speech_stimuli": [
                    {
                        "card": s.get("card_id") or s.get("card"),
                        "text": s.get("text"),
                        "start_s": s.get("start_s"),
                        "asr_start_s": s.get("asr_start_s"),
                        "onset_shift_ms": s.get("onset_shift_ms"),
                    }
                    for s in (pred.get("speech") or {}).get("stimuli") or []
                ],
                "findings": [
                    {
                        "code": f.get("code"),
                        "status": f.get("status"),
                        "start_s": f.get("start_s"),
                        "end_s": f.get("end_s"),
                        "latency_s": f.get("latency_s"),
                    }
                    for f in pred.get("findings") or []
                ],
            }
        entries.append(entry)

    return {
        "schema_version": SCHEMA_VERSION,
        "reviewed": False,
        "reviewer": "",
        "reviewed_at": "",
        "notes": notes
        or "Bu şablon insan incelemesi yapılmadan yer gerçeği değildir. Videoyu izleyip "
        "expected_overall_level, speech_stimuli ve cards alanlarını doldurduktan sonra "
        "reviewed=true ve reviewer adınızı yazın.",
        "videos": entries,
    }


def validate_ground_truth(gt: dict[str, Any]) -> None:
    """Yer gerçeği dosyasının insan onaylı ve şemaya uygun olduğunu zorunlu olarak doğrular."""
    if not isinstance(gt, dict):
        raise ValueError("Yer gerçeği JSON bir nesne olmalıdır.")
    if type(gt.get("reviewed")) is not bool or gt["reviewed"] is not True:
        raise ValueError(
            "İnsan incelemesi tamamlanmamış (reviewed=true değil). Otomatik çıktılar "
            "insan onayı olmadan doğruluk ölçütü olarak kullanılamaz."
        )
    if not str(gt.get("reviewer") or "").strip():
        raise ValueError("İncelenmiş yer gerçeği dosyasında 'reviewer' alanı zorunludur.")
    videos = gt.get("videos")
    if not isinstance(videos, list) or not videos:
        raise ValueError("Yer gerçeği dosyasında en az bir video kaydı bulunmalıdır.")

    seen_ids: set[str] = set()
    for v in videos:
        vid = str(v.get("id") or "").strip()
        if not vid or vid in seen_ids:
            raise ValueError(f"Her video kaydının benzersiz bir 'id' alanı olmalıdır: {vid!r}")
        seen_ids.add(vid)

        lvl = v.get("expected_overall_level")
        if lvl is not None and lvl not in VALID_WP5_LEVELS:
            raise ValueError(f"{vid}: geçersiz expected_overall_level={lvl!r}")

        for s in v.get("speech_stimuli") or []:
            st = s.get("start_s")
            if not isinstance(st, (int, float)) or not math.isfinite(st) or st < 0:
                raise ValueError(f"{vid}: speech_stimuli.start_s negatif olmayan sonlu sayı olmalıdır.")

        for c in v.get("cards") or []:
            code = str(c.get("code") or "").strip()
            exp = c.get("expected_status")
            if not code:
                raise ValueError(f"{vid}: kart kaydında 'code' alanı zorunludur.")
            if exp not in VALID_CARD_STATUSES:
                raise ValueError(f"{vid}/{code}: geçersiz expected_status={exp!r}")


def _card_of_stimulus(s: dict[str, Any]) -> str:
    return str(s.get("card") or s.get("card_id") or "").strip().upper()


def match_speech_stimuli(
    human_stimuli: list[dict[str, Any]],
    pred_stimuli: list[dict[str, Any]],
    *,
    tolerance_s: float = 2.0,
) -> dict[str, Any]:
    """İnsan seslenme zamanları ile sistem ses uyaranlarını bire bir eşleştirip ms hatasını hesaplar."""
    pairs: list[tuple[float, int, int]] = []
    for hi, h in enumerate(human_stimuli):
        h_card = _card_of_stimulus(h)
        h_start = float(h["start_s"])
        for pi, p in enumerate(pred_stimuli):
            p_start = p.get("start_s")
            if not isinstance(p_start, (int, float)):
                continue
            p_card = _card_of_stimulus(p)
            if h_card and p_card and h_card != p_card:
                continue
            diff = abs(float(p_start) - h_start)
            if diff <= tolerance_s + 1e-9:
                pairs.append((diff, hi, pi))

    pairs.sort(key=lambda x: x[0])
    used_h: set[int] = set()
    used_p: set[int] = set()
    matched: list[dict[str, Any]] = []

    for _, hi, pi in pairs:
        if hi in used_h or pi in used_p:
            continue
        used_h.add(hi)
        used_p.add(pi)
        h = human_stimuli[hi]
        p = pred_stimuli[pi]
        h_start = float(h["start_s"])
        p_start = float(p["start_s"])
        err_ms = round((p_start - h_start) * 1000.0, 1)
        raw_asr = p.get("asr_start_s")
        raw_err_ms = (
            round((float(raw_asr) - h_start) * 1000.0, 1)
            if isinstance(raw_asr, (int, float))
            else err_ms
        )
        matched.append(
            {
                "card": _card_of_stimulus(h) or _card_of_stimulus(p),
                "human_text": h.get("text", ""),
                "pred_text": p.get("text", ""),
                "human_start_s": round(h_start, 3),
                "pred_start_s": round(p_start, 3),
                "asr_start_s": round(float(raw_asr), 3) if isinstance(raw_asr, (int, float)) else None,
                "error_ms": err_ms,
                "abs_error_ms": round(abs(err_ms), 1),
                "raw_asr_error_ms": raw_err_ms,
                "raw_asr_abs_error_ms": round(abs(raw_err_ms), 1),
            }
        )

    missed = [human_stimuli[i] for i in range(len(human_stimuli)) if i not in used_h]
    extra = [pred_stimuli[j] for j in range(len(pred_stimuli)) if j not in used_p]
    return {"matched": matched, "missed": missed, "extra": extra}


def _safe_div(num: float, den: float) -> Optional[float]:
    return round(num / den, 4) if den > 0 else None


def evaluate_predictions(
    gt: dict[str, Any],
    predictions_by_id: dict[str, dict[str, Any]],
    *,
    speech_tolerance_s: float = 2.0,
) -> dict[str, Any]:
    """İnsan onaylı yer gerçeği ile sistem analiz çıktılarını karşılaştırıp doğruluk raporu üretir."""
    validate_ground_truth(gt)

    wp5_matrix = {exp: {pred: 0 for pred in VALID_WP5_LEVELS} for exp in VALID_WP5_LEVELS}
    wp5_total = 0
    wp5_exact = 0
    wp5_false_red = 0
    wp5_missed_red = 0
    wp5_safe_abstention = 0

    all_speech_matched: list[dict[str, Any]] = []
    speech_total_h = 0
    speech_total_p = 0
    speech_missed = 0
    speech_extra = 0

    per_card_acc: dict[str, dict[str, Any]] = {}
    per_video_rows: list[dict[str, Any]] = []
    missing_predictions: list[str] = []

    def _card_bucket(code: str) -> dict[str, Any]:
        if code not in per_card_acc:
            per_card_acc[code] = {
                "support": 0,
                "exact_match": 0,
                "tp_observed": 0,
                "fp_observed": 0,
                "fn_observed": 0,
                "tp_not_observed": 0,
                "fn_not_observed": 0,
                "false_red": 0,
                "missed_red": 0,
                "abstention_count": 0,
                "latency_abs_errors_ms": [],
            }
        return per_card_acc[code]

    for v in gt["videos"]:
        vid = v["id"]
        if vid not in predictions_by_id:
            missing_predictions.append(vid)
            continue
        pred = predictions_by_id[vid]

        # İsteğe bağlı SHA-256 video tutarlılık doğrulaması
        gt_sha = str(v.get("video_sha256") or "").strip().lower()
        pred_sha = str((pred.get("video") or {}).get("sha256") or "").strip().lower()
        if gt_sha and pred_sha and gt_sha != pred_sha:
            raise ValueError(
                f"{vid}: yer gerçeği video_sha256 ({gt_sha[:12]}) ile tahmin çıktısı ({pred_sha[:12]}) uyuşmuyor."
            )

        pred_wp5 = compute_wp5_level(pred)
        exp_wp5 = v.get("expected_overall_level")
        wp5_match: Optional[bool] = None
        if exp_wp5 is not None:
            wp5_total += 1
            wp5_matrix[exp_wp5][pred_wp5] += 1
            wp5_match = pred_wp5 == exp_wp5
            if wp5_match:
                wp5_exact += 1
            if exp_wp5 == "green" and pred_wp5 == "red":
                wp5_false_red += 1
            if exp_wp5 == "red" and pred_wp5 == "green":
                wp5_missed_red += 1
            if pred_wp5 in ("yellow", "inconclusive") and exp_wp5 != pred_wp5:
                wp5_safe_abstention += 1

        # Ses zamanlama eşleştirmesi
        h_stim = list(v.get("speech_stimuli") or [])
        p_stim = list((pred.get("speech") or {}).get("stimuli") or [])
        speech_res = None
        if h_stim:
            speech_res = match_speech_stimuli(h_stim, p_stim, tolerance_s=speech_tolerance_s)
            speech_total_h += len(h_stim)
            speech_total_p += len(p_stim)
            speech_missed += len(speech_res["missed"])
            speech_extra += len(speech_res["extra"])
            for m in speech_res["matched"]:
                all_speech_matched.append({"video_id": vid, **m})

        # Kart bazlı karşılaştırma
        pred_by_code: dict[str, list[dict[str, Any]]] = {}
        for f in pred.get("findings") or []:
            c = str(f.get("code") or "").strip().upper()
            if c:
                pred_by_code.setdefault(c, []).append(f)

        card_rows: list[dict[str, Any]] = []
        for c_exp in v.get("cards") or []:
            code = str(c_exp["code"]).strip().upper()
            exp_status = c_exp["expected_status"]
            bucket = _card_bucket(code)
            bucket["support"] += 1

            candidates = pred_by_code.get(code) or []
            chosen: Optional[dict[str, Any]] = None
            if candidates:
                if isinstance(c_exp.get("expected_start_s"), (int, float)):
                    target_s = float(c_exp["expected_start_s"])
                    chosen = min(
                        candidates,
                        key=lambda x: abs(float(x.get("start_s") or 0.0) - target_s),
                    )
                else:
                    chosen = candidates[0]

            pred_status = str(chosen.get("status")) if chosen is not None else "absent"
            exact = pred_status == exp_status
            if exact:
                bucket["exact_match"] += 1
            if pred_status in ("uncertain", "not_assessable"):
                bucket["abstention_count"] += 1

            if exp_status == "observed" and pred_status == "observed":
                bucket["tp_observed"] += 1
            elif exp_status != "observed" and pred_status == "observed":
                bucket["fp_observed"] += 1
            elif exp_status == "observed" and pred_status != "observed":
                bucket["fn_observed"] += 1

            if exp_status == "not_observed" and pred_status == "not_observed":
                bucket["tp_not_observed"] += 1
            elif exp_status == "not_observed" and pred_status != "not_observed":
                bucket["fn_not_observed"] += 1

            if exp_status == "observed" and pred_status == "not_observed":
                bucket["false_red"] += 1
            if exp_status == "not_observed" and pred_status == "observed":
                bucket["missed_red"] += 1

            lat_err_ms: Optional[float] = None
            exp_lat = c_exp.get("expected_latency_s")
            pred_lat = chosen.get("latency_s") if chosen is not None else None
            if isinstance(exp_lat, (int, float)) and isinstance(pred_lat, (int, float)):
                lat_err_ms = round(abs(float(pred_lat) - float(exp_lat)) * 1000.0, 1)
                bucket["latency_abs_errors_ms"].append(lat_err_ms)

            card_rows.append(
                {
                    "code": code,
                    "expected_status": exp_status,
                    "predicted_status": pred_status,
                    "exact_match": exact,
                    "predicted_start_s": chosen.get("start_s") if chosen else None,
                    "predicted_latency_s": pred_lat,
                    "latency_abs_error_ms": lat_err_ms,
                }
            )

        per_video_rows.append(
            {
                "id": vid,
                "expected_overall_level": exp_wp5,
                "predicted_overall_level": pred_wp5,
                "wp5_match": wp5_match,
                "cards": card_rows,
                "speech": speech_res,
            }
        )

    # Ses zamanlama özet istatistikleri
    abs_errs = [m["abs_error_ms"] for m in all_speech_matched]
    signed_errs = [m["error_ms"] for m in all_speech_matched]
    raw_abs_errs = [m["raw_asr_abs_error_ms"] for m in all_speech_matched]
    refined_mae = round(statistics.mean(abs_errs), 1) if abs_errs else None
    raw_mae = round(statistics.mean(raw_abs_errs), 1) if raw_abs_errs else None
    speech_summary = {
        "total_human": speech_total_h,
        "total_predicted": speech_total_p,
        "matched": len(all_speech_matched),
        "missed_fn": speech_missed,
        "extra_fp": speech_extra,
        "precision": _safe_div(len(all_speech_matched), len(all_speech_matched) + speech_extra),
        "recall": _safe_div(len(all_speech_matched), speech_total_h),
        "mean_abs_error_ms": refined_mae,
        "median_abs_error_ms": round(statistics.median(abs_errs), 1) if abs_errs else None,
        "max_abs_error_ms": round(max(abs_errs), 1) if abs_errs else None,
        "signed_bias_ms": round(statistics.mean(signed_errs), 1) if signed_errs else None,
        "within_200ms_rate": _safe_div(sum(1 for e in abs_errs if e <= 200.0), len(abs_errs)),
        "within_500ms_rate": _safe_div(sum(1 for e in abs_errs if e <= 500.0), len(abs_errs)),
        "raw_asr_mean_abs_error_ms": raw_mae,
        "raw_asr_max_abs_error_ms": round(max(raw_abs_errs), 1) if raw_abs_errs else None,
        "onset_improvement_ms": (
            round(raw_mae - refined_mae, 1)
            if raw_mae is not None and refined_mae is not None
            else None
        ),
        "matched_items": all_speech_matched,
    }

    # Kart özetleri
    per_card_summary: dict[str, dict[str, Any]] = {}
    for code, b in sorted(per_card_acc.items()):
        prec = _safe_div(b["tp_observed"], b["tp_observed"] + b["fp_observed"])
        rec = _safe_div(b["tp_observed"], b["tp_observed"] + b["fn_observed"])
        f1 = (
            round(2 * prec * rec / (prec + rec), 4)
            if prec is not None and rec is not None and (prec + rec) > 0
            else None
        )
        lats = b["latency_abs_errors_ms"]
        per_card_summary[code] = {
            "support": b["support"],
            "exact_match": b["exact_match"],
            "exact_accuracy": _safe_div(b["exact_match"], b["support"]),
            "observed_precision": prec,
            "observed_recall": rec,
            "observed_f1": f1,
            "not_observed_recall": _safe_div(
                b["tp_not_observed"], b["tp_not_observed"] + b["fn_not_observed"]
            ),
            "false_red": b["false_red"],
            "missed_red": b["missed_red"],
            "abstention_count": b["abstention_count"],
            "abstention_rate": _safe_div(b["abstention_count"], b["support"]),
            "latency_mae_ms": round(statistics.mean(lats), 1) if lats else None,
        }

    return {
        "schema_version": "accuracy-evaluation-1.0",
        "reviewer": gt["reviewer"],
        "reviewed_at": gt.get("reviewed_at") or "",
        "evaluated_videos": len(per_video_rows),
        "missing_predictions": missing_predictions,
        "overall_wp5": {
            "total": wp5_total,
            "exact_match": wp5_exact,
            "exact_accuracy": _safe_div(wp5_exact, wp5_total),
            "false_red_count": wp5_false_red,
            "missed_red_count": wp5_missed_red,
            "safe_abstention_count": wp5_safe_abstention,
            "confusion_matrix": wp5_matrix,
        },
        "speech_timing": speech_summary,
        "per_card": per_card_summary,
        "per_video": per_video_rows,
    }


def _pct(val: Optional[float]) -> str:
    return "—" if val is None else f"%{val * 100:.1f}"


def _ms(val: Optional[float]) -> str:
    return "—" if val is None else f"{val:.1f} ms"


def render_markdown_report(report: dict[str, Any]) -> str:
    """Değerlendirme sonucunu okunaklı Türkçe Markdown raporuna dönüştürür."""
    wp5 = report["overall_wp5"]
    sp = report["speech_timing"]
    lines = [
        "# İnsan Referanslı Doğruluk ve Ses Zamanlama Raporu",
        "",
        f"- **İnceleyici (Ground Truth):** {report['reviewer']}",
        f"- **İnceleme Tarihi:** {report.get('reviewed_at') or 'Belirtilmedi'}",
        f"- **Değerlendirilen Video Sayısı:** {report['evaluated_videos']}",
    ]
    if report["missing_predictions"]:
        lines.append(f"- **Eksik Tahminler:** {', '.join(report['missing_predictions'])}")

    lines.extend(
        [
            "",
            "## 1. WP5 Genel Farkındalık Karar Doğruluğu",
            "",
            f"- **Tam Uyum:** `{wp5['exact_match']}/{wp5['total']}` ({_pct(wp5['exact_accuracy'])})",
            f"- **Yanlış Kırmızı (Beklenen Yeşil → Kırmızı):** `{wp5['false_red_count']}`",
            f"- **Kaçırılan Kırmızı (Beklenen Kırmızı → Yeşil):** `{wp5['missed_red_count']}`",
            f"- **Güvenli Çekimserlik (Sarı / Değerlendirilemedi):** `{wp5['safe_abstention_count']}`",
            "",
            "| Beklenen \\ Tahmin | Yeşil | Sarı | Kırmızı | Değerlendirilemedi |",
            "|---|---:|---:|---:|---:|",
        ]
    )
    labels_tr = {
        "green": "Yeşil",
        "yellow": "Sarı",
        "red": "Kırmızı",
        "inconclusive": "Değerlendirilemedi",
    }
    cm = wp5["confusion_matrix"]
    for exp in VALID_WP5_LEVELS:
        row = cm[exp]
        lines.append(
            f"| **{labels_tr[exp]}** | {row['green']} | {row['yellow']} | {row['red']} | {row['inconclusive']} |"
        )

    lines.extend(["", "## 2. Ses / Seslenme Başlangıç Zamanı Doğruluğu", ""])
    if sp["total_human"] == 0:
        lines.append("_Bu yer gerçeği dosyasında insan tarafından etiketlenmiş ses zaman damgası bulunmuyor._")
    else:
        lines.extend(
            [
                f"- **Eşleşen / Toplam İnsan Etiketi:** `{sp['matched']}/{sp['total_human']}` (Recall: {_pct(sp['recall'])}, Precision: {_pct(sp['precision'])})",
                f"- **Düzeltilmiş (`call_onset`) Ortalama Mutlak Hata (MAE):** `{_ms(sp['mean_abs_error_ms'])}` (Medyan: `{_ms(sp['median_abs_error_ms'])}`, Maks: `{_ms(sp['max_abs_error_ms'])}`)",
                f"- **Ham Whisper (`asr_start_s`) MAE:** `{_ms(sp['raw_asr_mean_abs_error_ms'])}` (Maks: `{_ms(sp['raw_asr_max_abs_error_ms'])}`)",
                f"- **`call_onset` İyileştirmesi:** `{_ms(sp['onset_improvement_ms'])}` | **±200 ms içi:** {_pct(sp['within_200ms_rate'])} | **±500 ms içi:** {_pct(sp['within_500ms_rate'])}",
            ]
        )

    lines.extend(
        [
            "",
            "## 3. Kart Bazlı (D01–D10) Performans",
            "",
            "| Kart | Örnek | Tam Uyum | Gözlendi Prec | Gözlendi Rec | Gözlenmedi Rec | Yanlış Kırmızı | Kaçırılan Kırmızı | Çekimser | Gecikme MAE |",
            "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
        ]
    )
    for code, c in report["per_card"].items():
        lines.append(
            f"| **{code}** | {c['support']} | {c['exact_match']}/{c['support']} ({_pct(c['exact_accuracy'])}) | "
            f"{_pct(c['observed_precision'])} | {_pct(c['observed_recall'])} | {_pct(c['not_observed_recall'])} | "
            f"{c['false_red']} | {c['missed_red']} | {c['abstention_count']} | {_ms(c['latency_mae_ms'])} |"
        )

    lines.extend(
        [
            "",
            "## 4. Video Bazlı Özet",
            "",
            "| Video | Beklenen WP5 | Tahmin WP5 | Uyum | Kart Sonuçları |",
            "|---|---|---|---|---|",
        ]
    )
    for row in report["per_video"]:
        cards_str = ", ".join(
            f"{c['code']}: {c['predicted_status']} (beklenen: {c['expected_status']})"
            for c in row["cards"]
        ) or "—"
        match_mark = "EVET" if row["wp5_match"] is True else ("HAYIR" if row["wp5_match"] is False else "—")
        lines.append(
            f"| `{row['id']}` | {row['expected_overall_level'] or '—'} | {row['predicted_overall_level']} | {match_mark} | {cards_str} |"
        )

    lines.append("")
    lines.append(
        "> **Sınır Notu:** Bu ölçüt, belirlenen insan referans kümesi üzerindeki teknik "
        "algılama doğruluğunu gösterir; klinik tanı veya klinik geçerlilik iddiası değildir."
    )
    return "\n".join(lines) + "\n"


def load_predictions(path: str | Path) -> dict[str, dict[str, Any]]:
    p = Path(path)
    if p.is_dir():
        out: dict[str, dict[str, Any]] = {}
        for jf in sorted(p.glob("*.json")):
            out[jf.stem] = json.loads(jf.read_text(encoding="utf-8"))
        return out
    data = json.loads(p.read_text(encoding="utf-8"))
    if isinstance(data, dict) and "schema_version" not in data:
        return data
    raise ValueError("Tahmin kaynağı bir klasör veya {video_id: payload} haritası JSON olmalıdır.")


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="İnsan referanslı analiz doğruluk ve ses zamanlama aracı")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--make-template", action="store_true", help="İnsan incelemesi için boş şablon üretir")
    mode.add_argument("--evaluate", action="store_true", help="İnsan onaylı etiketlere göre doğruluk ölçer")

    parser.add_argument("--videos", nargs="*", default=[], help="Şablon oluşturulacak video dosyaları")
    parser.add_argument("--prefill-from", help="Otomatik önerileri auto_suggestions altına eklemek için tahmin klasörü/JSON")
    parser.add_argument("--ground-truth", help="İnsan onaylı yer gerçeği JSON dosyası")
    parser.add_argument("--predictions", help="Sistem çıktılarının klasörü veya {id: payload} JSON dosyası")
    parser.add_argument("--speech-tolerance-s", type=float, default=2.0)
    parser.add_argument("--output", help="--make-template çıktı yolu")
    parser.add_argument("--output-json", help="--evaluate JSON rapor çıktı yolu")
    parser.add_argument("--output-md", help="--evaluate Markdown rapor çıktı yolu")

    args = parser.parse_args(argv)

    if args.make_template:
        if not args.videos or not args.output:
            parser.error("--make-template için --videos ve --output zorunludur.")
        preds = load_predictions(args.prefill_from) if args.prefill_from else None
        tpl = make_ground_truth_template(args.videos, predictions_by_id=preds)
        out_p = Path(args.output)
        out_p.parent.mkdir(parents=True, exist_ok=True)
        out_p.write_text(json.dumps(tpl, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"Şablon oluşturuldu (reviewed=false): {out_p}")
        return 0

    if not args.ground_truth or not args.predictions:
        parser.error("--evaluate için --ground-truth ve --predictions zorunludur.")
    gt = json.loads(Path(args.ground_truth).read_text(encoding="utf-8"))
    preds = load_predictions(args.predictions)
    report = evaluate_predictions(gt, preds, speech_tolerance_s=args.speech_tolerance_s)
    md = render_markdown_report(report)

    if args.output_json:
        out_j = Path(args.output_json)
        out_j.parent.mkdir(parents=True, exist_ok=True)
        out_j.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    if args.output_md:
        out_m = Path(args.output_md)
        out_m.parent.mkdir(parents=True, exist_ok=True)
        out_m.write_text(md, encoding="utf-8")

    print(md)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
