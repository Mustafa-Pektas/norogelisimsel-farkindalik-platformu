import 'package:flutter/material.dart';

import '../services/server_api_service.dart';
import '../theme/app_theme.dart';

class ServerSettingsDialog {
  static Future<bool> show(
    BuildContext context, {
    bool showArmSelector = false,
  }) async {
    final currentUrl = await ServerApiService.getBaseUrl();
    final currentKey = await ServerApiService.getAccessKey();
    if (!context.mounted) return false;

    final saved = await showDialog<bool>(
      context: context,
      builder: (_) => _ServerSettingsDialogContent(
        initialUrl: currentUrl,
        initialKey: currentKey,
        showArmSelector: showArmSelector,
      ),
    );

    if (saved == true && context.mounted) {
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(
          content: Text(
            'Sunucu ayarları kaydedildi: ${ServerApiService.baseUrl}',
          ),
          behavior: SnackBarBehavior.floating,
        ),
      );
      return true;
    }
    return false;
  }
}

class _ServerSettingsDialogContent extends StatefulWidget {
  final String initialUrl;
  final String initialKey;
  final bool showArmSelector;

  const _ServerSettingsDialogContent({
    required this.initialUrl,
    required this.initialKey,
    this.showArmSelector = false,
  });

  @override
  State<_ServerSettingsDialogContent> createState() =>
      _ServerSettingsDialogContentState();
}

