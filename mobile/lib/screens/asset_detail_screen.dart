import 'package:material_ui/material_ui.dart';
import 'package:provider/provider.dart';

import '../core/formatters.dart';
import '../core/theme.dart';
import '../providers/app_state.dart';
import '../widgets/terminal_widgets.dart';
import '../widgets/trading_charts.dart';

class AssetDetailScreen extends StatefulWidget {
  final String symbol;
  final String? displayName;

  const AssetDetailScreen({super.key, required this.symbol, this.displayName});

  @override
  State<AssetDetailScreen> createState() => _AssetDetailScreenState();
}

class _AssetDetailScreenState extends State<AssetDetailScreen> {
  String _interval = '1h';
  bool _loading = true;
  String? _error;

  Map<String, dynamic>? _quote;
  List<Map<String, dynamic>> _candles = [];
  List<String> _supportedIntervals = const ['1m', '5m', '15m', '30m', '1h', '4h', '1d', '1wk'];
  Map<String, dynamic>? _technical;
  Map<String, dynamic>? _trend;
  Map<String, dynamic>? _prediction;
  Map<String, dynamic>? _signal;
  Map<String, dynamic>? _risk;
  List<Map<String, dynamic>> _news = [];

  // Chart overlay toggles
  bool _showEma9 = true;
  bool _showEma20 = true;
  bool _showEma50 = false;
  bool _showBb = false;
  bool _showVwap = false;
  bool _showSr = true;

  // Position Sizing inputs
  final TextEditingController _balCtrl = TextEditingController(text: '10000');
  final TextEditingController _riskCtrl = TextEditingController(text: '1.0');
  Map<String, dynamic>? _sizingOverride;

  @override
  void initState() {
    super.initState();
    _interval = context.read<AppState>().defaultTimeframe;
    _loadAll();
  }

  @override
  void dispose() {
    _balCtrl.dispose();
    _riskCtrl.dispose();
    super.dispose();
  }

  Future<void> _loadAll() async {
    final api = context.read<AppState>().api;
    setState(() {
      _loading = true;
      _error = null;
    });
    try {
      final results = await Future.wait([
        api.getPrice(widget.symbol),
        api.getHistory(widget.symbol, _interval, limit: 160),
        api.getTechnical(widget.symbol, _interval),
        api.getTrend(widget.symbol, _interval),
        api.getPrediction(widget.symbol, _interval),
        api.getSignal(widget.symbol, _interval),
        api.getRisk(widget.symbol, _interval),
        api.getNews(symbol: widget.symbol, limit: 5).catchError((_) => {'articles': []}),
      ]);
      if (!mounted) return;
      final hist = results[1];
      setState(() {
        _quote = results[0];
        _candles = ((hist['candles'] as List?) ?? []).whereType<Map<String, dynamic>>().toList();
        _supportedIntervals = ((hist['supported_intervals'] as List?) ?? _supportedIntervals)
            .map((e) => e.toString())
            .toList();
        _technical = results[2];
        _trend = results[3];
        _prediction = results[4];
        _signal = results[5];
        _risk = results[6];
        _news = ((results[7]['articles'] as List?) ?? []).whereType<Map<String, dynamic>>().toList();
      });
    } catch (e) {
      if (!mounted) return;
      setState(() => _error = e.toString());
    } finally {
      if (mounted) setState(() => _loading = false);
    }
  }

