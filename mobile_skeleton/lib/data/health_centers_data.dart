import '../models/models.dart';

/// Türkiye'nin 81 ili (Türkçe alfabetik sıra).
const List<String> turkishProvinces = [
  'Adana',
  'Adıyaman',
  'Afyonkarahisar',
  'Ağrı',
  'Aksaray',
  'Amasya',
  'Ankara',
  'Antalya',
  'Ardahan',
  'Artvin',
  'Aydın',
  'Balıkesir',
  'Bartın',
  'Batman',
  'Bayburt',
  'Bilecik',
  'Bingöl',
  'Bitlis',
  'Bolu',
  'Burdur',
  'Bursa',
  'Çanakkale',
  'Çankırı',
  'Çorum',
  'Denizli',
  'Diyarbakır',
  'Düzce',
  'Edirne',
  'Elazığ',
  'Erzincan',
  'Erzurum',
  'Eskişehir',
  'Gaziantep',
  'Giresun',
  'Gümüşhane',
  'Hakkâri',
  'Hatay',
  'Iğdır',
  'Isparta',
  'İstanbul',
  'İzmir',
  'Kahramanmaraş',
  'Karabük',
  'Karaman',
  'Kars',
  'Kastamonu',
  'Kayseri',
  'Kırıkkale',
  'Kırklareli',
  'Kırşehir',
  'Kilis',
  'Kocaeli',
  'Konya',
  'Kütahya',
  'Malatya',
  'Manisa',
  'Mardin',
  'Mersin',
  'Muğla',
  'Muş',
  'Nevşehir',
  'Niğde',
  'Ordu',
  'Osmaniye',
  'Rize',
  'Sakarya',
  'Samsun',
  'Siirt',
  'Sinop',
  'Sivas',
  'Şanlıurfa',
  'Şırnak',
  'Tekirdağ',
  'Tokat',
  'Trabzon',
  'Tunceli',
  'Uşak',
  'Van',
  'Yalova',
  'Yozgat',
  'Zonguldak',
];

