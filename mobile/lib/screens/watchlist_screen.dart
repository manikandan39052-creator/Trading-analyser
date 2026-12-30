import 'package:material_ui/material_ui.dart';
import 'package:provider/provider.dart';

import '../core/formatters.dart';
import '../core/theme.dart';
import '../providers/app_state.dart';
import '../widgets/terminal_widgets.dart';
import 'asset_detail_screen.dart';

class WatchlistScreen extends StatelessWidget {
  const WatchlistScreen({super.key});

  void _openAddDialog(BuildContext context, AppState state) {
    String filter = '';
    showModalBottomSheet(
      context: context,
      isScrollControlled: true,
      backgroundColor: AppColors.surface,
      shape: const RoundedRectangleBorder(borderRadius: BorderRadius.vertical(top: Radius.circular(20))),
      builder: (ctx) => StatefulBuilder(
        builder: (ctx, setModalState) {
          final matches = state.assetsCatalog.where((a) {
            if (filter.isEmpty) return true;
            final ql = filter.toLowerCase();
            return (a['symbol']?.toString().toLowerCase().contains(ql) ?? false) ||
                (a['display_name']?.toString().toLowerCase().contains(ql) ?? false);
          }).toList();

          return DraggableScrollableSheet(
            expand: false,
            initialChildSize: 0.72,
            builder: (_, scrollCtrl) => Column(
              children: [
                const SizedBox(height: 12),
                const Text('Add Asset to Watchlist', style: TextStyle(color: AppColors.textPrimary, fontSize: 16, fontWeight: FontWeight.w700)),
                Padding(
                  padding: const EdgeInsets.all(14),
                  child: TextField(
                    decoration: const InputDecoration(
                      hintText: 'Search symbols…',
                      prefixIcon: Icon(Icons.search_rounded),
                    ),
                    onChanged: (v) => setModalState(() => filter = v.trim()),
                  ),
                ),
                Expanded(
                  child: ListView.builder(
                    controller: scrollCtrl,
                    itemCount: matches.length,
                    itemBuilder: (_, i) {
                      final a = matches[i];
                      final sym = a['symbol'].toString();
                      final added = state.isInWatchlist(sym);
                      return ListTile(
                        title: Text(sym, style: const TextStyle(color: AppColors.textPrimary, fontWeight: FontWeight.w700)),
                        subtitle: Text('${a['display_name']} • ${a['market']} (${a['exchange']})', style: const TextStyle(color: AppColors.textMuted, fontSize: 11.5)),
                        trailing: IconButton(
                          icon: Icon(added ? Icons.check_circle_rounded : Icons.add_circle_outline_rounded, color: added ? AppColors.bull : AppColors.aiBlue),
                          onPressed: () async {
                            try {
                              await state.toggleWatchlist(sym);
                              setModalState(() {});
                            } catch (e) {
                              if (ctx.mounted) {
                                ScaffoldMessenger.of(ctx).showSnackBar(SnackBar(content: Text(e.toString())));
                              }
                            }
                          },
                        ),
                      );
                    },
                  ),
                ),
              ],
            ),
          );
        },
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final state = context.watch<AppState>();
    return Scaffold(
      appBar: AppBar(
        title: const Text('Watchlist'),
        actions: [
          if (state.isAuthenticated)
            IconButton(
              tooltip: 'Add Asset',
              onPressed: () => _openAddDialog(context, state),
              icon: const Icon(Icons.add_rounded),
            ),
          if (state.isAuthenticated)
            IconButton(
              tooltip: 'Sync Watchlist',
              onPressed: state.loadWatchlist,
              icon: const Icon(Icons.refresh_rounded),
            ),
        ],
      ),
      body: !state.isAuthenticated
          ? Center(
              child: Padding(
                padding: const EdgeInsets.all(28),
                child: GlassCard(
                  child: Column(
                    mainAxisSize: MainAxisSize.min,
                    children: [
                      const Icon(Icons.bookmark_border_rounded, size: 42, color: AppColors.aiBlue),
                      const SizedBox(height: 12),
                      const Text('Sign in to Sync Your Watchlist', style: TextStyle(color: AppColors.textPrimary, fontSize: 16, fontWeight: FontWeight.w700)),
                      const SizedBox(height: 6),
                      const Text(
                        'Watchlists are persisted in PostgreSQL / SQLite and synchronized securely across sessions.',
                        textAlign: TextAlign.center,
                        style: TextStyle(color: AppColors.textSecondary, fontSize: 12.5),
                      ),
                      const SizedBox(height: 16),
                      ElevatedButton.icon(
                        onPressed: () => state.setTab(4),
                        icon: const Icon(Icons.login_rounded, size: 18),
                        label: const Text('Go to Profile & Sign In'),
                        style: ElevatedButton.styleFrom(
                          backgroundColor: AppColors.aiBlue,
                          foregroundColor: Colors.white,
                          shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(10)),
                        ),
                      ),
                    ],
                  ),
                ),
              ),
            )
          : RefreshIndicator(
              onRefresh: state.loadWatchlist,
              child: state.watchlist.isEmpty
                  ? ListView(
                      padding: const EdgeInsets.all(28),
                      children: [
                        GlassCard(
                          child: Column(
                            children: [
                              const Icon(Icons.playlist_add_rounded, size: 36, color: AppColors.textMuted),
                              const SizedBox(height: 8),
                              const Text('Your watchlist is empty.', style: TextStyle(color: AppColors.textPrimary, fontWeight: FontWeight.w600)),
                              const SizedBox(height: 12),
                              OutlinedButton.icon(
                                onPressed: () => _openAddDialog(context, state),
                                icon: const Icon(Icons.add),
                                label: const Text('Add Assets'),
                              ),
                            ],
                          ),
                        ),
                      ],
                    )
                  : ListView.builder(
                      padding: const EdgeInsets.fromLTRB(14, 8, 14, 24),
                      itemCount: state.watchlist.length,
                      itemBuilder: (_, i) {
                        final item = state.watchlist[i];
                        final sym = item['symbol'].toString();
                        final q = item['quote'] as Map<String, dynamic>?;
                        final chg = (q?['change_pct'] as num?)?.toDouble();
                        final col = chg == null ? AppColors.textMuted : (chg >= 0 ? AppColors.bull : AppColors.bear);
                        final trend = item['latest_trend']?.toString();
                        final sig = item['latest_signal']?.toString();

                        return GlassCard(
                          margin: const EdgeInsets.only(bottom: 9),
                          padding: const EdgeInsets.all(13),
                          onTap: () => Navigator.of(context).push(MaterialPageRoute(
                            builder: (_) => AssetDetailScreen(symbol: sym, displayName: item['display_name']?.toString()),
                          )),
                          child: Column(
                            children: [
                              Row(
                                children: [
                                  Expanded(
                                    child: Column(
                                      crossAxisAlignment: CrossAxisAlignment.start,
                                      children: [
                                        Text(sym, style: const TextStyle(color: AppColors.textPrimary, fontSize: 14, fontWeight: FontWeight.w800)),
                                        Text('${item['display_name']} • ${item['exchange']}', style: const TextStyle(color: AppColors.textMuted, fontSize: 11)),
                                      ],
                                    ),
                                  ),
                                  Column(
                                    crossAxisAlignment: CrossAxisAlignment.end,
                                    children: [
                                      Text(q != null ? Fmt.price(q['price'] as num?, currency: q['currency']?.toString()) : '—', style: const TextStyle(color: AppColors.textPrimary, fontSize: 13.5, fontFamily: 'monospace', fontWeight: FontWeight.w700)),
                                      Text(chg != null ? Fmt.pct(chg) : 'Unavailable', style: TextStyle(color: col, fontSize: 11.5, fontWeight: FontWeight.w700)),
                                    ],
                                  ),
                                  IconButton(
                                    icon: const Icon(Icons.close_rounded, size: 18, color: AppColors.textMuted),
                                    onPressed: () => state.toggleWatchlist(sym),
                                  ),
                                ],
                              ),
                              if (trend != null || sig != null) ...[
                                const SizedBox(height: 6),
                                Row(
                                  children: [
                                    if (trend != null) StatusPill(label: trend, color: AppColors.trendColor(trend), dense: true),
                                    const SizedBox(width: 6),
                                    if (sig != null) StatusPill(label: 'SIGNAL: $sig', color: AppColors.trendColor(sig), dense: true),
                                  ],
                                ),
                              ],
                            ],
                          ),
                        );
                      },
                    ),
            ),
    );
  }
}
