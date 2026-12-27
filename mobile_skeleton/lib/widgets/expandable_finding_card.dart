import 'package:flutter/material.dart';
import '../models/models.dart';
import '../theme/app_theme.dart';
import 'editorial_motion.dart';

class ExpandableFindingCard extends StatefulWidget {
  final BehaviorFinding finding;
  final VoidCallback? onPlayEvidence;

  const ExpandableFindingCard({
    super.key,
    required this.finding,
    this.onPlayEvidence,
  });

  @override
  State<ExpandableFindingCard> createState() => _ExpandableFindingCardState();
}

class _ExpandableFindingCardState extends State<ExpandableFindingCard> {
  bool _isExpanded = false;

  Color get _badgeBgColor {
    switch (widget.finding.level) {
      case AwarenessLevel.green:
        return const Color(0xFFDCFCE7); // emerald-100
      case AwarenessLevel.yellow:
        return const Color(0xFFFEF3C7); // amber-100
      case AwarenessLevel.red:
        return const Color(0xFFFEE2E2); // red-100
      case AwarenessLevel.inconclusive:
        return const Color(0xFFF1F5F9); // slate-100
    }
  }

  Color get _badgeTextColor {
    switch (widget.finding.level) {
      case AwarenessLevel.green:
        return const Color(0xFF166534); // emerald-800
      case AwarenessLevel.yellow:
        return const Color(0xFF92400E); // amber-800
      case AwarenessLevel.red:
        return const Color(0xFF991B1B); // red-800
      case AwarenessLevel.inconclusive:
        return const Color(0xFF475569); // slate-600
    }
  }

  IconData get _iconData {
    final code = widget.finding.code;
    if (code == 'D01' || code == 'ONT-01') return Icons.hearing_rounded; // İsme tepki
    if (code == 'D02' || code == 'ONT-02' || code == 'ONT-03') return Icons.visibility_rounded; // İşaret hedefi / ortak dikkat
    if (code == 'D03') return Icons.touch_app_rounded; // İstemek için işaret etme
    if (code == 'D04' || code == 'ONT-09') return Icons.auto_awesome_rounded; // Hayali / sembolik oyun
    if (code == 'D05' || code == 'ONT-04' || code == 'ONT-05') return Icons.toys_rounded; // Nesne gösterme
    if (code == 'D06') return Icons.front_hand_rounded; // Motor taklit (el çırpma)
    if (code == 'D07' || code == 'ONT-06') return Icons.sentiment_satisfied_alt_rounded; // Karşılıklı gülümseme
    if (code == 'D08') return Icons.record_voice_over_rounded; // Sözel yönerge
    if (code == 'D09') return Icons.inventory_2_rounded; // Kaba nesne yerleştirme
    if (code == 'D10') return Icons.draw_rounded; // Kalemle karalama
    return Icons.psychology_rounded;
  }