/// Türkiye'nin yedi coğrafi bölgesinden resmi kurum kaynaklarıyla doğrulanmış
/// kamu ve üniversite hastaneleri çocuk ruh sağlığı / gelişimsel pediatri birimleri.
const List<HealthCenter> verifiedReferenceHealthCenters = [
  HealthCenter(
    name: 'Ankara Üniversitesi Tıp Fakültesi Cebeci Hastanesi',
    department: 'Çocuk ve Ergen Ruh Sağlığı ve Hastalıkları AD',
    city: 'Ankara',
    phone: '0 (312) 595 60 00',
    address: 'Mamak Cd. No:6, Cebeci / Dikimevi, Mamak / Ankara',
  ),
  HealthCenter(
    name: 'Hacettepe Üniversitesi İhsan Doğramacı Çocuk Hastanesi',
    department: 'Gelişimsel Pediatri ve Çocuk Ruh Sağlığı',
    city: 'Ankara',
    phone: '0 (312) 305 50 00',
    address: 'Sıhhiye Yerleşkesi, Altındağ / Ankara',
  ),
  HealthCenter(
    name: 'İstanbul Üniversitesi İstanbul Tıp Fakültesi (Çapa)',
    department: 'Çocuk ve Ergen Ruh Sağlığı ve Hastalıkları AD',
    city: 'İstanbul',
    phone: '0 (212) 414 20 00',
    address: 'Millet Cd., Topkapı / Şehremini, Fatih / İstanbul',
  ),
  HealthCenter(
    name: 'İstanbul Üniversitesi-Cerrahpaşa Tıp Fakültesi',
    department: 'Çocuk ve Ergen Ruh Sağlığı ve Hastalıkları AD',
    city: 'İstanbul',
    phone: '0 (212) 414 30 00',
    address: 'Kocamustafapaşa Cd. No:53, Cerrahpaşa, Fatih / İstanbul',
  ),
  HealthCenter(
    name: 'Marmara Üniversitesi Pendik Eğitim ve Araştırma Hastanesi',
    department: 'Çocuk ve Ergen Ruh Sağlığı ve Hastalıkları Kliniği',
    city: 'İstanbul',
    phone: '0 (216) 625 45 45',
    address: 'Fevzi Çakmak Mah., Muhsin Yazıcıoğlu Cd. No:10, Pendik / İstanbul',
  ),
  HealthCenter(
    name: 'Ege Üniversitesi Tıp Fakültesi Hastanesi',
    department: 'Çocuk ve Ergen Ruh Sağlığı ve Hastalıkları AD',
    city: 'İzmir',
    phone: '0 (232) 343 43 43',
    address: 'Üniversite Cd., Bornova / İzmir',
  ),
  HealthCenter(
    name: 'Dokuz Eylül Üniversitesi Araştırma ve Uygulama Hastanesi',
    department: 'Çocuk ve Ergen Ruh Sağlığı ve Hastalıkları AD',
    city: 'İzmir',
    phone: '0 (232) 412 22 22',
    address: 'İnciraltı Mah., Mithatpaşa Cd. No:1606, Balçova / İzmir',
  ),
  HealthCenter(
    name: 'Bursa Uludağ Üniversitesi Hastanesi',
    department: 'Çocuk ve Ergen Ruh Sağlığı ve Hastalıkları AD',
    city: 'Bursa',
    phone: '0 (224) 295 00 00',
    address: 'Görükle Kampüsü, Üniversite-1 Cd. No:406, Nilüfer / Bursa',
  ),
  HealthCenter(
    name: 'Kocaeli Üniversitesi Araştırma ve Uygulama Hastanesi',
    department: 'Çocuk ve Ergen Ruh Sağlığı ve Hastalıkları AD',
    city: 'Kocaeli',
    phone: '0 (262) 303 75 75',
    address: 'Umuttepe Yerleşkesi, İzmit / Kocaeli',
  ),
  HealthCenter(
    name: 'Akdeniz Üniversitesi Hastanesi',
    department: 'Çocuk ve Ergen Ruh Sağlığı ve Hastalıkları AD',
    city: 'Antalya',
    phone: '0 (242) 249 60 00',
    address: 'Pınarbaşı Mah., Dumlupınar Blv., Konyaaltı / Antalya',
  ),
  HealthCenter(
    name: 'Çukurova Üniversitesi Tıp Fakültesi Balcalı Hastanesi',
    department: 'Çocuk ve Ergen Ruh Sağlığı ve Hastalıkları AD',
    city: 'Adana',
    phone: '0 (322) 338 60 60',
    address: 'Balcalı Yerleşkesi, Sarıçam / Adana',
  ),
  HealthCenter(
    name: 'Selçuk Üniversitesi Tıp Fakültesi Hastanesi',
    department: 'Çocuk ve Ergen Ruh Sağlığı ve Hastalıkları AD',
    city: 'Konya',
    phone: '0 (332) 241 50 00',
    address: 'Akademi Mah., Yeni İstanbul Cd. No:313, Selçuklu / Konya',
  ),
  HealthCenter(
    name: 'Erciyes Üniversitesi Tıp Fakültesi Hastaneleri',
    department: 'Çocuk ve Ergen Ruh Sağlığı Polikliniği',
    city: 'Kayseri',
    phone: '0 (352) 207 66 66',
    address: 'Köşk Mah., Prof. Dr. Turhan Feyzioğlu Cd., Melikgazi / Kayseri',
  ),
  HealthCenter(
    name: 'Eskişehir Osmangazi Üniversitesi (ESOGÜ) Hastanesi',
    department: 'Çocuk ve Ergen Ruh Sağlığı ve Hastalıkları AD',
    city: 'Eskişehir',
    phone: '0 (222) 239 29 79',
    address: 'Büyükdere Mah., Meşelik Kampüsü, Odunpazarı / Eskişehir',
  ),
  HealthCenter(
    name: 'Ondokuz Mayıs Üniversitesi (OMÜ) Tıp Fakültesi Hastanesi',
    department: 'Çocuk ve Ergen Ruh Sağlığı ve Hastalıkları AD',
    city: 'Samsun',
    phone: '0 (362) 312 19 19',
    address: 'Rektörlük Kampüsü, Atakum / Samsun',
  ),
  HealthCenter(
    name: 'Karadeniz Teknik Üniversitesi (KTÜ) Farabi Hastanesi',
    department: 'Çocuk ve Ergen Ruh Sağlığı ve Hastalıkları AD',
    city: 'Trabzon',
    phone: '0 (462) 377 50 00',
    address: 'Farabi Yerleşkesi, Ortahisar / Trabzon',
  ),
  HealthCenter(
    name: 'Gaziantep Üniversitesi Şahinbey Araştırma ve Uygulama Hastanesi',
    department: 'Çocuk ve Ergen Ruh Sağlığı',
    city: 'Gaziantep',
    phone: '0 (342) 360 60 60',
    address: 'Üniversite Blv., Şahinbey / Gaziantep',
  ),
  HealthCenter(
    name: 'Atatürk Üniversitesi Araştırma Hastanesi',
    department: 'Çocuk ve Ergen Ruh Sağlığı ve Hastalıkları AD',
    city: 'Erzurum',
    phone: '0 (442) 344 66 66',
    address: 'Üniversite Mah., Prof. Dr. Kemal Bıyıkoğlu Cd. No:153, Yakutiye / Erzurum',
  ),
  HealthCenter(
    name: 'Dicle Üniversitesi Çocuk Hastanesi',
    department: 'Çocuk ve Ergen Ruh Sağlığı',
    city: 'Diyarbakır',
    phone: '0 (850) 480 21 00',
    address: 'Dicle Üniversitesi Kampüsü, Silvan Yolu, Sur / Diyarbakır',
  ),
];

