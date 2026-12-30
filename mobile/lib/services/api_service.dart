import 'dart:async';
import 'dart:convert';

import 'package:http/http.dart' as http;
import 'package:web_socket_channel/web_socket_channel.dart';

class ApiException implements Exception {
  final int? statusCode;
  final String message;

  ApiException(this.message, {this.statusCode});

  @override
  String toString() => message;
}

class ApiService {
  String baseUrl;
  String? authToken;

  ApiService({this.baseUrl = 'http://10.0.2.2:8000', this.authToken});

  String get _cleanBase => baseUrl.trim().replaceAll(RegExp(r'/+$'), '');

  String get wsBaseUrl {
    final b = _cleanBase;
    if (b.startsWith('https://')) {
      return b.replaceFirst('https://', 'wss://');
    }
    return b.replaceFirst('http://', 'ws://');
  }

  Map<String, String> get _headers => {
        'Content-Type': 'application/json',
        'Accept': 'application/json',
        if (authToken != null && authToken!.isNotEmpty)
          'Authorization': 'Bearer $authToken',
      };

  Uri _uri(String path, [Map<String, String>? query]) {
    final full = '$_cleanBase$path';
    final u = Uri.parse(full);
    if (query == null || query.isEmpty) return u;
    return u.replace(queryParameters: query);
  }

  Future<Map<String, dynamic>> getJson(
    String path, {
    Map<String, String>? query,
    Duration timeout = const Duration(seconds: 22),
  }) async {
    try {
      final resp =
          await http.get(_uri(path, query), headers: _headers).timeout(timeout);
      return _decode(resp);
    } on TimeoutException {
      throw ApiException('Backend request timed out. Check server URL or network.');
    } on http.ClientException {
      throw ApiException('Cannot reach TradeMind AI backend at $_cleanBase');
    } catch (e) {
      if (e is ApiException) rethrow;
      throw ApiException('Network error: $e');
    }
  }

  Future<Map<String, dynamic>> postJson(
    String path,
    Map<String, dynamic> body, {
    Duration timeout = const Duration(seconds: 35),
  }) async {
    try {
      final resp = await http
          .post(_uri(path), headers: _headers, body: jsonEncode(body))
          .timeout(timeout);
      return _decode(resp);
    } on TimeoutException {
      throw ApiException('Request timed out. The server may be busy analysing.');
    } on http.ClientException {
      throw ApiException('Cannot reach TradeMind AI backend at $_cleanBase');
    } catch (e) {
      if (e is ApiException) rethrow;
      throw ApiException('Network error: $e');
    }
  }

  Future<Map<String, dynamic>> putJson(
    String path,
    Map<String, dynamic> body,
  ) async {
    try {
      final resp = await http
          .put(_uri(path), headers: _headers, body: jsonEncode(body))
          .timeout(const Duration(seconds: 15));
      return _decode(resp);
    } catch (e) {
      if (e is ApiException) rethrow;
      throw ApiException('Network error: $e');
    }
  }

  Future<Map<String, dynamic>> deleteJson(String path) async {
    try {
      final resp = await http
          .delete(_uri(path), headers: _headers)
          .timeout(const Duration(seconds: 15));
      return _decode(resp);
    } catch (e) {
      if (e is ApiException) rethrow;
      throw ApiException('Network error: $e');
    }
  }

  Map<String, dynamic> _decode(http.Response resp) {
    Map<String, dynamic> data;
    try {
      final decoded = jsonDecode(resp.body);
      data = decoded is Map<String, dynamic>
          ? decoded
          : {'data': decoded};
    } catch (_) {
      data = {'detail': resp.body};
    }
    if (resp.statusCode >= 200 && resp.statusCode < 300) {
      return data;
    }
    final detail = data['detail']?.toString() ??
        'Server returned HTTP ${resp.statusCode}';
    throw ApiException(detail, statusCode: resp.statusCode);
  }

  WebSocketChannel connectMarketStream() {
    return WebSocketChannel.connect(Uri.parse('$wsBaseUrl/ws/market'));
  }

  // --- High-level domain calls ---
  Future<Map<String, dynamic>> systemStatus() => getJson('/system/status', timeout: const Duration(seconds: 8));
  Future<Map<String, dynamic>> modelVersions() => getJson('/models/versions');
  Future<Map<String, dynamic>> marketOverview() => getJson('/market/overview', timeout: const Duration(seconds: 30));
  Future<Map<String, dynamic>> listAssets({String? market, String? query}) {
    final q = <String, String>{};
    if (market != null && market != 'ALL') q['market'] = market;
    if (query != null && query.trim().isNotEmpty) q['q'] = query.trim();
    return getJson('/market/assets', query: q);
  }

