import 'package:material_ui/material_ui.dart';
import 'package:provider/provider.dart';

import '../core/formatters.dart';
import '../core/theme.dart';
import '../providers/app_state.dart';
import '../widgets/terminal_widgets.dart';
import 'asset_detail_screen.dart';

class MarketsScreen extends StatefulWidget {
  const MarketsScreen({super.key});

  @override
  State<MarketsScreen> createState() => _MarketsScreenState();
}

class _MarketsScreenState extends State<MarketsScreen> with SingleTickerProviderStateMixin {
  late TabController _tabController;
  String _marketFilter = 'ALL';
  String _search = '';

  // Scanner controls
  String _scanMode = 'bullish';
  String _scanMarket = 'ALL';
  String _scanInterval = '1h';
  double? _minVolRatio;
  bool _scanning = false;
  String? _scanError;
  List<Map<String, dynamic>> _scanResults = [];

  final _scanModes = const [
    ('bullish', 'Bullish'),
    ('bearish', 'Bearish'),
    ('momentum', 'Momentum'),
    ('volume_breakout', 'Vol Breakout'),
    ('rsi', 'RSI Extremes'),
    ('macd', 'MACD Cross'),
    ('volatility', 'Volatility'),
    ('crypto', 'Crypto Opps'),
    ('forex', 'Forex Trend'),
  ];

  @override
  void initState() {
    super.initState();
    _tabController = TabController(length: 2, vsync: this);
  }

  @override
  void dispose() {
    _tabController.dispose();
    super.dispose();
  }

