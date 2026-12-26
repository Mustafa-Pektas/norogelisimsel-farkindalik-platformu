import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:neuro_awareness_app/data/health_centers_data.dart';
import 'package:neuro_awareness_app/screens/institutions_screen.dart';
import 'package:neuro_awareness_app/theme/app_theme.dart';

void main() {
  test('81 il listesi eksiksiz ve tüm referans kurum kayıtları tutarlıdır', () {
    expect(turkishProvinces, hasLength(81));
    expect(turkishProvinces.toSet(), hasLength(81));
    expect(verifiedReferenceHealthCenters.length, greaterThanOrEqualTo(15));

    for (final center in verifiedReferenceHealthCenters) {
      expect(turkishProvinces, contains(center.city));
      expect(center.name.trim(), isNotEmpty);
      expect(center.department.trim(), isNotEmpty);
      expect(center.address.trim(), isNotEmpty);
      expect(buildPhoneDialUri(center.phone).scheme, 'tel');
      expect(buildPhoneDialUri(center.phone).path.length, greaterThanOrEqualTo(10));
      expect(buildCenterMapsUri(center).host, 'www.google.com');
    }

    // Eski yanlış Ankara Üni Rektörlük adresi artık bulunmamalı
    expect(
      verifiedReferenceHealthCenters.any((c) => c.address.contains('Dögol')),
      isFalse,
    );
  });

  test('Harita ve arama yardımcıları Türkçe karakterleri doğru işler', () {
    final nearby = buildNearbyMapsSearchUri();
    expect(nearby.host, 'www.google.com');
    expect(nearby.queryParameters['query'], contains('Çocuk ve Ergen Ruh Sağlığı'));

    final mugla = buildNearbyMapsSearchUri(city: 'Muğla');
    expect(mugla.queryParameters['query'], startsWith('Muğla '));

    expect(normalizeTurkishQuery('İzmir Çapa Eskişehir'), 'izmir capa eskisehir');
  });

  testWidgets('InstitutionsScreen MHRS, Alo 182, harita ve 81 il yedeğini konum izinsiz çalıştırır', (tester) async {
    final launched = <Uri>[];

    await tester.pumpWidget(
      MaterialApp(
        theme: AppTheme.light,
        home: InstitutionsScreen(
          launchUri: (uri) async {
            launched.add(uri);
            return true;
          },
        ),
      ),
    );
    await tester.pumpAndSettle();

    // Hızlı resmi başvuru düğmeleri
    await tester.tap(find.byKey(const ValueKey('inst-open-maps-nearby')));
    await tester.pumpAndSettle();
    expect(launched.last.host, 'www.google.com');
    expect(launched.last.queryParameters['query'], 'Çocuk ve Ergen Ruh Sağlığı Hastanesi');

    await tester.tap(find.byKey(const ValueKey('inst-open-mhrs')));
    await tester.pumpAndSettle();
    expect(launched.last, mhrsAppointmentUri);

    await tester.tap(find.byKey(const ValueKey('inst-call-182')));
    await tester.pumpAndSettle();
    expect(launched.last, alo182PhoneUri);

    // Türkçe arama filtresi (küçük i ile İzmir)
    final searchField = find.byKey(const ValueKey('inst-search-field'));
    await tester.ensureVisible(searchField);
    await tester.enterText(searchField, 'izmir');
    await tester.pumpAndSettle();
    expect(find.textContaining('Ege Üniversitesi'), findsOneWidget);
    expect(find.textContaining('Dokuz Eylül Üniversitesi'), findsOneWidget);
    expect(find.textContaining('Hacettepe'), findsNothing);

    // Kurum kartındaki Haritada göster & Ara düğmeleri
    final mapBtn = find.widgetWithText(OutlinedButton, 'Haritada göster').first;
    await tester.ensureVisible(mapBtn);
    await tester.tap(mapBtn);
    await tester.pumpAndSettle();
    expect(launched.last.queryParameters['query'], contains('Ege Üniversitesi'));

    final callBtn = find.widgetWithText(OutlinedButton, 'Ara').first;
    await tester.ensureVisible(callBtn);
    await tester.tap(callBtn);
    await tester.pumpAndSettle();
    expect(launched.last.scheme, 'tel');
    expect(launched.last.path, '02323434343');

    // Aramayı temizle ve sabit kaydı olmayan bir il (Muğla) seç
    await tester.tap(find.byTooltip('Aramayı temizle'));
    await tester.pumpAndSettle();

    final cityDropdown = find.byKey(const ValueKey('inst-city-dropdown'));
    await tester.ensureVisible(cityDropdown);
    await tester.tap(cityDropdown);
    await tester.pumpAndSettle();
    final muglaFinder = find.text('Muğla');
    await tester.scrollUntilVisible(
      muglaFinder,
      250,
      scrollable: find.byType(Scrollable).last,
    );
    await tester.tap(muglaFinder.last);
    await tester.pumpAndSettle();

    expect(find.byKey(const ValueKey('inst-city-fallback-card')), findsOneWidget);
    final fallbackMapBtn = find.byKey(const ValueKey('inst-fallback-maps'));
    await tester.ensureVisible(fallbackMapBtn);
    await tester.tap(fallbackMapBtn);
    await tester.pumpAndSettle();
    expect(launched.last.queryParameters['query'], contains('Muğla'));
  });

  testWidgets('Harici uygulama açılamadığında çökmeden uyarı gösterir', (tester) async {
    await tester.pumpWidget(
      MaterialApp(
        theme: AppTheme.light,
        home: InstitutionsScreen(
          launchUri: (_) async => false,
        ),
      ),
    );
    await tester.pumpAndSettle();

    await tester.tap(find.byKey(const ValueKey('inst-open-mhrs')));
    await tester.pumpAndSettle();
    expect(find.textContaining('açılamadı'), findsOneWidget);
    expect(tester.takeException(), isNull);
  });
}