  Future<Map<String, dynamic>> getPrice(String symbol) => getJson('/market/price/${Uri.encodeComponent(symbol)}');
  Future<Map<String, dynamic>> getHistory(String symbol, String interval, {int limit = 160}) =>
      getJson('/market/history/${Uri.encodeComponent(symbol)}', query: {'interval': interval, 'limit': '$limit'});
  Future<Map<String, dynamic>> getTechnical(String symbol, String interval) =>
      getJson('/analysis/technical/${Uri.encodeComponent(symbol)}', query: {'interval': interval});
  Future<Map<String, dynamic>> getTrend(String symbol, String interval) =>
      getJson('/analysis/trend/${Uri.encodeComponent(symbol)}', query: {'interval': interval});
  Future<Map<String, dynamic>> getPrediction(String symbol, String interval) =>
      getJson('/analysis/predict/${Uri.encodeComponent(symbol)}', query: {'interval': interval});
  Future<Map<String, dynamic>> getSignal(String symbol, String interval) =>
      getJson('/analysis/signal/${Uri.encodeComponent(symbol)}', query: {'interval': interval});
  Future<Map<String, dynamic>> getRisk(String symbol, String interval, {double balance = 10000, double riskPct = 1.0}) =>
      getJson('/analysis/risk/${Uri.encodeComponent(symbol)}', query: {
        'interval': interval,
        'balance': balance.toString(),
        'risk_pct': riskPct.toString(),
      });
  Future<Map<String, dynamic>> calcPositionSize(Map<String, dynamic> body) =>
      postJson('/analysis/position-size', body);

  Future<Map<String, dynamic>> scanMarket({
    required String mode,
    String? market,
    String interval = '1h',
    double? minRsi,
    double? maxRsi,
    double? minVolRatio,
  }) {
    final q = <String, String>{'mode': mode, 'interval': interval};
    if (market != null && market != 'ALL') q['market'] = market;
    if (minRsi != null) q['min_rsi'] = minRsi.toString();
    if (maxRsi != null) q['max_rsi'] = maxRsi.toString();
    if (minVolRatio != null) q['min_vol_ratio'] = minVolRatio.toString();
    return getJson('/scanner/scan', query: q, timeout: const Duration(seconds: 40));
  }

  Future<Map<String, dynamic>> getNews({String? symbol, int limit = 10}) =>
      symbol == null
          ? getJson('/news', query: {'limit': '$limit'})
          : getJson('/news/${Uri.encodeComponent(symbol)}', query: {'limit': '$limit'});

  Future<Map<String, dynamic>> chat(String message, {String? sessionId, String interval = '1h'}) =>
      postJson('/chat', {'message': message, 'session_id': sessionId, 'default_interval': interval});
  Future<Map<String, dynamic>> listChatSessions() => getJson('/chat/sessions');
  Future<Map<String, dynamic>> getChatSession(String sid) => getJson('/chat/sessions/$sid');
  Future<Map<String, dynamic>> deleteChatSession(String sid) => deleteJson('/chat/sessions/$sid');

  Future<Map<String, dynamic>> register(String email, String password, String fullName) =>
      postJson('/auth/register', {'email': email, 'password': password, 'full_name': fullName});
  Future<Map<String, dynamic>> login(String email, String password) =>
      postJson('/auth/login', {'email': email, 'password': password});
  Future<Map<String, dynamic>> me() => getJson('/auth/me');
  Future<Map<String, dynamic>> updatePreferences(Map<String, dynamic> prefs) =>
      putJson('/auth/preferences', prefs);

  Future<Map<String, dynamic>> getWatchlist() => getJson('/watchlist');
  Future<Map<String, dynamic>> addWatchlist(String symbol) => postJson('/watchlist', {'symbol': symbol});
  Future<Map<String, dynamic>> removeWatchlist(String symbol) => deleteJson('/watchlist/${Uri.encodeComponent(symbol)}');

  Future<Map<String, dynamic>> getAlerts() => getJson('/alerts');
  Future<Map<String, dynamic>> createAlert(Map<String, dynamic> body) => postJson('/alerts', body);
  Future<Map<String, dynamic>> deleteAlert(int id) => deleteJson('/alerts/$id');
}