class _ServerSettingsDialogContentState
    extends State<_ServerSettingsDialogContent> {
  late final TextEditingController _urlController;
  late final TextEditingController _keyController;
  late final Uri? _initialOrigin;
  bool _keyEditedByUser = false;
  String? _testMessage;
  bool? _testOk;
  bool _testing = false;
  bool _obscureKey = true;

  @override
  void initState() {
    super.initState();
    _urlController = TextEditingController(text: widget.initialUrl);
    _keyController = TextEditingController(text: widget.initialKey);
    final normInitial = ServerApiService.normalizeServerUrl(widget.initialUrl);
    _initialOrigin = normInitial.isNotEmpty ? Uri.tryParse(normInitial) : null;
  }

  bool _isDifferentOrigin(String rawUrl) {
    final norm = ServerApiService.normalizeServerUrl(rawUrl);
    final nextUri = Uri.tryParse(norm);
    if (_initialOrigin == null ||
        nextUri == null ||
        !nextUri.hasAuthority ||
        nextUri.host.trim().isEmpty) {
      return false;
    }
    return !ServerApiService.isSameOrigin(_initialOrigin, nextUri);
  }

  void _clearKeyIfOriginChanged(String rawUrl) {
    if (_keyEditedByUser) return;
    if (_keyController.text.trim().isEmpty) return;
    if (_isDifferentOrigin(rawUrl)) {
      _keyController.clear();
      _testOk = false;
      _testMessage =
          'Sunucu adresi değiştiği için önceki erişim anahtarı güvenlik nedeniyle temizlendi; yeni sunucu gerektiriyorsa anahtarını girin.';
    }
  }

  String _effectiveAccessKeyFor(String candidateUrl) {
    if (!_keyEditedByUser && _isDifferentOrigin(candidateUrl)) {
      return '';
    }
    return _keyController.text.trim();
  }

  @override
  void dispose() {
    _urlController.dispose();
    _keyController.dispose();
    super.dispose();
  }

  Future<void> _testConnection() async {
    final candidate = ServerApiService.normalizeServerUrl(_urlController.text);
    final uri = Uri.tryParse(candidate);
    if (candidate.isEmpty || uri == null || !uri.hasAuthority || uri.host.trim().isEmpty) {
      setState(() {
        _testOk = false;
        _testMessage = 'Lütfen geçerli bir sunucu adresi girin (örn. https://sunucu.ornek.com).';
      });
      return;
    }
    if (uri.scheme.toLowerCase() != 'https' && !ServerApiService.isLocalHost(uri.host)) {
      setState(() {
        _testOk = false;
        _testMessage = 'Uzak sunucular için HTTPS adresi zorunludur (yalnız yerel geliştirme adresleri HTTP kullanabilir).';
      });
      return;
    }
    _clearKeyIfOriginChanged(candidate);
    final keyToSend = _effectiveAccessKeyFor(candidate);
    setState(() {
      _testing = true;
      _testMessage = null;
    });
    final status = await ServerApiService.checkConnection(
      testUrl: candidate,
      testAccessKey: keyToSend,
    );
    if (!mounted) return;
    setState(() {
      _testing = false;
      _testOk = status.isFullyReady;
      _testMessage = status.message;
    });
  }

  Future<void> _save() async {
    final candidate = ServerApiService.normalizeServerUrl(_urlController.text);
    final uri = Uri.tryParse(candidate);
    if (candidate.isEmpty || uri == null || !uri.hasAuthority || uri.host.trim().isEmpty) {
      setState(() {
        _testOk = false;
        _testMessage = 'Lütfen geçerli bir sunucu adresi girin (örn. https://sunucu.ornek.com).';
      });
      return;
    }
    if (uri.scheme.toLowerCase() != 'https' && !ServerApiService.isLocalHost(uri.host)) {
      setState(() {
        _testOk = false;
        _testMessage = 'Uzak sunucular için HTTPS adresi zorunludur (yalnız yerel geliştirme adresleri HTTP kullanabilir).';
      });
      return;
    }
    final keyToSave = _effectiveAccessKeyFor(candidate);
    if (keyToSave.isEmpty && _keyController.text.trim().isNotEmpty) {
      setState(() => _clearKeyIfOriginChanged(candidate));
    }
    try {
      await ServerApiService.setBaseUrl(candidate);
      await ServerApiService.setAccessKey(keyToSave);
    } on ArgumentError catch (e) {
      if (!mounted) return;
      setState(() {
        _testOk = false;
        _testMessage = e.message?.toString() ??
            'Geçersiz sunucu adresi. Uzak sunucular için HTTPS kullanın.';
      });
      return;
    } catch (e) {
      if (!mounted) return;
      setState(() {
        _testOk = false;
        _testMessage = 'Sunucu ayarları kaydedilemedi: $e';
      });
      return;
    }
    if (!mounted) return;
    Navigator.of(context).pop(true);
  }

  @override
  Widget build(BuildContext context) {
    return AlertDialog(
      title: const Row(
        children: [
          Icon(Icons.dns_outlined, size: 20, color: Color(0xFF0F172A)),
          SizedBox(width: 8),
          Text('Sunucu Bağlantı Ayarları', style: TextStyle(fontSize: 16)),
        ],
      ),
      content: SingleChildScrollView(
        child: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            const Text(
              'Analiz sunucusunun adresini (HTTPS alan adı veya yerel loopback adresi) ve uzak sunucu kullanıyorsanız erişim anahtarını girin:',
              style: TextStyle(fontSize: 12.5, color: Color(0xFF475569)),
            ),
            const SizedBox(height: 10),
            TextField(
              controller: _urlController,
              keyboardType: TextInputType.url,
              autocorrect: false,
              onChanged: (value) {
                setState(() {
                  _clearKeyIfOriginChanged(value);
                });
              },
              decoration: const InputDecoration(
                labelText: 'Sunucu Adresi',
                hintText: 'https://sunucu.ornek.com',
                border: OutlineInputBorder(),
                isDense: true,
              ),
            ),
            if (widget.showArmSelector) ...[
              const SizedBox(height: 8),
              ActionChip(
                label: const Text(
                  'Emülatör (10.0.2.2)',
                  style: TextStyle(fontSize: 11),
                ),
                onPressed: () {
                  setState(() {
                    _urlController.text = 'http://10.0.2.2:18088';
                    _clearKeyIfOriginChanged(_urlController.text);
                  });
                },
              ),
            ],
            const SizedBox(height: 10),
            TextField(
              controller: _keyController,
              obscureText: _obscureKey,
              autocorrect: false,
              onChanged: (_) {
                _keyEditedByUser = true;
              },
              decoration: InputDecoration(
                labelText: 'Ekip Erişim Anahtarı (opsiyonel)',
                hintText: 'Uzak sunucuda gerekliyse girin',
                border: const OutlineInputBorder(),
                isDense: true,
                suffixIcon: IconButton(
                  icon: Icon(
                    _obscureKey
                        ? Icons.visibility_outlined
                        : Icons.visibility_off_outlined,
                    size: 18,
                  ),
                  onPressed: () => setState(() => _obscureKey = !_obscureKey),
                ),
              ),
            ),
            if (widget.showArmSelector) ...[
              const SizedBox(height: 12),
              const Text(
                'Karşılaştırmada seçilecek kol:',
                style: TextStyle(
                  fontSize: 12,
                  fontWeight: FontWeight.w700,
                  color: AppColors.ink,
                ),
              ),
              const SizedBox(height: 6),
              Wrap(
                spacing: 6,
                runSpacing: 4,
                children: [
                  ChoiceChip(
                    label: const Text(
                      'Kol D: JSON RAG (Yapısal)',
                      style: TextStyle(fontSize: 11),
                    ),
                    selected: ServerApiService.selectedArm == 'D',
                    selectedColor: const Color(0xFFD1FAE5),
                    onSelected: (val) {
                      if (val) {
                        ServerApiService.setSelectedArm('D');
                        setState(() {});
                      }
                    },
                  ),
                  ChoiceChip(
                    label: const Text(
                      'Kol B: Tek MD Kartı',
                      style: TextStyle(fontSize: 11),
                    ),
                    selected: ServerApiService.selectedArm == 'B',
                    selectedColor: const Color(0xFFDBEAFE),
                    onSelected: (val) {
                      if (val) {
                        ServerApiService.setSelectedArm('B');
                        setState(() {});
                      }
                    },
                  ),
                  ChoiceChip(
                    label: const Text(
                      'Kol A: Baseline (Saf)',
                      style: TextStyle(fontSize: 11),
                    ),
                    selected: ServerApiService.selectedArm == 'A',
                    selectedColor: const Color(0xFFE2E8F0),
                    onSelected: (val) {
                      if (val) {
                        ServerApiService.setSelectedArm('A');
                        setState(() {});
                      }
                    },
                  ),
                  ChoiceChip(
                    label: const Text(
                      'Kol C: Full-Context MD',
                      style: TextStyle(fontSize: 11),
                    ),
                    selected: ServerApiService.selectedArm == 'C',
                    selectedColor: const Color(0xFFF3E8FF),
                    onSelected: (val) {
                      if (val) {
                        ServerApiService.setSelectedArm('C');
                        setState(() {});
                      }
                    },
                  ),
                ],
              ),
            ],
            if (_testMessage != null) ...[
              const SizedBox(height: 10),
              Container(
                padding: const EdgeInsets.all(8),
                decoration: BoxDecoration(
                  color: _testOk == true
                      ? const Color(0xFFECFDF5)
                      : const Color(0xFFFEF2F2),
                  borderRadius: BorderRadius.circular(8),
                  border: Border.all(
                    color: _testOk == true
                        ? const Color(0xFF10B981)
                        : const Color(0xFFEF4444),
                  ),
                ),
                child: Text(
                  _testMessage!,
                  style: TextStyle(
                    fontSize: 12,
                    color: _testOk == true
                        ? const Color(0xFF065F46)
                        : const Color(0xFF991B1B),
                  ),
                ),
              ),
            ],
          ],
        ),
      ),
      actions: [
        TextButton(
          onPressed: _testing ? null : _testConnection,
          child: Text(_testing ? 'Test ediliyor...' : 'Test Et'),
        ),
        TextButton(
          onPressed: () => Navigator.of(context).pop(false),
          child: const Text('Kapat'),
        ),
        FilledButton(
          onPressed: _save,
          child: const Text('Kaydet'),
        ),
      ],
    );
  }
}
