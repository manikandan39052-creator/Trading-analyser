import 'dart:async';
import 'dart:convert';

import 'package:flutter/foundation.dart' show kIsWeb;
import 'package:material_ui/material_ui.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:web_socket_channel/web_socket_channel.dart';

import '../core/theme.dart';
import '../services/api_service.dart';

class ChatEntry {
  final String role;
  final String content;
  final List<String> toolsUsed;
  final String? timestamp;
  final String? llmMode;

  ChatEntry({
    required this.role,
    required this.content,
    this.toolsUsed = const [],
    this.timestamp,
    this.llmMode,
  });

  factory ChatEntry.fromJson(Map<String, dynamic> j) => ChatEntry(
        role: j['role']?.toString() ?? 'assistant',
        content: j['content']?.toString() ?? '',
        toolsUsed: (j['tools_used'] as List?)?.map((e) => e.toString()).toList() ?? const [],
        timestamp: j['created_at']?.toString(),
      );
}

class AppState extends ChangeNotifier {
  static String get _defaultBackendUrl =>
      kIsWeb ? Uri.base.origin : 'http://10.0.2.2:8000';

  final ApiService api = ApiService(baseUrl: _defaultBackendUrl);

  // Settings (persisted locally — zero private API keys stored on client!)
  String backendUrl = _defaultBackendUrl;
  String preferredMarket = 'CRYPTO';
  String defaultTimeframe = '1h';
  int refreshSeconds = 20;
  String accentName = 'blue';
  String chatStyle = 'balanced';
  Map<String, bool> notificationPrefs = {
    'price_alerts': true,
    'trend_changes': true,
    'new_signals': true,
    'momentum_alerts': true,
    'volatility_alerts': true,
    'connection_failures': true,
  };

  // Auth
  String? token;
  Map<String, dynamic>? user;
  bool get isAuthenticated => token != null && user != null;

  // Connectivity & Market Data
  bool backendOnline = false;
  bool loadingOverview = false;
  String? overviewError;
  Map<String, dynamic>? overview;
  Map<String, dynamic>? systemStatus;
  List<Map<String, dynamic>> news = [];
  List<Map<String, dynamic>> assetsCatalog = [];
  final Map<String, Map<String, dynamic>> liveQuotes = {};

  // Watchlist
  List<Map<String, dynamic>> watchlist = [];
  bool loadingWatchlist = false;
  String? watchlistError;

  // Alerts
  List<Map<String, dynamic>> alerts = [];

  // AI Analyst Chat
  String? activeSessionId;
  List<Map<String, dynamic>> chatSessions = [];
  List<ChatEntry> chatMessages = [];
  bool chatSending = false;
  String? chatError;

  // WebSocket
  WebSocketChannel? _wsChannel;
  StreamSubscription? _wsSub;
  Timer? _wsReconnectTimer;
  bool wsConnected = false;

  // Navigation request from child screens (e.g. "Ask AI about BTCUSDT")
  int currentTab = 0;
  String? pendingChatPrompt;

  Color get accentColor {
    switch (accentName) {
      case 'purple':
        return AppColors.aiPurple;
      case 'emerald':
        return AppColors.bull;
      case 'cyan':
        return AppColors.aiCyan;
      default:
        return AppColors.aiBlue;
    }
  }

  Future<void> init() async {
    final prefs = await SharedPreferences.getInstance();
    backendUrl = prefs.getString('backend_url') ?? _defaultBackendUrl;
    preferredMarket = prefs.getString('preferred_market') ?? 'CRYPTO';
    defaultTimeframe = prefs.getString('default_timeframe') ?? '1h';
    refreshSeconds = prefs.getInt('refresh_seconds') ?? 20;
    accentName = prefs.getString('accent_name') ?? 'blue';
    chatStyle = prefs.getString('chat_style') ?? 'balanced';
    token = prefs.getString('auth_token');
    api.baseUrl = backendUrl;
    api.authToken = token;

    // Load last cached overview for offline visibility (clearly marked stale/cached)
    final cachedOv = prefs.getString('cached_overview');
    if (cachedOv != null) {
      try {
        overview = jsonDecode(cachedOv) as Map<String, dynamic>;
      } catch (_) {}
    }

    notifyListeners();
    await refreshAll();
    _connectWs();
  }

