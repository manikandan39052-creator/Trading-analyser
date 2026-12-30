import 'package:material_ui/material_ui.dart';
import 'package:provider/provider.dart';

import '../core/formatters.dart';
import '../core/theme.dart';
import '../providers/app_state.dart';
import '../widgets/terminal_widgets.dart';
import 'asset_detail_screen.dart';

class HomeScreen extends StatelessWidget {
  const HomeScreen({super.key});

  @override
  Widget build(BuildContext context) {
    final state = context.watch<AppState>();
    final ov = state.overview;
    final sentiment = ov?['overall_sentiment'] as Map<String, dynamic>?;
    final markets = ov?['markets'] as Map<String, dynamic>? ?? {};
    final marketHours = ov?['market_hours'] as Map<String, dynamic>? ?? {};
    final gainers = ((ov?['top_gainers'] as List?) ?? []).whereType<Map<String, dynamic>>().toList();
    final losers = ((ov?['top_losers'] as List?) ?? []).whereType<Map<String, dynamic>>().toList();
    final trending = ((ov?['trending'] as List?) ?? []).whereType<Map<String, dynamic>>().toList();
    final signals = ((ov?['recent_signals'] as List?) ?? []).whereType<Map<String, dynamic>>().toList();

    return Scaffold(
      appBar: AppBar(
        title: Row(
          children: [
            Container(
              width: 30,
              height: 30,
              decoration: BoxDecoration(
                gradient: AppColors.aiGradient,
                borderRadius: BorderRadius.circular(9),
              ),
              child: const Icon(Icons.auto_graph_rounded, size: 18, color: Colors.white),
            ),
            const SizedBox(width: 10),
            const Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text('TradeMind AI', style: TextStyle(fontSize: 17, fontWeight: FontWeight.w800, color: AppColors.textPrimary)),
                Text('Institutional Terminal', style: TextStyle(fontSize: 10, color: AppColors.textMuted, fontWeight: FontWeight.w500)),
              ],
            ),
          ],
        ),
        actions: [
          IconButton(
            tooltip: 'Ask AI Analyst',
            onPressed: () => state.setTab(2),
            icon: const Icon(Icons.psychology_alt_rounded, color: AppColors.aiPurple),
          ),
          IconButton(
            tooltip: 'Refresh Live Data',
            onPressed: () => state.refreshAll(),
            icon: state.loadingOverview
                ? const SizedBox(width: 18, height: 18, child: CircularProgressIndicator(strokeWidth: 2, color: AppColors.aiBlue))
                : const Icon(Icons.refresh_rounded),
          ),
        ],
      ),
      body: RefreshIndicator(
        onRefresh: state.refreshAll,
        color: AppColors.aiBlue,
        backgroundColor: AppColors.card,
        child: ListView(
          padding: const EdgeInsets.fromLTRB(14, 6, 14, 24),
          children: [
            ConnectionBanner(
              online: state.backendOnline,
              wsConnected: state.wsConnected,
              error: state.overviewError,
              onRetry: state.refreshAll,
              onConfigure: () => state.setTab(4),
            ),
            const SizedBox(height: 12),

            // Market Sentiment Card
            if (sentiment != null) ...[
              _SentimentHeroCard(
                sentiment: sentiment,
                verifiedCount: (ov?['verified_assets_count'] as num?)?.toInt() ?? 0,
                timestamp: ov?['timestamp']?.toString(),
              ),
              const SizedBox(height: 14),
            ],

            // Multi-Market Status Grid (India / US / Crypto / Forex)
            const SectionHeader(
              title: 'Global Market Pulse',
              subtitle: 'Real-time Crypto • Delayed public Equities/FX until broker keys added',
            ),
            const SizedBox(height: 8),
            GridView.count(
              crossAxisCount: 2,
              shrinkWrap: true,
              physics: const NeverScrollableScrollPhysics(),
              mainAxisSpacing: 10,
              crossAxisSpacing: 10,
              childAspectRatio: 1.48,
              children: [
                _MarketRegionCard(
                  title: 'INDIA (NSE/BSE)',
                  icon: Icons.currency_rupee_rounded,
                  accent: const Color(0xFFFB923C),
                  status: (marketHours['INDIA']?['status'])?.toString() ?? 'CLOSED',
                  items: ((markets['INDIA'] as List?) ?? []).whereType<Map<String, dynamic>>().take(2).toList(),
                ),
                _MarketRegionCard(
                  title: 'US MARKETS',
                  icon: Icons.attach_money_rounded,
                  accent: AppColors.aiBlue,
                  status: (marketHours['US']?['status'])?.toString() ?? 'CLOSED',
                  items: ((markets['US'] as List?) ?? []).whereType<Map<String, dynamic>>().take(2).toList(),
                ),
                _MarketRegionCard(
                  title: 'CRYPTO (24/7)',
                  icon: Icons.currency_bitcoin_rounded,
                  accent: AppColors.aiPurple,
                  status: 'OPEN',
                  items: ((markets['CRYPTO'] as List?) ?? []).whereType<Map<String, dynamic>>().take(2).toList(),
                ),
                _MarketRegionCard(
                  title: 'FOREX',
                  icon: Icons.swap_horiz_rounded,
                  accent: AppColors.aiCyan,
                  status: (marketHours['FOREX']?['status'])?.toString() ?? 'OPEN',
                  items: ((markets['FOREX'] as List?) ?? []).whereType<Map<String, dynamic>>().take(2).toList(),
                ),
              ],
            ),
            const SizedBox(height: 16),

            // Quick AI Analyst CTA Banner
            GlassCard(
              onTap: () => state.setTab(2),
              gradient: LinearGradient(
                colors: [
                  AppColors.aiBlue.withValues(alpha: 0.22),
                  AppColors.aiPurple.withValues(alpha: 0.22),
                ],
                begin: Alignment.topLeft,
                end: Alignment.bottomRight,
              ),
              borderColor: AppColors.aiBlue.withValues(alpha: 0.5),
              child: Row(
                children: [
                  Container(
                    padding: const EdgeInsets.all(10),
                    decoration: BoxDecoration(gradient: AppColors.aiGradient, borderRadius: BorderRadius.circular(12)),
                    child: const Icon(Icons.auto_awesome_rounded, color: Colors.white, size: 22),
                  ),
                  const SizedBox(width: 12),
                  const Expanded(
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        Text('Ask TradeMind AI Analyst', style: TextStyle(color: AppColors.textPrimary, fontSize: 14, fontWeight: FontWeight.w700)),
                        SizedBox(height: 2),
                        Text('Tool-grounded TA, XGBoost / LSTM / RF probabilities & live risk checks', style: TextStyle(color: AppColors.textSecondary, fontSize: 11.5)),
                      ],
                    ),
                  ),
                  const Icon(Icons.chevron_right_rounded, color: AppColors.textPrimary),
                ],
              ),
            ),
            const SizedBox(height: 18),

            // Trending Movers
            if (trending.isNotEmpty) ...[
              SectionHeader(
                title: 'Trending Assets',
                trailing: TextButton(
                  onPressed: () => state.setTab(1),
                  child: const Text('See All', style: TextStyle(fontSize: 12, color: AppColors.aiBlue)),
                ),
              ),
              const SizedBox(height: 6),
              SizedBox(
                height: 108,
                child: ListView.separated(
                  scrollDirection: Axis.horizontal,
                  itemCount: trending.length,
                  separatorBuilder: (_, _) => const SizedBox(width: 10),
                  itemBuilder: (ctx, i) => _TrendingChipCard(quote: trending[i]),
                ),
              ),
              const SizedBox(height: 18),
            ],

            // Top Gainers & Losers
            if (gainers.isNotEmpty || losers.isNotEmpty) ...[
              const SectionHeader(title: 'Top Gainers & Losers', subtitle: 'Verified session moves across all active feeds'),
              const SizedBox(height: 8),
              Row(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Expanded(child: _MoversColumn(title: 'Top Gainers', items: gainers.take(4).toList(), isGain: true)),
                  const SizedBox(width: 10),
                  Expanded(child: _MoversColumn(title: 'Top Losers', items: losers.take(4).toList(), isGain: false)),
                ],
              ),
              const SizedBox(height: 18),
            ],

