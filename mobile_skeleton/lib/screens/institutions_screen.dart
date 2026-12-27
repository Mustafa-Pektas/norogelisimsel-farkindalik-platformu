import 'package:flutter/material.dart';
import 'package:url_launcher/url_launcher.dart';

import '../data/health_centers_data.dart';
import '../models/models.dart';
import '../theme/app_theme.dart';
import '../widgets/app_ui_kit.dart';

class InstitutionsScreen extends StatefulWidget {
  /// Testlerde harici harita/telefon/tarayıcı açılışını doğrulamak için isteğe bağlı kanca.
  final Future<bool> Function(Uri uri)? launchUri;

  const InstitutionsScreen({super.key, this.launchUri});

  @override
  State<InstitutionsScreen> createState() => _InstitutionsScreenState();
}

class _InstitutionsScreenState extends State<InstitutionsScreen> {
  String _selectedCity = '';
  final TextEditingController _searchController = TextEditingController();
  String _searchQuery = '';

  @override
  void dispose() {
    _searchController.dispose();
    super.dispose();
  }

  List<HealthCenter> get _filteredInstitutions {
    final normQuery = normalizeTurkishQuery(_searchQuery);
    return verifiedReferenceHealthCenters.where((c) {
      if (_selectedCity.isNotEmpty && c.city != _selectedCity) {
        return false;
      }
      if (normQuery.isEmpty) return true;
      final haystack = normalizeTurkishQuery(
        '${c.name} ${c.department} ${c.city} ${c.address}',
      );
      return haystack.contains(normQuery);
    }).toList();
  }