  Future<void> refreshAll() async {
    await Future.wait([
      checkBackendStatus(),
      loadOverview(),
      loadAssets(),
      loadNews(),
      if (token != null) loadMe(),
    ]);
    if (isAuthenticated) {
      await loadWatchlist();
    }
    await Future.wait([loadChatSessions(), loadAlerts()]);
  }

  Future<void> checkBackendStatus() async {
    try {
      systemStatus = await api.systemStatus();
      backendOnline = true;
    } catch (_) {
      backendOnline = false;
    }
    notifyListeners();
  }

  Future<void> loadOverview() async {
    loadingOverview = true;
    overviewError = null;
    notifyListeners();
    try {
      final data = await api.marketOverview();
      overview = data;
      backendOnline = true;
      // Populate quick quotes cache
      final markets = data['markets'] as Map<String, dynamic>? ?? {};
      for (final list in markets.values) {
        if (list is List) {
          for (final item in list) {
            if (item is Map<String, dynamic> && item['symbol'] != null) {
              liveQuotes[item['symbol'].toString()] = item;
            }
          }
        }
      }
      final prefs = await SharedPreferences.getInstance();
      await prefs.setString('cached_overview', jsonEncode(data));
    } catch (e) {
      backendOnline = false;
      overviewError = e.toString();
    } finally {
      loadingOverview = false;
      notifyListeners();
    }
  }

  Future<void> loadAssets() async {
    try {
      final data = await api.listAssets();
      assetsCatalog = ((data['assets'] as List?) ?? [])
          .whereType<Map<String, dynamic>>()
          .toList();
      notifyListeners();
    } catch (_) {}
  }

  Future<void> loadNews() async {
    try {
      final data = await api.getNews(limit: 12);
      news = ((data['articles'] as List?) ?? [])
          .whereType<Map<String, dynamic>>()
          .toList();
      notifyListeners();
    } catch (_) {}
  }

  Future<void> loadMe() async {
    if (token == null) return;
    try {
      final data = await api.me();
      user = data['user'] as Map<String, dynamic>?;
      if (user != null) {
        preferredMarket = user!['preferred_market']?.toString() ?? preferredMarket;
        defaultTimeframe = user!['default_timeframe']?.toString() ?? defaultTimeframe;
        refreshSeconds = (user!['refresh_interval_sec'] as num?)?.toInt() ?? refreshSeconds;
      }
      notifyListeners();
    } catch (e) {
      if (e is ApiException && e.statusCode == 401) {
        await logout();
      }
    }
  }

  Future<void> login(String email, String password) async {
    final data = await api.login(email, password);
    token = data['access_token']?.toString();
    user = data['user'] as Map<String, dynamic>?;
    api.authToken = token;
    final prefs = await SharedPreferences.getInstance();
    if (token != null) await prefs.setString('auth_token', token!);
    notifyListeners();
    await loadWatchlist();
    await loadChatSessions();
  }

  Future<void> register(String email, String password, String name) async {
    final data = await api.register(email, password, name);
    token = data['access_token']?.toString();
    user = data['user'] as Map<String, dynamic>?;
    api.authToken = token;
    final prefs = await SharedPreferences.getInstance();
    if (token != null) await prefs.setString('auth_token', token!);
    notifyListeners();
    await loadWatchlist();
  }

  Future<void> logout() async {
    token = null;
    user = null;
    watchlist = [];
    api.authToken = null;
    final prefs = await SharedPreferences.getInstance();
    await prefs.remove('auth_token');
    notifyListeners();
  }