            // Recent AI Signals
            const SectionHeader(title: 'Recent AI Signals', subtitle: 'Generated & audited by multi-factor Signal Engine'),
            const SizedBox(height: 8),
            if (signals.isEmpty)
              GlassCard(
                child: Row(
                  children: [
                    const Icon(Icons.radar_rounded, color: AppColors.aiBlue),
                    const SizedBox(width: 10),
                    const Expanded(
                      child: Text(
                        'Tap any asset to run live Technical + ML + Risk analysis and generate a calibrated AI signal.',
                        style: TextStyle(color: AppColors.textSecondary, fontSize: 12),
                      ),
                    ),
                  ],
                ),
              )
            else
              ...signals.map((s) => _SignalListTile(signal: s)),

            // News Sentiment Strip
            if (state.news.isNotEmpty) ...[
              const SizedBox(height: 18),
              const SectionHeader(title: 'Financial News Sentiment', subtitle: 'Verified headlines • Yahoo Finance RSS / NewsAPI'),
              const SizedBox(height: 8),
              ...state.news.take(4).map((n) => _NewsCard(article: n)),
            ],
          ],
        ),
      ),
    );
  }
}

class _SentimentHeroCard extends StatelessWidget {
  final Map<String, dynamic> sentiment;
  final int verifiedCount;
  final String? timestamp;