  Future<void> _runScan() async {
    final state = context.read<AppState>();
    setState(() {
      _scanning = true;
      _scanError = null;
    });
    try {
      final data = await state.api.scanMarket(
        mode: _scanMode,
        market: _scanMarket,
        interval: _scanInterval,
        minVolRatio: _minVolRatio,
      );
      if (!mounted) return;
      setState(() {
        _scanResults = ((data['results'] as List?) ?? [])
            .whereType<Map<String, dynamic>>()
            .toList();
      });
    } catch (e) {
      if (!mounted) return;
      setState(() => _scanError = e.toString());
    } finally {
      if (mounted) setState(() => _scanning = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final state = context.watch<AppState>();
    return Scaffold(
      appBar: AppBar(
        title: const Text('Markets & Scanner'),
        bottom: TabBar(
          controller: _tabController,
          indicatorColor: AppColors.aiBlue,
          labelColor: AppColors.textPrimary,
          unselectedLabelColor: AppColors.textMuted,
          tabs: const [
            Tab(icon: Icon(Icons.candlestick_chart_rounded, size: 18), text: 'Live Markets'),
            Tab(icon: Icon(Icons.radar_rounded, size: 18), text: 'AI Scanner'),
          ],
        ),
      ),
      body: TabBarView(
        controller: _tabController,
        children: [
          _buildMarketsList(state),
          _buildScanner(state),
        ],
      ),
    );
  }

  Widget _buildMarketsList(AppState state) {
    final filters = ['ALL', 'INDIA', 'US', 'CRYPTO', 'FOREX'];
    final allAssets = state.assetsCatalog.where((a) {
      if (_marketFilter != 'ALL' && a['market'] != _marketFilter) return false;
      if (_search.isNotEmpty) {
        final ql = _search.toLowerCase();
        return (a['symbol']?.toString().toLowerCase().contains(ql) ?? false) ||
            (a['display_name']?.toString().toLowerCase().contains(ql) ?? false);
      }
      return true;
    }).toList();

    return Column(
      children: [
        Padding(
          padding: const EdgeInsets.fromLTRB(14, 10, 14, 6),
          child: TextField(
            decoration: const InputDecoration(
              hintText: 'Search NIFTY, BTC, AAPL, USDINR…',
              prefixIcon: Icon(Icons.search_rounded, size: 20, color: AppColors.textMuted),
            ),
            onChanged: (v) => setState(() => _search = v.trim()),
          ),
        ),
        SizedBox(
          height: 38,
          child: ListView.separated(
            scrollDirection: Axis.horizontal,
            padding: const EdgeInsets.symmetric(horizontal: 14),
            itemCount: filters.length,
            separatorBuilder: (_, _) => const SizedBox(width: 8),
            itemBuilder: (_, i) {
              final f = filters[i];
              final sel = f == _marketFilter;
              return ChoiceChip(
                label: Text(f, style: TextStyle(fontSize: 11.5, fontWeight: FontWeight.w700, color: sel ? Colors.white : AppColors.textSecondary)),
                selected: sel,
                selectedColor: AppColors.aiBlue,
                backgroundColor: AppColors.surface,
                side: BorderSide(color: sel ? AppColors.aiBlue : AppColors.border),
                onSelected: (_) => setState(() => _marketFilter = f),
              );
            },
          ),
        ),
        const SizedBox(height: 6),
        Expanded(
          child: allAssets.isEmpty
              ? Center(
                  child: Text(
                    state.backendOnline
                        ? 'No matching assets found.'
                        : 'Connect to backend to load live asset catalog.',
                    style: const TextStyle(color: AppColors.textMuted),
                  ),
                )
              : RefreshIndicator(
                  onRefresh: state.loadOverview,
                  child: ListView.builder(
                    padding: const EdgeInsets.fromLTRB(14, 4, 14, 24),
                    itemCount: allAssets.length,
                    itemBuilder: (_, i) {
                      final a = allAssets[i];
                      final sym = a['symbol'].toString();
                      final q = state.liveQuotes[sym];
                      final chg = (q?['change_pct'] as num?)?.toDouble();
                      final col = chg == null ? AppColors.textMuted : (chg >= 0 ? AppColors.bull : AppColors.bear);
                      final isLive = q?['feed_type'] == 'realtime';

                      return GlassCard(
                        margin: const EdgeInsets.only(bottom: 8),
                        padding: const EdgeInsets.all(12),
                        onTap: () => Navigator.of(context).push(MaterialPageRoute(
                          builder: (_) => AssetDetailScreen(
                            symbol: sym,
                            displayName: a['display_name']?.toString(),
                          ),
                        )),
                        child: Row(
                          children: [
                            Container(
                              width: 40,
                              height: 40,
                              decoration: BoxDecoration(
                                color: AppColors.cardElevated,
                                borderRadius: BorderRadius.circular(11),
                                border: Border.all(color: AppColors.border),
                              ),
                              alignment: Alignment.center,
                              child: Text(
                                a['market'] == 'CRYPTO'
                                    ? '₿'
                                    : (a['market'] == 'INDIA' ? '₹' : (a['market'] == 'FOREX' ? 'FX' : 'US')),
                                style: const TextStyle(color: AppColors.aiCyan, fontSize: 13, fontWeight: FontWeight.w800),
                              ),
                            ),
                            const SizedBox(width: 11),
                            Expanded(
                              child: Column(
                                crossAxisAlignment: CrossAxisAlignment.start,
                                children: [
                                  Row(
                                    children: [
                                      Flexible(
                                        child: Text(sym, style: const TextStyle(color: AppColors.textPrimary, fontSize: 13.5, fontWeight: FontWeight.w700), overflow: TextOverflow.ellipsis),
                                      ),
                                      const SizedBox(width: 6),
                                      if (q != null)
                                        StatusPill(label: isLive ? 'LIVE' : 'DLY', color: isLive ? AppColors.bull : AppColors.neutral, dense: true),
                                    ],
                                  ),
                                  Text('${a['display_name']} • ${a['exchange']}', style: const TextStyle(color: AppColors.textMuted, fontSize: 11), overflow: TextOverflow.ellipsis),
                                ],
                              ),
                            ),
                            Column(
                              crossAxisAlignment: CrossAxisAlignment.end,
                              children: [
                                Text(
                                  q != null ? Fmt.price(q['price'] as num?, currency: q['currency']?.toString()) : 'Tap to load',
                                  style: TextStyle(color: q != null ? AppColors.textPrimary : AppColors.textMuted, fontSize: 13, fontFamily: 'monospace', fontWeight: FontWeight.w700),
                                ),
                                if (chg != null)
                                  Text(Fmt.pct(chg), style: TextStyle(color: col, fontSize: 11.5, fontWeight: FontWeight.w700)),
                              ],
                            ),
                          ],
                        ),
                      );
                    },
                  ),
                ),
        ),
      ],
    );
  }

  Widget _buildScanner(AppState state) {
    return ListView(
      padding: const EdgeInsets.fromLTRB(14, 10, 14, 24),
      children: [
        GlassCard(
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              const Text('Scanner Mode', style: TextStyle(color: AppColors.textSecondary, fontSize: 11.5, fontWeight: FontWeight.w700)),
              const SizedBox(height: 8),
              Wrap(
                spacing: 7,
                runSpacing: 7,
                children: _scanModes.map((m) {
                  final sel = _scanMode == m.$1;
                  return ChoiceChip(
                    label: Text(m.$2, style: TextStyle(fontSize: 11, fontWeight: FontWeight.w700, color: sel ? Colors.white : AppColors.textSecondary)),
                    selected: sel,
                    selectedColor: AppColors.aiPurple,
                    backgroundColor: AppColors.bgSecondary,
                    side: BorderSide(color: sel ? AppColors.aiPurple : AppColors.border),
                    onSelected: (_) => setState(() => _scanMode = m.$1),
                  );
                }).toList(),
              ),
              const SizedBox(height: 12),
              Row(
                children: [
                  Expanded(
                    child: DropdownButtonFormField<String>(
                      initialValue: _scanMarket,
                      dropdownColor: AppColors.cardElevated,
                      decoration: const InputDecoration(labelText: 'Market', isDense: true),
                      items: ['ALL', 'INDIA', 'US', 'CRYPTO', 'FOREX']
                          .map((e) => DropdownMenuItem(value: e, child: Text(e, style: const TextStyle(fontSize: 13))))
                          .toList(),
                      onChanged: (v) => setState(() => _scanMarket = v ?? 'ALL'),
                    ),
                  ),
                  const SizedBox(width: 10),
                  Expanded(
                    child: DropdownButtonFormField<String>(
                      initialValue: _scanInterval,
                      dropdownColor: AppColors.cardElevated,
                      decoration: const InputDecoration(labelText: 'Timeframe', isDense: true),
                      items: ['15m', '30m', '1h', '4h', '1d']
                          .map((e) => DropdownMenuItem(value: e, child: Text(e, style: const TextStyle(fontSize: 13))))
                          .toList(),
                      onChanged: (v) => setState(() => _scanInterval = v ?? '1h'),
                    ),
                  ),
                ],
              ),
              const SizedBox(height: 10),
              Row(
                children: [
                  const Text('Min Volume Ratio:', style: TextStyle(color: AppColors.textSecondary, fontSize: 11.5)),
                  const SizedBox(width: 8),
                  DropdownButton<double?>(
                    value: _minVolRatio,
                    dropdownColor: AppColors.cardElevated,
                    underline: const SizedBox(),
                    items: const [
                      DropdownMenuItem(value: null, child: Text('Any', style: TextStyle(fontSize: 12))),
                      DropdownMenuItem(value: 1.2, child: Text('≥ 1.2x avg', style: TextStyle(fontSize: 12))),
                      DropdownMenuItem(value: 1.5, child: Text('≥ 1.5x avg', style: TextStyle(fontSize: 12))),
                      DropdownMenuItem(value: 2.0, child: Text('≥ 2.0x spike', style: TextStyle(fontSize: 12))),
                    ],
                    onChanged: (v) => setState(() => _minVolRatio = v),
                  ),
                  const Spacer(),
                  ElevatedButton.icon(
                    onPressed: _scanning ? null : _runScan,
                    icon: _scanning
                        ? const SizedBox(width: 14, height: 14, child: CircularProgressIndicator(strokeWidth: 2, color: Colors.white))
                        : const Icon(Icons.radar_rounded, size: 17),
                    label: Text(_scanning ? 'Scanning…' : 'Run Scan'),
                    style: ElevatedButton.styleFrom(
                      backgroundColor: AppColors.aiBlue,
                      foregroundColor: Colors.white,
                      shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(10)),
                    ),
                  ),
                ],
              ),
            ],
          ),
        ),
        const SizedBox(height: 12),
        if (_scanError != null)
          GlassCard(
            borderColor: AppColors.bear,
            child: Text(_scanError!, style: const TextStyle(color: AppColors.bear, fontSize: 12)),
          ),
        if (!_scanning && _scanResults.isEmpty && _scanError == null)
          const Padding(
            padding: EdgeInsets.all(24),
            child: Center(
              child: Text(
                'Choose a scanner mode and tap Run Scan to evaluate verified live market candles.',
                textAlign: TextAlign.center,
                style: TextStyle(color: AppColors.textMuted, fontSize: 12.5),
              ),
            ),
          ),
        ..._scanResults.map((r) {
          final col = AppColors.trendColor(r['trend']?.toString());
          return GlassCard(
            margin: const EdgeInsets.only(bottom: 9),
            padding: const EdgeInsets.all(12),
            onTap: () => Navigator.of(context).push(MaterialPageRoute(
              builder: (_) => AssetDetailScreen(
                symbol: r['symbol'].toString(),
                displayName: r['display_name']?.toString(),
              ),
            )),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Row(
                  children: [
                    Text(r['symbol'].toString(), style: const TextStyle(color: AppColors.textPrimary, fontSize: 14, fontWeight: FontWeight.w800)),
                    const SizedBox(width: 8),
                    StatusPill(label: r['trend']?.toString() ?? '', color: col, dense: true),
                    const Spacer(),
                    Text(Fmt.price(r['price'] as num?, currency: r['currency']?.toString()), style: const TextStyle(color: AppColors.textPrimary, fontFamily: 'monospace', fontWeight: FontWeight.w700)),
                  ],
                ),
                const SizedBox(height: 6),
                Wrap(
                  spacing: 12,
                  runSpacing: 4,
                  children: [
                    Text('RSI ${r['rsi_14'] ?? '—'}', style: const TextStyle(color: AppColors.textSecondary, fontSize: 11)),
                    Text('ROC ${Fmt.pct(r['roc_10_pct'] as num?)}', style: TextStyle(color: ((r['roc_10_pct'] as num?) ?? 0) >= 0 ? AppColors.bull : AppColors.bear, fontSize: 11, fontWeight: FontWeight.w600)),
                    Text('Vol ${r['volume_ratio'] ?? '—'}x', style: const TextStyle(color: AppColors.aiCyan, fontSize: 11)),
                    Text('${r['macd_crossover'] ?? ''}', style: const TextStyle(color: AppColors.textMuted, fontSize: 11)),
                  ],
                ),
              ],
            ),
          );
        }),
      ],
    );
  }
}