final Uri mhrsAppointmentUri = Uri.parse('https://mhrs.gov.tr');
final Uri alo182PhoneUri = Uri(scheme: 'tel', path: '182');

/// Konum izni gerektirmeden Google Haritalar'da Çocuk ve Ergen Ruh Sağlığı araması oluşturur.
Uri buildNearbyMapsSearchUri({String? city}) {
  final trimmed = city?.trim() ?? '';
  final query = trimmed.isNotEmpty
      ? '$trimmed Çocuk ve Ergen Ruh Sağlığı Hastanesi'
      : 'Çocuk ve Ergen Ruh Sağlığı Hastanesi';
  return Uri.https('www.google.com', '/maps/search/', {
    'api': '1',
    'query': query,
  });
}

/// Belirli bir sağlık kurumunu Google Haritalar'da açacak arama adresini oluşturur.
Uri buildCenterMapsUri(HealthCenter center) {
  return Uri.https('www.google.com', '/maps/search/', {
    'api': '1',
    'query': '${center.name}, ${center.city}',
  });
}

/// Telefon numarasındaki boşluk ve parantezleri temizleyerek `tel:` URI'si üretir.
Uri buildPhoneDialUri(String phone) {
  final cleaned = phone.replaceAll(RegExp(r'[^0-9+]'), '');
  return Uri(scheme: 'tel', path: cleaned);
}

/// Türkçe büyük/küçük harf farklarını ve aksanları normalize ederek arama yapmayı kolaylaştırır.
String normalizeTurkishQuery(String input) {
  return input
      .replaceAll('İ', 'i')
      .replaceAll('I', 'ı')
      .toLowerCase()
      .replaceAll('â', 'a')
      .replaceAll('î', 'i')
      .replaceAll('û', 'u')
      .replaceAll('ç', 'c')
      .replaceAll('ğ', 'g')
      .replaceAll('ı', 'i')
      .replaceAll('ö', 'o')
      .replaceAll('ş', 's')
      .replaceAll('ü', 'u')
      .trim();
}