  const _SentimentHeroCard({required this.sentiment, required this.verifiedCount, this.timestamp});

  @override
  Widget build(BuildContext context) {
    final label = sentiment['label']?.toString() ?? 'NEUTRAL';
    final bullPct = (sentiment['bullish_pct'] as num?)?.toDouble() ?? 50.0;
    final bearPct = (sentiment['bearish_pct'] as num?)?.toDouble() ?? 50.0;
    final adv = (sentiment['advancing'] as num?)?.toInt() ?? 0;
    final dec = (sentiment['declining'] as num?)?.toInt() ?? 0;
    final color = AppColors.trendColor(label);

    return GlassCard(
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            children: [
              const Text('MARKET SENTIMENT', style: TextStyle(color: AppColors.textMuted, fontSize: 10.5, fontWeight: FontWeight.w700, letterSpacing: 1.0)),
              const Spacer(),
              Text(
                'Updated ${Fmt.shortTime(timestamp)} • $verifiedCount assets',
                style: const TextStyle(color: AppColors.textMuted, fontSize: 10.5),
              ),
            ],
          ),
          const SizedBox(height: 8),
          Row(
            children: [
              Text(label, style: TextStyle(color: color, fontSize: 21, fontWeight: FontWeight.w800)),
              const Spacer(),
              StatusPill(label: '$adv Bullish', color: AppColors.bull, dense: true),
              const SizedBox(width: 6),
              StatusPill(label: '$dec Bearish', color: AppColors.bear, dense: true),
            ],
          ),
          const SizedBox(height: 10),
          ClipRRect(
            borderRadius: BorderRadius.circular(6),
            child: SizedBox(
              height: 8,
              child: Row(
                children: [
                  Expanded(flex: bullPct.round().clamp(1, 99), child: Container(color: AppColors.bull)),
                  Expanded(flex: bearPct.round().clamp(1, 99), child: Container(color: AppColors.bear)),
                ],
              ),
            ),
          ),
          const SizedBox(height: 5),
          Row(
            mainAxisAlignment: MainAxisAlignment.spaceBetween,
            children: [
              Text('Bullish ${bullPct.toStringAsFixed(1)}%', style: const TextStyle(color: AppColors.bull, fontSize: 11, fontWeight: FontWeight.w600)),
              Text('Bearish ${bearPct.toStringAsFixed(1)}%', style: const TextStyle(color: AppColors.bear, fontSize: 11, fontWeight: FontWeight.w600)),
            ],
          ),
        ],
      ),
    );
  }
}

class _MarketRegionCard extends StatelessWidget {
  final String title;
  final IconData icon;
  final Color accent;
  final String status;
  final List<Map<String, dynamic>> items;

  const _MarketRegionCard({
    required this.title,
    required this.icon,
    required this.accent,
    required this.status,
    required this.items,
  });

