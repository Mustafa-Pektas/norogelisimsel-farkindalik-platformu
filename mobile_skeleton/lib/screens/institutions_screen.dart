import 'package:flutter/material.dart';
import '../models/models.dart';
import '../theme/app_theme.dart';
import '../widgets/app_ui_kit.dart';

class InstitutionsScreen extends StatelessWidget {
  const InstitutionsScreen({super.key});

  final List<HealthCenter> _institutions = const [
    HealthCenter(
      name: 'Ankara Üniversitesi Tıp Fakültesi Çocuk Ruh Sağlığı ve Hastalıkları AD',
      department: 'Çocuk ve Ergen Ruh Sağlığı / Gelişimsel Pediatri',
      city: 'Ankara',
      phone: '0 (312) 595 60 00',
      address: 'Mebusevleri, Dögol Cd. No:8, Çankaya/Ankara',
    ),
    HealthCenter(
      name: 'Hacettepe Üniversitesi İhsan Doğramacı Çocuk Hastanesi',
      department: 'Gelişimsel Pediatri Ünitesi',
      city: 'Ankara',
      phone: '0 (312) 305 11 40',
      address: 'Sıhhıye, Altındağ/Ankara',
    ),
    HealthCenter(
      name: 'İstanbul Üniversitesi-Cerrahpaşa Çocuk Ruh Sağlığı AD',
      department: 'Çocuk ve Ergen Psikiyatrisi',
      city: 'İstanbul',
      phone: '0 (212) 414 30 00',
      address: 'Cerrahpaşa Yerleşkesi, Fatih/İstanbul',
    ),
    HealthCenter(
      name: 'Ege Üniversitesi Çocuk Sağlığı ve Hastalıkları AD',
      department: 'Gelişimsel Nöroloji ve Çocuk Psikiyatrisi',
      city: 'İzmir',
      phone: '0 (232) 390 10 00',
      address: 'Kazımdirik, Üniversite Cd., Bornova/İzmir',
    ),
  ];

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      backgroundColor: AppColors.canvas,
      appBar: AppBar(
        title: const Text('Kurum bilgileri'),
      ),
      body: ListView(
        padding: const EdgeInsets.fromLTRB(16, 16, 16, 24),
        children: [
          const AppNoticeBanner(
            icon: Icons.info_outline_rounded,
            accentColor: AppColors.primaryInk,
            backgroundColor: AppColors.primarySoft,
            borderColor: Color(0xFFBFDBFE),
            text:
                'Kurum bilgileri güncellik açısından doğrulanmadı. Başvurmadan önce kurumdan bilgi alın. '
                'Bu ekran arama, harita veya randevu açmaz.',
          ),
          const SizedBox(height: 18),
          const AppSectionHeader(
            title: 'Referans Sağlık Kurumları',
            subtitle: 'Üniversite hastanelerinin çocuk ruh sağlığı ve gelişimsel pediatri birimleri.',
          ),
          Card(
            clipBehavior: Clip.antiAlias,
            child: Column(
              children: [
                for (var i = 0; i < _institutions.length; i++) ...[
                  if (i > 0) const Divider(height: 1, indent: 16, endIndent: 16),
                  _buildInstitutionTile(_institutions[i]),
                ],
              ],
            ),
          ),
        ],
      ),
    );
  }

  Widget _buildInstitutionTile(HealthCenter c) {
    return Padding(
      padding: const EdgeInsets.all(16),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Expanded(
                child: Text(
                  c.name,
                  style: const TextStyle(
                    fontWeight: FontWeight.w700,
                    fontSize: 14.5,
                    color: AppColors.ink,
                    height: 1.3,
                  ),
                ),
              ),
              const SizedBox(width: 8),
              AppStatusBadge(
                label: c.city,
                background: AppColors.surfaceMuted,
                foreground: AppColors.inkSecondary,
              ),
            ],
          ),
          const SizedBox(height: 4),
          Text(
            c.department,
            style: const TextStyle(
              color: AppColors.teal,
              fontWeight: FontWeight.w600,
              fontSize: 12.5,
            ),
          ),
          const SizedBox(height: 10),
          Row(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              const Padding(
                padding: EdgeInsets.only(top: 1),
                child: Icon(Icons.location_on_outlined, size: 15, color: AppColors.inkMuted),
              ),
              const SizedBox(width: 6),
              Expanded(
                child: Text(
                  c.address,
                  style: const TextStyle(fontSize: 12.5, color: AppColors.inkSecondary, height: 1.35),
                ),
              ),
            ],
          ),
          const SizedBox(height: 6),
          Row(
            children: [
              const Icon(Icons.phone_outlined, size: 15, color: AppColors.inkMuted),
              const SizedBox(width: 6),
              Text(
                c.phone,
                style: const TextStyle(
                  fontSize: 12.5,
                  color: AppColors.ink,
                  fontWeight: FontWeight.w600,
                ),
              ),
            ],
          ),
        ],
      ),
    );
  }
}