  Future<void> setBackendUrl(String url) async {
    final cleaned = url.trim().replaceAll(RegExp(r'/+$'), '');
    backendUrl = cleaned;
    api.baseUrl = cleaned;
    final prefs = await SharedPreferences.getInstance();
    await prefs.setString('backend_url', cleaned);
    _disconnectWs();
    notifyListeners();
    await refreshAll();
    _connectWs();
  }

  Future<void> updateLocalSettings({
    String? market,
    String? timeframe,
    int? refresh,
    String? accent,
    String? style,
    Map<String, bool>? notifPrefs,
  }) async {
    final prefs = await SharedPreferences.getInstance();
    if (market != null) {
      preferredMarket = market;
      await prefs.setString('preferred_market', market);
    }
    if (timeframe != null) {
      defaultTimeframe = timeframe;
      await prefs.setString('default_timeframe', timeframe);
    }
    if (refresh != null) {
      refreshSeconds = refresh;
      await prefs.setInt('refresh_seconds', refresh);
    }
    if (accent != null) {
      accentName = accent;
      await prefs.setString('accent_name', accent);
    }
    if (style != null) {
      chatStyle = style;
      await prefs.setString('chat_style', style);
    }
    if (notifPrefs != null) {
      notificationPrefs = Map<String, bool>.from(notifPrefs);
    }
    notifyListeners();
    if (isAuthenticated) {
      try {
        await api.updatePreferences({
          'preferred_market': preferredMarket,
          'default_timeframe': defaultTimeframe,
          'refresh_interval_sec': refreshSeconds,
          'chat_style': chatStyle,
          'notification_prefs': notificationPrefs,
        });
      } catch (_) {}
    }
  }

  // --- Watchlist ---
  Future<void> loadWatchlist() async {
    if (!isAuthenticated) return;
    loadingWatchlist = true;
    watchlistError = null;
    notifyListeners();
    try {
      final data = await api.getWatchlist();
      watchlist = ((data['items'] as List?) ?? [])
          .whereType<Map<String, dynamic>>()
          .toList();
    } catch (e) {
      watchlistError = e.toString();
    } finally {
      loadingWatchlist = false;
      notifyListeners();
    }
  }

  bool isInWatchlist(String symbol) {
    final s = symbol.toUpperCase();
    return watchlist.any((w) => w['symbol']?.toString().toUpperCase() == s);
  }

  Future<void> toggleWatchlist(String symbol) async {
    if (!isAuthenticated) {
      throw ApiException('Sign in from Profile tab to sync your watchlist.');
    }
    if (isInWatchlist(symbol)) {
      await api.removeWatchlist(symbol);
    } else {
      await api.addWatchlist(symbol);
    }
    await loadWatchlist();
  }

  // --- Alerts ---
  Future<void> loadAlerts() async {
    try {
      final data = await api.getAlerts();
      alerts = ((data['alerts'] as List?) ?? [])
          .whereType<Map<String, dynamic>>()
          .toList();
      notifyListeners();
    } catch (_) {}
  }

  Future<void> createPriceAlert(String symbol, String type, double target) async {
    await api.createAlert({
      'symbol': symbol,
      'alert_type': type,
      'target_value': target,
    });
    await loadAlerts();
  }

  Future<void> removeAlert(int id) async {
    await api.deleteAlert(id);
    await loadAlerts();
  }

  // --- AI Analyst Chat ---
  Future<void> loadChatSessions() async {
    try {
      final data = await api.listChatSessions();
      chatSessions = ((data['sessions'] as List?) ?? [])
          .whereType<Map<String, dynamic>>()
          .toList();
      notifyListeners();
    } catch (_) {}
  }