  @override
  Widget build(BuildContext context) {
    final open = status == 'OPEN';
    return GlassCard(
      padding: const EdgeInsets.all(11),
      onTap: items.isNotEmpty
          ? () => Navigator.of(context).push(MaterialPageRoute(
                builder: (_) => AssetDetailScreen(
                  symbol: items.first['symbol'].toString(),
                  displayName: items.first['display_name']?.toString(),
                ),
              ))
          : null,
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            children: [
              Icon(icon, size: 15, color: accent),
              const SizedBox(width: 5),
              Expanded(
                child: Text(title, style: const TextStyle(color: AppColors.textSecondary, fontSize: 10, fontWeight: FontWeight.w700), overflow: TextOverflow.ellipsis),
              ),
              Container(
                padding: const EdgeInsets.symmetric(horizontal: 5, vertical: 2),
                decoration: BoxDecoration(
                  color: (open ? AppColors.bull : AppColors.textMuted).withValues(alpha: 0.16),
                  borderRadius: BorderRadius.circular(5),
                ),
                child: Text(status, style: TextStyle(color: open ? AppColors.bull : AppColors.textMuted, fontSize: 8.5, fontWeight: FontWeight.w700)),
              ),
            ],
          ),
          const Spacer(),
          if (items.isEmpty)
            const Text('Awaiting live feed…', style: TextStyle(color: AppColors.textMuted, fontSize: 11))
          else
            ...items.map((q) {
              final chg = (q['change_pct'] as num?)?.toDouble() ?? 0.0;
              final col = chg >= 0 ? AppColors.bull : AppColors.bear;
              return Padding(
                padding: const EdgeInsets.only(top: 4),
                child: Row(
                  children: [
                    Expanded(
                      child: Text(
                        q['symbol']?.toString() ?? '',
                        style: const TextStyle(color: AppColors.textPrimary, fontSize: 11.5, fontWeight: FontWeight.w700),
                        overflow: TextOverflow.ellipsis,
                      ),
                    ),
                    Column(
                      crossAxisAlignment: CrossAxisAlignment.end,
                      children: [
                        Text(Fmt.price(q['price'] as num?, currency: q['currency']?.toString()), style: const TextStyle(color: AppColors.textPrimary, fontSize: 11, fontFamily: 'monospace', fontWeight: FontWeight.w600)),
                        Text(Fmt.pct(chg), style: TextStyle(color: col, fontSize: 10, fontWeight: FontWeight.w700)),
                      ],
                    ),
                  ],
                ),
              );
            }),
        ],
      ),
    );
  }
}

class _TrendingChipCard extends StatelessWidget {
  final Map<String, dynamic> quote;
  const _TrendingChipCard({required this.quote});

  @override
  Widget build(BuildContext context) {
    final chg = (quote['change_pct'] as num?)?.toDouble() ?? 0.0;
    final col = chg >= 0 ? AppColors.bull : AppColors.bear;
    return SizedBox(
      width: 142,
      child: GlassCard(
        padding: const EdgeInsets.all(11),
        onTap: () => Navigator.of(context).push(MaterialPageRoute(
          builder: (_) => AssetDetailScreen(
            symbol: quote['symbol'].toString(),
            displayName: quote['display_name']?.toString(),
          ),
        )),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(
              children: [
                Expanded(
                  child: Text(quote['symbol'].toString(), style: const TextStyle(color: AppColors.textPrimary, fontSize: 12.5, fontWeight: FontWeight.w800), overflow: TextOverflow.ellipsis),
                ),
                StatusPill(label: quote['feed_type'] == 'realtime' ? 'LIVE' : 'DLY', color: quote['feed_type'] == 'realtime' ? AppColors.bull : AppColors.neutral, dense: true),
              ],
            ),
            Text(quote['display_name']?.toString() ?? '', style: const TextStyle(color: AppColors.textMuted, fontSize: 10.5), maxLines: 1, overflow: TextOverflow.ellipsis),
            const Spacer(),
            Text(Fmt.price(quote['price'] as num?, currency: quote['currency']?.toString()), style: const TextStyle(color: AppColors.textPrimary, fontSize: 14, fontWeight: FontWeight.w700, fontFamily: 'monospace')),
            Text(Fmt.pct(chg), style: TextStyle(color: col, fontSize: 11.5, fontWeight: FontWeight.w700)),
          ],
        ),
      ),
    );
  }
}

class _MoversColumn extends StatelessWidget {
  final String title;
  final List<Map<String, dynamic>> items;
  final bool isGain;

  const _MoversColumn({required this.title, required this.items, required this.isGain});