  Future<void> _openExternal(Uri uri, String fallbackLabel) async {
    var launched = false;
    try {
      if (widget.launchUri != null) {
        launched = await widget.launchUri!(uri);
      } else {
        launched = await launchUrl(uri, mode: LaunchMode.externalApplication);
      }
    } catch (_) {
      launched = false;
    }
    if (!launched && mounted) {
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(
          content: Text('$fallbackLabel açılamadı.'),
          behavior: SnackBarBehavior.floating,
        ),
      );
    }
  }

  @override
  Widget build(BuildContext context) {
    final institutions = _filteredInstitutions;
    final hasCityFilter = _selectedCity.isNotEmpty;
    final mapsLabel = hasCityFilter
        ? 'Haritada $_selectedCity birimlerini ara'
        : 'Haritada yakınımdakileri ara';

    return Scaffold(
      backgroundColor: AppColors.canvas,
      appBar: AppBar(
        title: const Text('Kurum bilgileri'),
      ),
      body: SingleChildScrollView(
        padding: const EdgeInsets.fromLTRB(16, 16, 16, 24),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
          const Row(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Padding(
                padding: EdgeInsets.only(top: 1.5),
                child: Icon(
                  Icons.verified_user_outlined,
                  size: 16,
                  color: AppColors.inkMuted,
                ),
              ),
              SizedBox(width: 8),
              Expanded(
                child: Text(
                  'Bu uygulama konum izni istemez. Harita ve arama bağlantıları telefonunuzdaki ilgili '
                  'uygulamayı açar; güncel poliklinik ve randevu bilgisini başvurmadan önce MHRS veya '
                  'kurumdan doğrulayın.',
                  style: TextStyle(
                    fontSize: 12,
                    color: AppColors.inkMuted,
                    height: 1.44,
                  ),
                ),
              ),
            ],
          ),
          const SizedBox(height: 16),
          Container(
            width: double.infinity,
            clipBehavior: Clip.antiAlias,
            decoration: BoxDecoration(
              gradient: AppColors.focalSurfaceGradient,
              borderRadius: BorderRadius.circular(20),
              boxShadow: AppShadows.card,
            ),
            child: CustomPaint(
              painter: const SapphireGridBackdrop(gridOpacity: 0.055),
              child: Padding(
                padding: const EdgeInsets.all(18),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text(
                    'Resmi Başvuru ve Harita',
                    style: AppTheme.display(
                      fontSize: 22,
                      color: const Color(0xFFF8FBFA),
                      fontWeight: FontWeight.w600,
                    ),
                  ),
                  const SizedBox(height: 6),
                  Text(
                    'Devlet ve şehir hastanelerinde Çocuk ve Ergen Ruh Sağlığı veya Gelişimsel Pediatri '
                    'polikliniği için MHRS / Alo 182 üzerinden randevu alabilirsiniz.',
                    style: TextStyle(
                      fontSize: 12.5,
                      color: const Color(0xFFF8FBFA).withValues(alpha: 0.78),
                      height: 1.44,
                    ),
                  ),
                  const SizedBox(height: 14),
                  SizedBox(
                    width: double.infinity,
                    child: FilledButton.icon(
                      key: const ValueKey('inst-open-maps-nearby'),
                      style: FilledButton.styleFrom(
                        backgroundColor: const Color(0xFFF8FBFA),
                        foregroundColor: AppColors.forestDeep,
                        minimumSize: const Size(double.infinity, 48),
                      ),
                      onPressed: () => _openExternal(
                        buildNearbyMapsSearchUri(
                          city: hasCityFilter ? _selectedCity : null,
                        ),
                        'Harita uygulaması',
                      ),
                      icon: const Icon(Icons.map_outlined, size: 18),
                      label: Text(mapsLabel),
                    ),
                  ),
                  const SizedBox(height: 10),
                  Wrap(
                    spacing: 8,
                    runSpacing: 8,
                    children: [
                      OutlinedButton.icon(
                        key: const ValueKey('inst-open-mhrs'),
                        style: OutlinedButton.styleFrom(
                          backgroundColor: Colors.white.withValues(alpha: 0.10),
                          foregroundColor: const Color(0xFFF8FBFA),
                          side: BorderSide(color: Colors.white.withValues(alpha: 0.22)),
                        ),
                        onPressed: () => _openExternal(
                          mhrsAppointmentUri,
                          'MHRS (mhrs.gov.tr)',
                        ),
                        icon: const Icon(Icons.calendar_month_outlined, size: 17, color: AppColors.amberGlow),
                        label: const Text('MHRS Randevu'),
                      ),
                      OutlinedButton.icon(
                        key: const ValueKey('inst-call-182'),
                        style: OutlinedButton.styleFrom(
                          backgroundColor: Colors.white.withValues(alpha: 0.10),
                          foregroundColor: const Color(0xFFF8FBFA),
                          side: BorderSide(color: Colors.white.withValues(alpha: 0.22)),
                        ),
                        onPressed: () => _openExternal(
                          alo182PhoneUri,
                          'Alo 182 telefon araması',
                        ),
                        icon: const Icon(Icons.phone_outlined, size: 17, color: AppColors.amberGlow),
                        label: const Text('Alo 182 Ara'),
                      ),
                    ],
                  ),
                ],
              ),
              ),
            ),
          ),
          const SizedBox(height: 22),
          const AppSectionHeader(
            title: 'Referans Sağlık Kurumları',
            subtitle:
                'Türkiye genelindeki bölgesel kamu ve üniversite hastanelerinin çocuk ruh sağlığı birimleri.',
          ),
          Card(
            child: Padding(
              padding: const EdgeInsets.all(12),
              child: Column(
                children: [
                  DropdownButtonFormField<String>(
                    key: const ValueKey('inst-city-dropdown'),
                    initialValue: _selectedCity,
                    isExpanded: true,
                    decoration: const InputDecoration(
                      labelText: 'İl seçin (81 il)',
                      prefixIcon: Icon(Icons.location_city_outlined, size: 19),
                      border: OutlineInputBorder(),
                      isDense: true,
                    ),
                    items: [
                      const DropdownMenuItem<String>(
                        value: '',
                        child: Text('Tüm iller (81 il)'),
                      ),
                      for (final province in turkishProvinces)
                        DropdownMenuItem<String>(
                          value: province,
                          child: Text(province),
                        ),
                    ],
                    onChanged: (value) {
                      setState(() {
                        _selectedCity = value ?? '';
                      });
                    },
                  ),
                  const SizedBox(height: 10),
                  TextField(
                    key: const ValueKey('inst-search-field'),
                    controller: _searchController,
                    onChanged: (value) => setState(() => _searchQuery = value),
                    decoration: InputDecoration(
                      hintText: 'Hastane, il veya birim ara...',
                      prefixIcon: const Icon(Icons.search_rounded, size: 19),
                      suffixIcon: _searchQuery.isNotEmpty
                          ? IconButton(
                              tooltip: 'Aramayı temizle',
                              icon: const Icon(Icons.close_rounded, size: 18),
                              onPressed: () {
                                _searchController.clear();
                                setState(() => _searchQuery = '');
                              },
                            )
                          : null,
                      border: const OutlineInputBorder(),
                      isDense: true,
                    ),
                  ),
                ],
              ),
            ),
          ),
          const SizedBox(height: 12),
          if (institutions.isEmpty)
            _buildEmptyCityFallbackCard(hasCityFilter)
          else
            Container(
              decoration: BoxDecoration(
                color: AppColors.surface,
                borderRadius: BorderRadius.circular(18),
                border: Border.all(color: AppColors.border),
              ),
              clipBehavior: Clip.antiAlias,
              child: Column(
                children: [
                  for (var i = 0; i < institutions.length; i++) ...[
                    if (i > 0) const Divider(height: 1, indent: 16, endIndent: 16),
                    _buildInstitutionTile(institutions[i]),
                  ],
                ],
              ),
            ),
          ],
        ),
      ),
    );
  }

  Widget _buildEmptyCityFallbackCard(bool hasCityFilter) {
    final targetCity = hasCityFilter ? _selectedCity : null;
    final title = targetCity != null
        ? '$targetCity için sabit referans listesinde kayıt yok'
        : 'Aramanızla eşleşen sabit kayıt bulunamadı';
    final description = targetCity != null
        ? '$targetCity ilindeki güncel devlet, şehir ve üniversite hastanelerinin Çocuk ve Ergen Ruh Sağlığı '
            'birimlerini doğrudan haritada görebilir veya MHRS / Alo 182 üzerinden randevu alabilirsiniz.'
        : 'Farklı bir anahtar kelime deneyebilir ya da doğrudan haritada veya MHRS üzerinden arama yapabilirsiniz.';

    return Card(
      key: const ValueKey('inst-city-fallback-card'),
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(
              title,
              style: const TextStyle(
                fontWeight: FontWeight.w700,
                fontSize: 14,
                color: AppColors.ink,
              ),
            ),
            const SizedBox(height: 6),
            Text(
              description,
              style: const TextStyle(
                fontSize: 12.5,
                color: AppColors.inkSecondary,
                height: 1.4,
              ),
            ),
            const SizedBox(height: 12),
            Wrap(
              spacing: 8,
              runSpacing: 8,
              children: [
                FilledButton.icon(
                  key: const ValueKey('inst-fallback-maps'),
                  onPressed: () => _openExternal(
                    buildNearbyMapsSearchUri(city: targetCity),
                    'Harita uygulaması',
                  ),
                  icon: const Icon(Icons.map_outlined, size: 17),
                  label: Text(
                    targetCity != null
                        ? 'Haritada $targetCity ara'
                        : 'Haritada ara',
                  ),
                ),
                OutlinedButton.icon(
                  onPressed: () => _openExternal(
                    mhrsAppointmentUri,
                    'MHRS (mhrs.gov.tr)',
                  ),
                  icon: const Icon(Icons.calendar_month_outlined, size: 17),
                  label: const Text('MHRS Randevu'),
                ),
              ],
            ),
          ],
        ),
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
                child: Icon(
                  Icons.location_on_outlined,
                  size: 15,
                  color: AppColors.inkMuted,
                ),
              ),
              const SizedBox(width: 6),
              Expanded(
                child: Text(
                  c.address,
                  style: const TextStyle(
                    fontSize: 12.5,
                    color: AppColors.inkSecondary,
                    height: 1.35,
                  ),
                ),
              ),
            ],
          ),
          const SizedBox(height: 6),
          Row(
            children: [
              const Icon(
                Icons.phone_outlined,
                size: 15,
                color: AppColors.inkMuted,
              ),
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
          const SizedBox(height: 10),
          Wrap(
            spacing: 8,
            runSpacing: 6,
            children: [
              OutlinedButton.icon(
                onPressed: () => _openExternal(
                  buildCenterMapsUri(c),
                  'Harita uygulaması',
                ),
                icon: const Icon(Icons.directions_outlined, size: 16),
                label: const Text('Haritada göster'),
              ),
              OutlinedButton.icon(
                onPressed: () => _openExternal(
                  buildPhoneDialUri(c.phone),
                  'Telefon araması',
                ),
                icon: const Icon(Icons.call_outlined, size: 16),
                label: const Text('Ara'),
              ),
            ],
          ),
        ],
      ),
    );
  }
}