  @override
  Widget build(BuildContext context) {
    final f = widget.finding;

    final accentRailColor = switch (f.level) {
      AwarenessLevel.green => const Color(0xFF10B981),
      AwarenessLevel.yellow => const Color(0xFFD97706),
      AwarenessLevel.red => const Color(0xFFDC2626),
      AwarenessLevel.inconclusive => const Color(0xFF94A3B8),
    };

    return Container(
      margin: const EdgeInsets.only(bottom: 10),
      clipBehavior: Clip.antiAlias,
      decoration: BoxDecoration(
        color: AppColors.surface,
        borderRadius: BorderRadius.circular(16),
        border: Border.all(
          color: _isExpanded ? accentRailColor.withValues(alpha: 0.45) : AppColors.border,
        ),
      ),
      child: DecoratedBox(
        decoration: BoxDecoration(
          border: Border(
            left: BorderSide(color: accentRailColor, width: 3.5),
          ),
        ),
        child: Column(
          children: [
            // KAPALI HAL / BAŞLIK SATIRI (Tek dokunuşla açılır)
            InkWell(
              borderRadius: BorderRadius.circular(14),
            onTap: () {
              setState(() {
                _isExpanded = !_isExpanded;
              });
            },
            child: Padding(
              padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 12),
              child: Row(
                children: [
                  // İkon
                  Container(
                    padding: const EdgeInsets.all(8),
                    decoration: BoxDecoration(
                      color: AppColors.surfaceMuted,
                      borderRadius: BorderRadius.circular(10),
                    ),
                    child: Icon(_iconData, size: 20, color: AppColors.primary),
                  ),
                  const SizedBox(width: 12),

                  // Başlık, Kod ve Gecikme
                  Expanded(
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        Wrap(
                          spacing: 6,
                          runSpacing: 4,
                          crossAxisAlignment: WrapCrossAlignment.center,
                          children: [
                            Container(
                              padding: const EdgeInsets.symmetric(horizontal: 6, vertical: 2),
                              decoration: BoxDecoration(
                                color: AppColors.surfaceMuted,
                                borderRadius: BorderRadius.circular(6),
                              ),
                              child: Text(
                                f.code,
                                style: const TextStyle(
                                  fontSize: 10.5,
                                  fontWeight: FontWeight.w700,
                                  color: AppColors.inkSecondary,
                                ),
                              ),
                            ),
                            if (f.latencySec != null)
                              Container(
                                padding: const EdgeInsets.symmetric(horizontal: 6, vertical: 2),
                                decoration: BoxDecoration(
                                  color: AppColors.surfaceSubtle,
                                  borderRadius: BorderRadius.circular(6),
                                  border: Border.all(color: AppColors.border),
                                ),
                                child: Text(
                                  '${f.latencySec} sn',
                                  style: const TextStyle(
                                    fontSize: 10.5,
                                    fontWeight: FontWeight.w700,
                                    color: AppColors.inkSecondary,
                                  ),
                                ),
                              ),
                          ],
                        ),
                        const SizedBox(height: 3),
                        Text(
                          f.name,
                          style: const TextStyle(
                            fontSize: 13.5,
                            fontWeight: FontWeight.w700,
                            color: AppColors.ink,
                          ),
                          maxLines: 1,
                          overflow: TextOverflow.ellipsis,
                        ),
                      ],
                    ),
                  ),
                  const SizedBox(width: 8),

                  // Kısa Durum Rozeti (Pill)
                  Container(
                    padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 4),
                    decoration: BoxDecoration(
                      color: _badgeBgColor,
                      borderRadius: BorderRadius.circular(12),
                    ),
                    child: Row(
                      mainAxisSize: MainAxisSize.min,
                      children: [
                        Container(
                          width: 6,
                          height: 6,
                          decoration: BoxDecoration(
                            shape: BoxShape.circle,
                            color: _badgeTextColor,
                          ),
                        ),
                        const SizedBox(width: 5),
                        Text(
                          f.level.shortTag,
                          style: TextStyle(
                            fontSize: 11,
                            fontWeight: FontWeight.bold,
                            color: _badgeTextColor,
                          ),
                        ),
                      ],
                    ),
                  ),

                  const SizedBox(width: 4),
                  AnimatedRotation(
                    turns: _isExpanded ? 0.5 : 0.0,
                    duration: AppMotion.state,
                    curve: AppMotion.arrive,
                    child: const Icon(
                      Icons.keyboard_arrow_down_rounded,
                      color: AppColors.inkMuted,
                      size: 20,
                    ),
                  ),
                ],
              ),
            ),
          ),

          // AÇILIR DETAY GÖVDESİ (Accordion Details)
          AnimatedCrossFade(
            duration: const Duration(milliseconds: 250),
            crossFadeState: _isExpanded ? CrossFadeState.showSecond : CrossFadeState.showFirst,
            firstChild: const SizedBox.shrink(),
            secondChild: Container(
              padding: const EdgeInsets.fromLTRB(14, 0, 14, 14),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  const Divider(color: AppColors.border, height: 16),

                  // Açıklama Metni
                  Text(
                    f.explanation,
                    style: const TextStyle(
                      fontSize: 12.5,
                      color: AppColors.inkSecondary,
                      height: 1.48,
                    ),
                  ),

                  // Teknik Kanıt & Ölçümler (varsa)
                  ..._buildTechnicalEvidenceSection(f.metrics),
                  const SizedBox(height: 12),

                  // Bilgi Şeridi ve Buton
                  Row(
                    mainAxisAlignment: MainAxisAlignment.spaceBetween,
                    children: [
                      Row(
                        children: [
                          const Icon(Icons.timer_outlined, size: 15, color: AppColors.inkMuted),
                          const SizedBox(width: 4),
                          Text(
                            'Zaman Aralığı: ${f.evidenceTimeframe}',
                            style: const TextStyle(
                              fontSize: 11.5,
                              fontWeight: FontWeight.w600,
                              color: AppColors.inkMuted,
                            ),
                          ),
                        ],
                      ),

                      if (widget.onPlayEvidence != null)
                        ElevatedButton.icon(
                          style: ElevatedButton.styleFrom(
                            backgroundColor: AppColors.primary,
                            foregroundColor: Colors.white,
                            padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 6),
                            minimumSize: Size.zero,
                            tapTargetSize: MaterialTapTargetSize.shrinkWrap,
                            shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(8)),
                          ),
                          onPressed: widget.onPlayEvidence,
                          icon: const Icon(Icons.play_circle_outline_rounded, size: 14),
                          label: Text(
                            'Oynat (${f.evidenceTimeframe.split('–').first.trim()})',
                            style: const TextStyle(fontSize: 11, fontWeight: FontWeight.w700),
                          ),
                        ),
                    ],
                  ),
                ],
              ),
            ),
          ),
        ],
      ),
      ),
    );
  }

  List<Widget> _buildTechnicalEvidenceSection(Map<String, dynamic> metrics) {
    final items = _extractEvidenceItems(metrics);
    if (items.isEmpty) return const [];

    return [
      const SizedBox(height: 10),
      Container(
        key: ValueKey('finding-technical-evidence-${widget.finding.code}'),
        width: double.infinity,
        padding: const EdgeInsets.all(10),
        decoration: BoxDecoration(
          color: AppColors.surfaceSubtle,
          borderRadius: BorderRadius.circular(10),
          border: Border.all(color: AppColors.border),
        ),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            const Row(
              children: [
                Icon(Icons.analytics_outlined, size: 14, color: AppColors.inkSecondary),
                SizedBox(width: 5),
                Text(
                  'Teknik Kanıt ve Ölçümler',
                  style: TextStyle(
                    fontSize: 11.5,
                    fontWeight: FontWeight.w700,
                    color: AppColors.inkSecondary,
                  ),
                ),
              ],
            ),
            const SizedBox(height: 7),
            Wrap(
              spacing: 6,
              runSpacing: 6,
              children: items.map((entry) {
                return Container(
                  padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 4),
                  decoration: BoxDecoration(
                    color: AppColors.surface,
                    borderRadius: BorderRadius.circular(8),
                    border: Border.all(color: AppColors.border),
                  ),
                  child: RichText(
                    text: TextSpan(
                      style: const TextStyle(fontSize: 11, color: AppColors.inkSecondary),
                      children: [
                        TextSpan(
                          text: '${entry.$1}: ',
                          style: const TextStyle(
                            fontWeight: FontWeight.w600,
                            color: AppColors.inkMuted,
                          ),
                        ),
                        TextSpan(
                          text: entry.$2,
                          style: const TextStyle(
                            fontWeight: FontWeight.w700,
                            color: AppColors.ink,
                          ),
                        ),
                      ],
                    ),
                  ),
                );
              }).toList(),
            ),
          ],
        ),
      ),
    ];
  }

  static String _formatSec(num sec) {
    final s = sec.toDouble();
    final mins = s ~/ 60;
    final rem = s - mins * 60;
    final mm = mins.toString().padLeft(2, '0');
    final ss = rem.toStringAsFixed(2).padLeft(5, '0');
    return '$mm:$ss';
  }

  static String _sideTr(dynamic raw) {
    final s = (raw ?? '').toString().toLowerCase();
    if (s == 'sag' || s == 'right') return 'Sağ';
    if (s == 'sol' || s == 'left') return 'Sol';
    return s;
  }

  static List<(String, String)> _extractEvidenceItems(Map<String, dynamic> m) {
    if (m.isEmpty) return const [];
    final out = <(String, String)>[];

    // 1. Seslenme / yönerge metni + zamanlama + 10 ms perde düzeltmesi
    final spoken = m['call_text'] ?? m['cue_text'] ?? m['instruction_text'];
    final startNum = m['call_start_s'] ?? m['cue_start_s'] ?? m['instruction_start_s'];
    if (spoken is String && spoken.trim().isNotEmpty) {
      final timeSuffix = startNum is num ? ' (${_formatSec(startNum)})' : '';
      out.add(('Uyaran', '"${spoken.trim()}"$timeSuffix'));
    }
    final shiftMs = m['onset_shift_ms'];
    final asrStart = m['asr_start_s'];
    if (shiftMs is num) {
      final sign = shiftMs >= 0 ? '+' : '';
      final asrInfo = asrStart is num ? ' · ASR ${_formatSec(asrStart)}' : '';
      out.add(('Perde Düzeltmesi', '$sign${shiftMs.round()} ms$asrInfo'));
    }

    // 2. Konuşmacı doğrulama (Mustafa dudak-ses korelasyonu)
    final spk = m['speaker_detection'];
    if (spk is Map) {
      final st = spk['status']?.toString() ?? '';
      final mid = spk['matched_id']?.toString();
      if (st == 'matched' && mid != null && mid.isNotEmpty) {
        String corrText = '';
        final cands = spk['candidates'];
        if (cands is List) {
          for (final c in cands) {
            if (c is Map && c['person_id'] == mid && c['correlation'] is num) {
              corrText = ' (r=${(c['correlation'] as num).toStringAsFixed(2)})';
              break;
            }
          }
        }
        out.add(('Konuşmacı', '$mid$corrText'));
      } else if (st == 'ambiguous') {
        out.add(('Konuşmacı', 'Belirsiz (çoklu yetişkin)'));
      }
    }

    // 3. Baş dönüşü & yön uyumu
    final peakDelta = m['peak_delta_deg'];
    if (peakDelta is num) {
      out.add(('Baş Dönüşü', '${peakDelta.toStringAsFixed(1)}°'));
    }
    final holdS = m['hold_s'];
    if (holdS is num && holdS > 0) {
      out.add(('Kalıcılık', '${holdS.toStringAsFixed(2)} sn'));
    }
    final trialCount = m['trial_count'];
    final respTrials = m['responded_trials'];
    final respRate = m['response_rate'];
    if (trialCount is num && trialCount > 1 && respTrials is num) {
      final pctTxt = respRate is num ? ' (%${(respRate * 100).round()})' : '';
      out.add(('Deneme Yanıtı', '${respTrials.round()}/${trialCount.round()}$pctTxt'));
    }
    if (m['settling_confirmed'] == true) {
      out.add(('Dönüş Sabitlenmesi', 'Doğrulandı'));
    }
    final expectedSide = m['expected_adult_side'];
    final turnDir = m['turn_direction'];
    if (expectedSide != null && expectedSide.toString().isNotEmpty && expectedSide != 'unknown') {
      final dirTr = switch (turnDir?.toString()) {
        'yetiskine_dogru' || 'toward_adult' => 'Doğru yöne',
        'ters_yon' || 'opposite_away_from_adult' => 'Ters yöne',
        'non_toward_motion' || 'hareket_yok' => 'Yönelim yok',
        _ => '',
      };
      final suffix = dirTr.isNotEmpty ? ' ($dirTr)' : '';
      out.add(('Hedef Yön', '${_sideTr(expectedSide)}$suffix'));
    }
    final pointingSide = m['pointing_side'];
    if (pointingSide != null && pointingSide.toString().isNotEmpty) {
      final dirMatch = m['direction_match'];
      final matchText = dirMatch == true
          ? ' (uyumlu)'
          : (dirMatch == false ? ' (ters yön)' : '');
      out.add(('İşaret Yönü', '${_sideTr(pointingSide)}$matchText'));
    }

    // 4. PaGE gerçek bakış hedefi doğrulaması (D01, D03, D05)
    final gazeVer = m['gaze_verification'];
    if (gazeVer is Map && gazeVer['adult_fraction'] is num) {
      final pct = ((gazeVer['adult_fraction'] as num) * 100).round();
      final ok = gazeVer['gaze_confirmed'] == true ? ' · doğrulandı' : '';
      out.add(('PaGE Yetişkine Bakış', '%$pct$ok'));
    }

    // 5. PaGE D02 hedef/parmak/diğer ayrımı
    final gazeTgt = m['gaze_target'];
    if (gazeTgt is Map) {
      final ratios = gazeTgt['oranlar'];
      if (ratios is Map) {
        final tgtPct = ratios['hedef'] is num ? ((ratios['hedef'] as num) * 100).round() : null;
        final fingerPct = ratios['parmak'] is num ? ((ratios['parmak'] as num) * 100).round() : null;
        final otherPct = ratios['diger'] is num ? ((ratios['diger'] as num) * 100).round() : null;
        if (tgtPct != null) {
          out.add(('PaGE Hedefe Bakış', '%$tgtPct'));
        }
        if (fingerPct != null && fingerPct > 0) {
          final warn = gazeTgt['yalniz_parmaga_bakti'] == true ? ' (yalnız parmak!)' : '';
          out.add(('PaGE Parmağa Bakış', '%$fingerPct$warn'));
        }
        if (otherPct != null && (tgtPct ?? 0) == 0 && otherPct > 0) {
          out.add(('PaGE Başka Yöne', '%$otherPct'));
        }
      }
      if (gazeTgt['hedeften_yetiskine_dondu'] == true) {
        out.add(('Ortak Dikkat', 'Hedeften yetişkine döndü'));
      }
    }

    // 6. D03, D06, D07, D08, D09, D10 özel ölçütleri
    final indexHits = m['index_finger_hits'];
    if (indexHits is num) {
      out.add(('İşaret Parmağı Karesi', '${indexHits.round()} kare'));
    }
    if (m['hand_leading_warning'] == true) {
      out.add(('Uyarı', 'Yetişkin elini çekme olasılığı'));
    }

    final adultClaps = m['adult_claps'];
    final childClaps = m['child_claps'];
    if (adultClaps is num && childClaps is num) {
      final vlmAdult = m['vlm_adult_verification'];
      final vlmChild = m['vlm_child_verification'];
      final adultTxt = (m['adult_model_source'] == 'side_profile_vlm_candidate' &&
              vlmAdult is Map &&
              vlmAdult['adult_clapping'] == true)
          ? 'Yetişkin VLM doğrulamalı'
          : 'Yetişkin ${adultClaps.round()}';
      final childTxt = (childClaps < 2 &&
              vlmChild is Map &&
              vlmChild['child_clapping'] == true)
          ? 'Çocuk VLM doğrulamalı'
          : 'Çocuk ${childClaps.round()}';
      out.add(('El Çırpma', '$adultTxt · $childTxt'));
    }

    final smileDelta = m['child_smile_delta'];
    if (smileDelta is num) {
      final sign = smileDelta >= 0 ? '+' : '';
      out.add(('Gülümseme Değişimi', '$sign${smileDelta.toStringAsFixed(2)}'));
    }

    final peakMotion = m['peak_interaction_motion'];
    if (peakMotion is num) {
      out.add(('Etkileşim Hareketi', peakMotion.toStringAsFixed(1)));
    }
    final gestSup = m['adult_gesture_support'];
    if (gestSup == true || (gestSup is List && gestSup.isNotEmpty)) {
      String detail = '';
      if (gestSup is List) {
        final labels = gestSup
            .map((e) => switch (e.toString()) {
                  'isaret' => 'işaret',
                  'el_uzatma' => 'el uzatma',
                  _ => e.toString(),
                })
            .join(', ');
        if (labels.isNotEmpty) detail = ' ($labels)';
      }
      out.add(('Yönerge Koşulu', 'Jest desteği saptandı$detail'));
    }

    final placements = m['confirmed_placements'];
    if (placements is num) {
      out.add(('Onaylı Yerleştirme', '${placements.round()} kez'));
    }
    final interiorDiff = m['mean_interior_diff'] ?? m['peak_interior_diff'];
    if (interiorDiff is num && interiorDiff > 0) {
      out.add(('Kap İçi Değişim', interiorDiff.toStringAsFixed(1)));
    }

    final inkFrac = m['final_permanent_ink_frac'];
    if (inkFrac is num) {
      out.add(('Kalıcı Çizim Alanı', '%${(inkFrac * 100).toStringAsFixed(1)}'));
    }

    // 6b. Grounding DINO gerçek nesne doğrulaması (D05, D08, D09, D10)
    final objVer = m['object_verification'];
    if (objVer is Map) {
      if (objVer['verified'] == true) {
        final lbl = (objVer['best_label'] ?? 'nesne').toString();
        final sc = objVer['best_score'] is num
            ? ' (%${((objVer['best_score'] as num) * 100).round()})'
            : '';
        out.add(('Grounding DINO Nesne', '$lbl$sc'));
      } else if (objVer['samples'] is num && (objVer['samples'] as num) > 0) {
        out.add(('Grounding DINO Nesne', 'Doğrulanamadı'));
      }
    }

    // 6c. Lokal VLM (D04 Hayali Oyun + D06/D07/D08/D09/D10 seçici doğrulama) kanıtları
    final vlmModel = m['vlm_model'];
    if (vlmModel is String && vlmModel.isNotEmpty) {
      final act = (m['interaction_type'] ?? '').toString();
      final vConf = m['vlm_confidence'] is num
          ? ' (%${((m['vlm_confidence'] as num) * 100).round()})'
          : '';
      out.add(('Lokal VLM', '$vlmModel${act.isNotEmpty ? ' · $act' : ''}$vConf'));
      final objs = m['visible_objects'];
      if (objs is List && objs.isNotEmpty) {
        out.add(('Görülen Nesneler', objs.take(4).join(', ')));
      }
    } else {
      Map<dynamic, dynamic>? activeVlm;
      String vlmDetail = '';
      final d07Vlm = m['side_profile_vlm_recovery'];
      final d06ChildVlm = m['vlm_child_verification'];
      final d06AdultVlm = m['vlm_adult_verification'];
      final d08Vlm = m['vlm_handover_verification'];
      final d09Vlm = m['vlm_container_verification'];
      final d10Vlm = m['vlm_scribble_verification'];
      if (d07Vlm is Map && d07Vlm['confirmed'] == true) {
        activeVlm = d07Vlm;
        vlmDetail = 'yan profil gülümseme';
      } else if (d06ChildVlm is Map && d06ChildVlm['child_clapping'] == true) {
        activeVlm = d06ChildVlm;
        vlmDetail = 'çocuk el çırpma';
      } else if (d06AdultVlm is Map && d06AdultVlm['adult_clapping'] == true) {
        activeVlm = d06AdultVlm;
        vlmDetail = 'yetişkin el çırpma';
      } else if (d08Vlm is Map && d08Vlm['confirmed'] == true) {
        activeVlm = d08Vlm;
        final obj = (d08Vlm['object_transferred'] ?? '').toString();
        vlmDetail = obj.isNotEmpty ? 'nesne teslimi ($obj)' : 'nesne teslimi';
      } else if (d09Vlm is Map && d09Vlm['confirmed'] == true) {
        activeVlm = d09Vlm;
        vlmDetail = 'kap içi yerleştirme';
      } else if (d10Vlm is Map && d10Vlm['confirmed'] == true) {
        activeVlm = d10Vlm;
        vlmDetail = 'kalem karalama izi';
      }
      if (activeVlm != null) {
        final mdl = (activeVlm['model'] ?? 'yerel VLM').toString();
        final conf = activeVlm['confidence'];
        final confTxt = conf is num ? ' (%${(conf * 100).round()})' : '';
        out.add(('Lokal VLM Doğrulama', '$mdl · $vlmDetail$confTxt'));
      }
    }

    // 7. Yüz görünürlüğü ve seçici 6DRepNet360 yan-profil kurtarma
    final hpRec = m['headpose_recovery'];
    if (hpRec is Map && hpRec['backend'] != null) {
      final origCov = hpRec['original_mp_coverage'];
      final origTxt = origCov is num ? ' (ham %${(origCov * 100).round()})' : '';
      out.add(('Profil Kurtarma', '${hpRec['backend']}$origTxt'));
    }
    final cov = m['window_coverage'] ?? m['child_coverage'];
    if (cov is num) {
      out.add(('Yüz Görünürlüğü', '%${(cov * 100).round()}'));
    }

    return out;
  }
}