  @override
  Widget build(BuildContext context) {
    final col = isGain ? AppColors.bull : AppColors.bear;
    return GlassCard(
      padding: const EdgeInsets.all(11),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            children: [
              Icon(isGain ? Icons.trending_up_rounded : Icons.trending_down_rounded, color: col, size: 16),
              const SizedBox(width: 5),
              Text(title, style: TextStyle(color: col, fontSize: 12, fontWeight: FontWeight.w700)),
            ],
          ),
          const SizedBox(height: 8),
          if (items.isEmpty)
            const Text('None', style: TextStyle(color: AppColors.textMuted, fontSize: 11))
          else
            ...items.map((q) => InkWell(
                  onTap: () => Navigator.of(context).push(MaterialPageRoute(
                    builder: (_) => AssetDetailScreen(symbol: q['symbol'].toString(), displayName: q['display_name']?.toString()),
                  )),
                  child: Padding(
                    padding: const EdgeInsets.symmetric(vertical: 5),
                    child: Row(
                      children: [
                        Expanded(
                          child: Text(q['symbol'].toString(), style: const TextStyle(color: AppColors.textPrimary, fontSize: 11.5, fontWeight: FontWeight.w600), overflow: TextOverflow.ellipsis),
                        ),
                        Text(Fmt.pct(q['change_pct'] as num?), style: TextStyle(color: col, fontSize: 11, fontWeight: FontWeight.w700, fontFamily: 'monospace')),
                      ],
                    ),
                  ),
                )),
        ],
      ),
    );
  }
}

class _SignalListTile extends StatelessWidget {
  final Map<String, dynamic> signal;
  const _SignalListTile({required this.signal});

  @override
  Widget build(BuildContext context) {
    final sig = signal['signal']?.toString() ?? 'HOLD';
    final col = AppColors.trendColor(sig);
    return GlassCard(
      margin: const EdgeInsets.only(bottom: 8),
      padding: const EdgeInsets.all(12),
      onTap: () => Navigator.of(context).push(MaterialPageRoute(
        builder: (_) => AssetDetailScreen(symbol: signal['symbol'].toString()),
      )),
      child: Row(
        children: [
          StatusPill(label: sig, color: col),
          const SizedBox(width: 10),
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text('${signal['symbol']} • ${signal['interval']}', style: const TextStyle(color: AppColors.textPrimary, fontSize: 13, fontWeight: FontWeight.w700)),
                Text('Trend: ${signal['trend']} • Risk: ${signal['risk_level']}', style: const TextStyle(color: AppColors.textSecondary, fontSize: 11)),
              ],
            ),
          ),
          Column(
            crossAxisAlignment: CrossAxisAlignment.end,
            children: [
              Text('${(signal['calibrated_confidence'] as num?)?.toStringAsFixed(0) ?? '—'}% conf', style: const TextStyle(color: AppColors.aiCyan, fontSize: 11.5, fontWeight: FontWeight.w700)),
              Text(Fmt.shortTime(signal['generated_at']?.toString()), style: const TextStyle(color: AppColors.textMuted, fontSize: 10)),
            ],
          ),
        ],
      ),
    );
  }
}

class _NewsCard extends StatelessWidget {
  final Map<String, dynamic> article;
  const _NewsCard({required this.article});

  @override
  Widget build(BuildContext context) {
    final sent = article['sentiment']?.toString() ?? 'Neutral';
    final col = AppColors.trendColor(sent);
    return GlassCard(
      margin: const EdgeInsets.only(bottom: 8),
      padding: const EdgeInsets.all(12),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            children: [
              StatusPill(label: sent.toUpperCase(), color: col, dense: true),
              const SizedBox(width: 8),
              Expanded(
                child: Text(
                  '${article['source'] ?? ''} • ${Fmt.dateTime(article['published_at']?.toString())}',
                  style: const TextStyle(color: AppColors.textMuted, fontSize: 10.5),
                  overflow: TextOverflow.ellipsis,
                ),
              ),
            ],
          ),
          const SizedBox(height: 6),
          Text(
            article['headline']?.toString() ?? '',
            style: const TextStyle(color: AppColors.textPrimary, fontSize: 12.5, fontWeight: FontWeight.w600, height: 1.3),
            maxLines: 2,
            overflow: TextOverflow.ellipsis,
          ),
        ],
      ),
    );
  }
}