  Future<void> openChatSession(String sid) async {
    try {
      final data = await api.getChatSession(sid);
      activeSessionId = sid;
      chatMessages = ((data['messages'] as List?) ?? [])
          .whereType<Map<String, dynamic>>()
          .map(ChatEntry.fromJson)
          .toList();
      chatError = null;
      notifyListeners();
    } catch (e) {
      chatError = e.toString();
      notifyListeners();
    }
  }

  void startNewChat() {
    activeSessionId = null;
    chatMessages = [];
    chatError = null;
    notifyListeners();
  }

  Future<void> deleteActiveOrSession(String sid) async {
    await api.deleteChatSession(sid);
    if (activeSessionId == sid) {
      startNewChat();
    }
    await loadChatSessions();
  }

  Future<void> sendChatMessage(String text) async {
    final trimmed = text.trim();
    if (trimmed.isEmpty || chatSending) return;
    chatError = null;
    chatMessages.add(ChatEntry(
      role: 'user',
      content: trimmed,
      timestamp: DateTime.now().toUtc().toIso8601String(),
    ));
    chatSending = true;
    notifyListeners();

    try {
      final data = await api.chat(trimmed, sessionId: activeSessionId, interval: defaultTimeframe);
      activeSessionId = data['session_id']?.toString();
      chatMessages.add(ChatEntry(
        role: 'assistant',
        content: data['reply']?.toString() ?? '',
        toolsUsed: (data['tools_used'] as List?)?.map((e) => e.toString()).toList() ?? const [],
        timestamp: data['created_at']?.toString(),
        llmMode: data['llm_mode']?.toString(),
      ));
      await loadChatSessions();
    } catch (e) {
      chatError = e.toString();
      chatMessages.add(ChatEntry(
        role: 'assistant',
        content: 'Connection error while contacting AI Analyst backend: $e\n\nPlease verify the backend URL in **Profile → Backend & Connection**.',
        timestamp: DateTime.now().toUtc().toIso8601String(),
      ));
    } finally {
      chatSending = false;
      notifyListeners();
    }
  }

  void askAiAbout(String symbol) {
    pendingChatPrompt = 'Analyse $symbol right now on $defaultTimeframe timeframe';
    currentTab = 2; // AI Analyst tab
    notifyListeners();
  }

  void setTab(int idx) {
    currentTab = idx;
    notifyListeners();
  }

  String? consumePendingChatPrompt() {
    final p = pendingChatPrompt;
    pendingChatPrompt = null;
    return p;
  }

  // --- WebSocket live quote stream ---
  void _connectWs() {
    _disconnectWs();
    try {
      _wsChannel = api.connectMarketStream();
      _wsSub = _wsChannel!.stream.listen(
        (raw) {
          try {
            final msg = jsonDecode(raw.toString()) as Map<String, dynamic>;
            if (msg['type'] == 'connected') {
              wsConnected = true;
              notifyListeners();
            } else if (msg['type'] == 'quote' && msg['data'] is Map<String, dynamic>) {
              final q = msg['data'] as Map<String, dynamic>;
              final sym = q['symbol']?.toString();
              if (sym != null) {
                liveQuotes[sym] = q;
                notifyListeners();
              }
            }
          } catch (_) {}
        },
        onError: (_) {
          wsConnected = false;
          _scheduleWsReconnect();
        },
        onDone: () {
          wsConnected = false;
          _scheduleWsReconnect();
        },
      );
    } catch (_) {
      wsConnected = false;
      _scheduleWsReconnect();
    }
  }

  void _scheduleWsReconnect() {
    _wsReconnectTimer?.cancel();
    _wsReconnectTimer = Timer(const Duration(seconds: 15), () {
      if (backendOnline) _connectWs();
    });
  }

  void _disconnectWs() {
    _wsReconnectTimer?.cancel();
    _wsSub?.cancel();
    _wsChannel?.sink.close();
    wsConnected = false;
  }

  @override
  void dispose() {
    _disconnectWs();
    super.dispose();
  }
}