  Future<void> _recalcPositionSize() async {
    final bal = double.tryParse(_balCtrl.text) ?? 10000;
    final rp = double.tryParse(_riskCtrl.text) ?? 1.0;
    final entry = (_quote?['price'] as num?)?.toDouble() ?? 0;
    final stop = (_risk?['suggested_atr_stop_loss'] as num?)?.toDouble() ?? (entry * 0.98);
    final target = (_risk?['suggested_2r_target'] as num?)?.toDouble();
    if (entry <= 0) return;
    try {
      final res = await context.read<AppState>().api.calcPositionSize({
        'account_balance': bal,
        'risk_pct': rp,
        'entry_price': entry,
        'stop_loss_price': stop,
        'target_price': ?target,
      });
      if (mounted) setState(() => _sizingOverride = res);
    } catch (e) {
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(e.toString())));
      }
    }
  }

  void _openAlertDialog() {
    final ctrl = TextEditingController(text: (_quote?['price'] as num?)?.toStringAsFixed(2) ?? '');
    String type = 'PRICE_ABOVE';
    showDialog(
      context: context,
      builder: (ctx) => StatefulBuilder(
        builder: (ctx, setD) => AlertDialog(
          backgroundColor: AppColors.surface,
          title: Text('Price Alert • ${widget.symbol}', style: const TextStyle(color: AppColors.textPrimary, fontSize: 16)),
          content: Column(
            mainAxisSize: MainAxisSize.min,
            children: [
              DropdownButtonFormField<String>(
                initialValue: type,
                dropdownColor: AppColors.cardElevated,
                items: const [
                  DropdownMenuItem(value: 'PRICE_ABOVE', child: Text('Price crosses above')),
                  DropdownMenuItem(value: 'PRICE_BELOW', child: Text('Price drops below')),
                ],
                onChanged: (v) => setD(() => type = v ?? 'PRICE_ABOVE'),
              ),
              const SizedBox(height: 10),
              TextField(
                controller: ctrl,
                keyboardType: const TextInputType.numberWithOptions(decimal: true),
                decoration: const InputDecoration(labelText: 'Target Price'),
              ),
            ],
          ),
          actions: [
            TextButton(onPressed: () => Navigator.pop(ctx), child: const Text('Cancel')),
            ElevatedButton(
              onPressed: () async {
                final val = double.tryParse(ctrl.text);
                if (val == null || val <= 0) return;
                final messenger = ScaffoldMessenger.of(context);
                await context.read<AppState>().createPriceAlert(widget.symbol, type, val);
                if (ctx.mounted) {
                  Navigator.pop(ctx);
                  messenger.showSnackBar(const SnackBar(content: Text('Alert saved to database.')));
                }
              },
              style: ElevatedButton.styleFrom(backgroundColor: AppColors.aiBlue, foregroundColor: Colors.white),
              child: const Text('Create'),
            ),
          ],
        ),
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final state = context.watch<AppState>();
    final inWl = state.isInWatchlist(widget.symbol);
    final curr = _quote?['currency']?.toString() ?? 'USD';
    final chg = (_quote?['change_pct'] as num?)?.toDouble() ?? 0.0;
    final chgCol = chg >= 0 ? AppColors.bull : AppColors.bear;

    return Scaffold(
      appBar: AppBar(
        title: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(widget.symbol, style: const TextStyle(fontSize: 16.5, fontWeight: FontWeight.w800)),
            Text(_quote?['display_name']?.toString() ?? widget.displayName ?? '', style: const TextStyle(fontSize: 10.5, color: AppColors.textMuted)),
          ],
        ),
        actions: [
          IconButton(
            tooltip: 'Create Price Alert',
            onPressed: _quote == null ? null : _openAlertDialog,
            icon: const Icon(Icons.notifications_active_outlined),
          ),
          IconButton(
            tooltip: inWl ? 'Remove from Watchlist' : 'Add to Watchlist',
            onPressed: () async {
              try {
                await state.toggleWatchlist(widget.symbol);
                if (context.mounted) {
                  ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(inWl ? 'Removed from watchlist' : 'Added to watchlist')));
                }
              } catch (e) {
                if (context.mounted) {
                  ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(e.toString())));
                }
              }
            },
            icon: Icon(inWl ? Icons.bookmark_rounded : Icons.bookmark_border_rounded, color: inWl ? AppColors.aiBlue : AppColors.textPrimary),
          ),
        ],
      ),
      body: _loading
          ? const Center(child: CircularProgressIndicator(color: AppColors.aiBlue))
          : _error != null
              ? Center(
                  child: Padding(
                    padding: const EdgeInsets.all(24),
                    child: GlassCard(
                      borderColor: AppColors.bear,
                      child: Column(
                        mainAxisSize: MainAxisSize.min,
                        children: [
                          const Icon(Icons.error_outline_rounded, color: AppColors.bear, size: 36),
                          const SizedBox(height: 8),
                          Text(_error!, textAlign: TextAlign.center, style: const TextStyle(color: AppColors.textSecondary, fontSize: 12.5)),
                          const SizedBox(height: 12),
                          ElevatedButton(onPressed: _loadAll, child: const Text('Retry')),
                        ],
                      ),
                    ),
                  ),
                )
              : RefreshIndicator(
                  onRefresh: _loadAll,
                  child: ListView(
                    padding: const EdgeInsets.fromLTRB(14, 6, 14, 28),
                    children: [
                      // Price Hero Header
                      Row(
                        crossAxisAlignment: CrossAxisAlignment.end,
                        children: [
                          Expanded(
                            child: Column(
                              crossAxisAlignment: CrossAxisAlignment.start,
                              children: [
                                Text(Fmt.price(_quote?['price'] as num?, currency: curr), style: const TextStyle(color: AppColors.textPrimary, fontSize: 28, fontWeight: FontWeight.w800, fontFamily: 'monospace')),
                                const SizedBox(height: 3),
                                Row(
                                  children: [
                                    Text('${Fmt.pct(chg)}  ', style: TextStyle(color: chgCol, fontSize: 13.5, fontWeight: FontWeight.w700)),
                                    StatusPill(
                                      label: _quote?['feed_type'] == 'realtime' ? 'LIVE • ${_quote?['provider']}' : 'DELAYED • ${_quote?['provider']}',
                                      color: _quote?['feed_type'] == 'realtime' ? AppColors.bull : AppColors.neutral,
                                      dense: true,
                                    ),
                                  ],
                                ),
                              ],
                            ),
                          ),
                          ElevatedButton.icon(
                            onPressed: () {
                              Navigator.pop(context);
                              state.askAiAbout(widget.symbol);
                            },
                            icon: const Icon(Icons.auto_awesome_rounded, size: 15),
                            label: const Text('Ask AI'),
                            style: ElevatedButton.styleFrom(
                              backgroundColor: AppColors.aiPurple,
                              foregroundColor: Colors.white,
                              shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(10)),
                            ),
                          ),
                        ],
                      ),
                      const SizedBox(height: 12),

                      // Timeframe Selector
                      SizedBox(
                        height: 34,
                        child: ListView.separated(
                          scrollDirection: Axis.horizontal,
                          itemCount: _supportedIntervals.length,
                          separatorBuilder: (_, _) => const SizedBox(width: 6),
                          itemBuilder: (_, i) {
                            final iv = _supportedIntervals[i];
                            final sel = iv == _interval;
                            return ChoiceChip(
                              label: Text(iv, style: TextStyle(fontSize: 11, fontWeight: FontWeight.w700, color: sel ? Colors.white : AppColors.textSecondary)),
                              selected: sel,
                              selectedColor: AppColors.aiBlue,
                              backgroundColor: AppColors.surface,
                              side: BorderSide(color: sel ? AppColors.aiBlue : AppColors.border),
                              visualDensity: VisualDensity.compact,
                              onSelected: (_) {
                                setState(() => _interval = iv);
                                _loadAll();
                              },
                            );
                          },
                        ),
                      ),
                      const SizedBox(height: 10),

                      // Interactive Candlestick Chart + Overlays
                      GlassCard(
                        padding: const EdgeInsets.all(12),
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: [
                            InteractiveCandlestickChart(
                              candles: _candles,
                              series: _technical?['series'] as Map<String, dynamic>?,
                              supports: ((_technical?['support_levels'] as List?) ?? []).whereType<num>().map((e) => e.toDouble()).toList(),
                              resistances: ((_technical?['resistance_levels'] as List?) ?? []).whereType<num>().map((e) => e.toDouble()).toList(),
                              showEma9: _showEma9,
                              showEma20: _showEma20,
                              showEma50: _showEma50,
                              showBb: _showBb,
                              showVwap: _showVwap,
                              showSr: _showSr,
                              currency: curr,
                            ),
                            const SizedBox(height: 8),
                            Wrap(
                              spacing: 6,
                              runSpacing: 4,
                              children: [
                                _overlayToggle('EMA9', AppColors.neutral, _showEma9, (v) => setState(() => _showEma9 = v)),
                                _overlayToggle('EMA20', AppColors.aiBlue, _showEma20, (v) => setState(() => _showEma20 = v)),
                                _overlayToggle('EMA50', const Color(0xFFFF8C42), _showEma50, (v) => setState(() => _showEma50 = v)),
                                _overlayToggle('BB', AppColors.aiPurple, _showBb, (v) => setState(() => _showBb = v)),
                                _overlayToggle('VWAP', AppColors.aiCyan, _showVwap, (v) => setState(() => _showVwap = v)),
                                _overlayToggle('S/R', AppColors.bull, _showSr, (v) => setState(() => _showSr = v)),
                              ],
                            ),
                          ],
                        ),
                      ),
                      const SizedBox(height: 12),

                      // RSI & MACD Sub-Charts
                      if (_technical?['series'] is Map<String, dynamic>) ...[
                        _buildOscillatorsCard(_technical!),
                        const SizedBox(height: 12),
                      ],

                      // AI Trading Signal Card
                      if (_signal != null) ...[
                        _buildSignalCard(_signal!),
                        const SizedBox(height: 12),
                      ],

                      // Trend Classification Card
                      if (_trend != null) ...[
                        _buildTrendCard(_trend!),
                        const SizedBox(height: 12),
                      ],

                      // ML 3-Model Predictions Card
                      if (_prediction != null) ...[
                        _buildMlCard(_prediction!),
                        const SizedBox(height: 12),
                      ],

                      // Full Technical Indicators Table
                      if (_technical != null) ...[
                        _buildIndicatorsGrid(_technical!),
                        const SizedBox(height: 12),
                      ],

                      // Risk Analysis & Position Sizing Calculator
                      if (_risk != null) ...[
                        _buildRiskCard(_risk!, curr),
                        const SizedBox(height: 12),
                      ],

                      // Asset News Sentiment
                      if (_news.isNotEmpty) ...[
                        const SectionHeader(title: 'Recent News Sentiment'),
                        const SizedBox(height: 6),
                        ..._news.map((a) => GlassCard(
                              margin: const EdgeInsets.only(bottom: 8),
                              padding: const EdgeInsets.all(11),
                              child: Column(
                                crossAxisAlignment: CrossAxisAlignment.start,
                                children: [
                                  StatusPill(label: a['sentiment']?.toString() ?? 'Neutral', color: AppColors.trendColor(a['sentiment']?.toString()), dense: true),
                                  const SizedBox(height: 5),
                                  Text(a['headline']?.toString() ?? '', style: const TextStyle(color: AppColors.textPrimary, fontSize: 12.5, fontWeight: FontWeight.w600)),
                                  Text('${a['source']} • ${Fmt.dateTime(a['published_at']?.toString())}', style: const TextStyle(color: AppColors.textMuted, fontSize: 10.5)),
                                ],
                              ),
                            )),
                      ],
                    ],
                  ),
                ),
    );
  }

  Widget _overlayToggle(String label, Color color, bool val, ValueChanged<bool> onChanged) {
    return FilterChip(
      label: Text(label, style: TextStyle(fontSize: 10, fontWeight: FontWeight.w700, color: val ? color : AppColors.textMuted)),
      selected: val,
      onSelected: onChanged,
      selectedColor: color.withValues(alpha: 0.16),
      backgroundColor: AppColors.bgSecondary,
      showCheckmark: false,
      visualDensity: VisualDensity.compact,
      side: BorderSide(color: val ? color : AppColors.border),
      padding: const EdgeInsets.symmetric(horizontal: 2),
    );
  }

  Widget _buildOscillatorsCard(Map<String, dynamic> ta) {
    final s = ta['series'] as Map<String, dynamic>;
    final ind = ta['indicators'] as Map<String, dynamic>;
    List<double?> toList(dynamic raw) => raw is List ? raw.map<double?>((e) => e is num ? e.toDouble() : null).toList() : [];
    return GlassCard(
      padding: const EdgeInsets.all(12),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            children: [
              const Text('RSI (14)', style: TextStyle(color: AppColors.textPrimary, fontSize: 12.5, fontWeight: FontWeight.w700)),
              const Spacer(),
              Text('${ind['rsi_14'] ?? '—'} • ${ind['rsi_state'] ?? ''}', style: const TextStyle(color: AppColors.aiPurple, fontSize: 11.5, fontWeight: FontWeight.w700)),
            ],
          ),
          const SizedBox(height: 6),
          RsiMiniChart(values: toList(s['rsi_14'])),
          const SizedBox(height: 12),
          Row(
            children: [
              const Text('MACD (12, 26, 9)', style: TextStyle(color: AppColors.textPrimary, fontSize: 12.5, fontWeight: FontWeight.w700)),
              const Spacer(),
              Text('${ind['macd_crossover'] ?? ''}', style: const TextStyle(color: AppColors.aiCyan, fontSize: 11, fontWeight: FontWeight.w700)),
            ],
          ),
          const SizedBox(height: 6),
          MacdMiniChart(macd: toList(s['macd']), signal: toList(s['macd_signal']), hist: toList(s['macd_hist'])),
        ],
      ),
    );
  }

  Widget _buildSignalCard(Map<String, dynamic> sig) {
    final label = sig['signal']?.toString() ?? 'HOLD';
    final col = AppColors.trendColor(label);
    return GlassCard(
      borderColor: col.withValues(alpha: 0.55),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            children: [
              StatusPill(label: 'AI SIGNAL: $label', color: col),
              const Spacer(),
              Text('${(sig['calibrated_confidence'] as num?)?.toStringAsFixed(1) ?? '—'}% Conf', style: const TextStyle(color: AppColors.aiCyan, fontSize: 12.5, fontWeight: FontWeight.w700)),
            ],
          ),
          const SizedBox(height: 8),
          Text(sig['explanation']?.toString() ?? '', style: const TextStyle(color: AppColors.textSecondary, fontSize: 12, height: 1.4)),
          const SizedBox(height: 8),
          Text('Invalidation: ${sig['invalidation_condition'] ?? '—'}', style: const TextStyle(color: AppColors.neutral, fontSize: 11, fontWeight: FontWeight.w600)),
          const SizedBox(height: 4),
          Text('Expires: ${Fmt.dateTime(sig['expires_at']?.toString())} • ${sig['disclaimer'] ?? ''}', style: const TextStyle(color: AppColors.textMuted, fontSize: 10)),
        ],
      ),
    );
  }

  Widget _buildTrendCard(Map<String, dynamic> tr) {
    final label = tr['trend']?.toString() ?? 'SIDEWAYS';
    final col = AppColors.trendColor(label);
    final reasons = ((tr['reasons'] as List?) ?? []).whereType<Map<String, dynamic>>().toList();
    return GlassCard(
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            children: [
              const Text('Market Trend Engine', style: TextStyle(color: AppColors.textPrimary, fontSize: 14, fontWeight: FontWeight.w700)),
              const Spacer(),
              StatusPill(label: label, color: col),
            ],
          ),
          const SizedBox(height: 6),
          Text(
            'Composite Score: ${(tr['trend_score'] as num?)?.toStringAsFixed(1) ?? '—'} / 100${tr['higher_timeframe'] != null ? ' • HTF ${tr['higher_timeframe']}: ${tr['higher_timeframe_trend'] ?? 'N/A'}' : ''}',
            style: const TextStyle(color: AppColors.textMuted, fontSize: 11),
          ),
          const SizedBox(height: 8),
          ...reasons.map((r) => Padding(
                padding: const EdgeInsets.symmetric(vertical: 3),
                child: Row(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    StatusPill(label: r['bias']?.toString() ?? '', color: AppColors.trendColor(r['bias']?.toString()), dense: true),
                    const SizedBox(width: 8),
                    Expanded(
                      child: Text('${r['factor']}: ${r['detail']}', style: const TextStyle(color: AppColors.textSecondary, fontSize: 11.5)),
                    ),
                  ],
                ),
              )),
        ],
      ),
    );
  }

  Widget _buildMlCard(Map<String, dynamic> pred) {
    final ready = pred['status'] == 'ready';
    final models = (pred['models'] as Map<String, dynamic>?) ?? {};
    final ens = pred['ensemble'] as Map<String, dynamic>?;
    return GlassCard(
      borderColor: AppColors.aiPurple.withValues(alpha: 0.45),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            children: [
              const Icon(Icons.hub_rounded, color: AppColors.aiPurple, size: 18),
              const SizedBox(width: 7),
              const Expanded(
                child: Text('ML Prediction Ensemble', style: TextStyle(color: AppColors.textPrimary, fontSize: 14, fontWeight: FontWeight.w700)),
              ),
              StatusPill(label: ready ? 'TRAINED' : 'NOT READY', color: ready ? AppColors.aiBlue : AppColors.neutral, dense: true),
            ],
          ),
          const SizedBox(height: 8),
          if (!ready)
            Text(pred['message']?.toString() ?? 'Model not ready.', style: const TextStyle(color: AppColors.textSecondary, fontSize: 12))
          else ...[
            if (ens != null) ...[
              Text(
                'Horizon: ${pred['prediction_horizon']} • Agreement: ${ens['model_agreement_pct']}%',
                style: const TextStyle(color: AppColors.textMuted, fontSize: 11),
              ),
              const SizedBox(height: 8),
              ProbabilityBar(
                probUp: (ens['prob_up'] as num).toDouble(),
                probSideways: (ens['prob_sideways'] as num).toDouble(),
                probDown: (ens['prob_down'] as num).toDouble(),
              ),
              const Divider(color: AppColors.borderSubtle, height: 18),
            ],
            ...models.values.whereType<Map<String, dynamic>>().map((m) {
              final metrics = m['validation_metrics'] as Map<String, dynamic>? ?? {};
              final acc = (metrics['accuracy'] as num?)?.toDouble();
              final expRet = (m['expected_return_pct'] as num?)?.toDouble();
              return Padding(
                padding: const EdgeInsets.only(bottom: 10),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Row(
                      children: [
                        Text(m['name']?.toString() ?? '', style: const TextStyle(color: AppColors.textPrimary, fontSize: 12.5, fontWeight: FontWeight.w700)),
                        const SizedBox(width: 6),
                        Text(m['version']?.toString() ?? '', style: const TextStyle(color: AppColors.textMuted, fontSize: 9.5, fontFamily: 'monospace')),
                        const Spacer(),
                        if (acc != null)
                          Text('Val ${(acc * 100).toStringAsFixed(1)}%', style: const TextStyle(color: AppColors.aiCyan, fontSize: 10.5, fontWeight: FontWeight.w600)),
                      ],
                    ),
                    if (expRet != null)
                      Text('LSTM Estimated Return: ${Fmt.pct(expRet)}', style: TextStyle(color: expRet >= 0 ? AppColors.bull : AppColors.bear, fontSize: 10.5, fontWeight: FontWeight.w600)),
                    const SizedBox(height: 4),
                    ProbabilityBar(
                      probUp: (m['prob_up'] as num).toDouble(),
                      probSideways: (m['prob_sideways'] as num).toDouble(),
                      probDown: (m['prob_down'] as num).toDouble(),
                    ),
                  ],
                ),
              );
            }),
            Text(pred['disclaimer']?.toString() ?? '', style: const TextStyle(color: AppColors.textMuted, fontSize: 10)),
          ],
        ],
      ),
    );
  }

  Widget _buildIndicatorsGrid(Map<String, dynamic> ta) {
    final ind = ta['indicators'] as Map<String, dynamic>;
    final cells = <(String, String)>[
      ('EMA 9', Fmt.price(ind['ema_9'] as num?)),
      ('EMA 20', Fmt.price(ind['ema_20'] as num?)),
      ('EMA 50', Fmt.price(ind['ema_50'] as num?)),
      ('EMA 200', Fmt.price(ind['ema_200'] as num?)),
      ('SMA 20', Fmt.price(ind['sma_20'] as num?)),
      ('SMA 50', Fmt.price(ind['sma_50'] as num?)),
      ('VWAP', Fmt.price(ind['vwap'] as num?)),
      ('ATR (14)', '${Fmt.price(ind['atr_14'] as num?)} (${ind['atr_pct'] ?? '—'}%)'),
      ('BB Upper', Fmt.price(ind['bb_upper'] as num?)),
      ('BB Lower', Fmt.price(ind['bb_lower'] as num?)),
      ('OBV', Fmt.compactVol(ind['obv'] as num?)),
      ('Vol Ratio', '${ind['volume_ratio'] ?? '—'}x (${ind['volume_state'] ?? ''})'),
      ('Momentum', Fmt.numStr(ind['momentum_10'] as num?)),
      ('ROC (10)', Fmt.pct(ind['roc_10_pct'] as num?)),
      ('Ann. Vol', Fmt.pct(ind['volatility_annualized_pct'] as num?, showSign: false)),
      ('Support', ((ta['support_levels'] as List?) ?? []).take(1).join(', ')),
    ];

    return GlassCard(
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          const Text('Technical Indicators Breakdown', style: TextStyle(color: AppColors.textPrimary, fontSize: 14, fontWeight: FontWeight.w700)),
          const SizedBox(height: 10),
          GridView.builder(
            shrinkWrap: true,
            physics: const NeverScrollableScrollPhysics(),
            gridDelegate: const SliverGridDelegateWithFixedCrossAxisCount(
              crossAxisCount: 2,
              childAspectRatio: 3.1,
              crossAxisSpacing: 8,
              mainAxisSpacing: 6,
            ),
            itemCount: cells.length,
            itemBuilder: (_, i) => Container(
              padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 6),
              decoration: BoxDecoration(
                color: AppColors.bgSecondary,
                borderRadius: BorderRadius.circular(8),
                border: Border.all(color: AppColors.borderSubtle),
              ),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                mainAxisAlignment: MainAxisAlignment.center,
                children: [
                  Text(cells[i].$1, style: const TextStyle(color: AppColors.textMuted, fontSize: 9.5, fontWeight: FontWeight.w600)),
                  Text(cells[i].$2.isEmpty ? '—' : cells[i].$2, style: const TextStyle(color: AppColors.textPrimary, fontSize: 11.5, fontWeight: FontWeight.w700, fontFamily: 'monospace'), overflow: TextOverflow.ellipsis),
                ],
              ),
            ),
          ),
        ],
      ),
    );
  }

  Widget _buildRiskCard(Map<String, dynamic> risk, String curr) {
    final rLevel = risk['risk_level']?.toString() ?? 'MEDIUM';
    final col = AppColors.riskColor(rLevel);
    final ps = _sizingOverride ?? (risk['position_sizing'] as Map<String, dynamic>?);
    final warnings = ((risk['warnings'] as List?) ?? []).map((e) => e.toString()).toList();
    final corr = risk['correlation'] as Map<String, dynamic>?;

    return GlassCard(
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            children: [
              const Text('Risk Analysis & Position Sizing', style: TextStyle(color: AppColors.textPrimary, fontSize: 14, fontWeight: FontWeight.w700)),
              const Spacer(),
              StatusPill(label: '$rLevel (${risk['risk_score']})', color: col, dense: true),
            ],
          ),
          const SizedBox(height: 10),
          Wrap(
            spacing: 14,
            runSpacing: 6,
            children: [
              _kv('Ann. Vol', '${risk['historical_volatility_annualized_pct']}%'),
              _kv('Max Drawdown', '${risk['max_drawdown_pct']}%'),
              _kv('CVaR (95%)', '${risk['expected_shortfall_95_pct']}%'),
              _kv('ATR Stop', Fmt.price(risk['suggested_atr_stop_loss'] as num?, currency: curr)),
              _kv('2R Target', Fmt.price(risk['suggested_2r_target'] as num?, currency: curr)),
              if (corr != null) _kv('Corr vs ${corr['benchmark']}', '${corr['pearson_r']}'),
            ],
          ),
          if (warnings.isNotEmpty) ...[
            const SizedBox(height: 8),
            ...warnings.map((w) => Padding(
                  padding: const EdgeInsets.only(bottom: 3),
                  child: Text('⚠ $w', style: const TextStyle(color: AppColors.neutral, fontSize: 11)),
                )),
          ],
          const Divider(color: AppColors.borderSubtle, height: 18),
          const Text('Illustrative Position Sizing Calculator', style: TextStyle(color: AppColors.textSecondary, fontSize: 11.5, fontWeight: FontWeight.w700)),
          const SizedBox(height: 8),
          Row(
            children: [
              Expanded(child: TextField(controller: _balCtrl, keyboardType: TextInputType.number, decoration: const InputDecoration(labelText: 'Balance', isDense: true))),
              const SizedBox(width: 8),
              Expanded(child: TextField(controller: _riskCtrl, keyboardType: TextInputType.number, decoration: const InputDecoration(labelText: 'Risk %', isDense: true))),
              const SizedBox(width: 8),
              ElevatedButton(
                onPressed: _recalcPositionSize,
                style: ElevatedButton.styleFrom(backgroundColor: AppColors.aiBlue, foregroundColor: Colors.white),
                child: const Text('Calc'),
              ),
            ],
          ),
          if (ps != null) ...[
            const SizedBox(height: 8),
            Text(
              'Max Risk: ${Fmt.price(ps['max_risk_amount'] as num?)} • Size: ${ps['recommended_units']} units (${Fmt.price(ps['position_value'] as num?)}) • R/R: ${ps['risk_reward_ratio'] ?? '—'}',
              style: const TextStyle(color: AppColors.aiCyan, fontSize: 11.5, fontWeight: FontWeight.w600),
            ),
            const SizedBox(height: 3),
            Text(ps['disclaimer']?.toString() ?? '', style: const TextStyle(color: AppColors.textMuted, fontSize: 9.5)),
          ],
        ],
      ),
    );
  }

  Widget _kv(String k, String v) => Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(k, style: const TextStyle(color: AppColors.textMuted, fontSize: 10)),
          Text(v, style: const TextStyle(color: AppColors.textPrimary, fontSize: 12, fontWeight: FontWeight.w700, fontFamily: 'monospace')),
        ],
      );
}
