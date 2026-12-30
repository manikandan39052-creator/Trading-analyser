import 'package:material_ui/material_ui.dart';

import '../core/theme.dart';

/// Glass-like dark terminal card container.
class GlassCard extends StatelessWidget {
  final Widget child;
  final EdgeInsetsGeometry padding;
  final EdgeInsetsGeometry? margin;
  final VoidCallback? onTap;
  final Color? borderColor;
  final Gradient? gradient;

  const GlassCard({
    super.key,
    required this.child,
    this.padding = const EdgeInsets.all(14),
    this.margin,
    this.onTap,
    this.borderColor,
    this.gradient,
  });

  @override
  Widget build(BuildContext context) {
    final content = Container(
      margin: margin,
      padding: padding,
      decoration: BoxDecoration(
        gradient: gradient ?? AppColors.cardGradient,
        borderRadius: BorderRadius.circular(16),
        border: Border.all(color: borderColor ?? AppColors.border, width: 0.9),
      ),
      child: child,
    );
    if (onTap == null) return content;
    return InkWell(
      onTap: onTap,
      borderRadius: BorderRadius.circular(16),
      child: content,
    );
  }
}

/// Compact pill badge for trend, signal, risk, or feed status.
class StatusPill extends StatelessWidget {
  final String label;
  final Color color;
  final IconData? icon;
  final bool dense;

  const StatusPill({
    super.key,
    required this.label,
    required this.color,
    this.icon,
    this.dense = false,
  });

  @override
  Widget build(BuildContext context) {
    return Container(
      padding: EdgeInsets.symmetric(horizontal: dense ? 7 : 9, vertical: dense ? 3 : 4),
      decoration: BoxDecoration(
        color: color.withValues(alpha: 0.14),
        borderRadius: BorderRadius.circular(8),
        border: Border.all(color: color.withValues(alpha: 0.4), width: 0.8),
      ),
      child: Row(
        mainAxisSize: MainAxisSize.min,
        children: [
          if (icon != null) ...[
            Icon(icon, size: dense ? 11 : 12, color: color),
            const SizedBox(width: 4),
          ],
          Text(
            label,
            style: TextStyle(
              color: color,
              fontSize: dense ? 10 : 11,
              fontWeight: FontWeight.w700,
              letterSpacing: 0.3,
            ),
          ),
        ],
      ),
    );
  }
}

/// Honest connection & data freshness banner.
class ConnectionBanner extends StatelessWidget {
  final bool online;
  final bool wsConnected;
  final String? error;
  final VoidCallback? onRetry;
  final VoidCallback? onConfigure;

  const ConnectionBanner({
    super.key,
    required this.online,
    required this.wsConnected,
    this.error,
    this.onRetry,
    this.onConfigure,
  });

  @override
  Widget build(BuildContext context) {
    if (online) {
      return Container(
        padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 7),
        decoration: BoxDecoration(
          color: AppColors.bullDim,
          borderRadius: BorderRadius.circular(10),
          border: Border.all(color: AppColors.bull.withValues(alpha: 0.35)),
        ),
        child: Row(
          children: [
            Container(
              width: 7,
              height: 7,
              decoration: BoxDecoration(color: AppColors.bull, shape: BoxShape.circle),
            ),
            const SizedBox(width: 8),
            Expanded(
              child: Text(
                wsConnected
                    ? 'LIVE CONNECTED • WebSocket Active • Crypto real-time, Equities delayed'
                    : 'CONNECTED • REST Sync Active • Crypto real-time, Equities delayed',
                style: const TextStyle(color: AppColors.bull, fontSize: 11, fontWeight: FontWeight.w600),
                overflow: TextOverflow.ellipsis,
              ),
            ),
          ],
        ),
      );
    }

    return Container(
      padding: const EdgeInsets.all(12),
      decoration: BoxDecoration(
        color: AppColors.bearDim,
        borderRadius: BorderRadius.circular(12),
        border: Border.all(color: AppColors.bear.withValues(alpha: 0.45)),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            children: [
              const Icon(Icons.cloud_off_rounded, color: AppColors.bear, size: 17),
              const SizedBox(width: 8),
              const Expanded(
                child: Text(
                  'Backend Disconnected — No live prices fabricated',
                  style: TextStyle(color: AppColors.bear, fontSize: 12, fontWeight: FontWeight.w700),
                ),
              ),
            ],
          ),
          if (error != null && error!.isNotEmpty) ...[
            const SizedBox(height: 4),
            Text(error!, style: const TextStyle(color: AppColors.textSecondary, fontSize: 11), maxLines: 2, overflow: TextOverflow.ellipsis),
          ],
          const SizedBox(height: 8),
          Row(
            children: [
              if (onRetry != null)
                TextButton.icon(
                  onPressed: onRetry,
                  icon: const Icon(Icons.refresh, size: 15),
                  label: const Text('Retry'),
                  style: TextButton.styleFrom(
                    foregroundColor: AppColors.textPrimary,
                    backgroundColor: AppColors.card,
                    padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 6),
                    minimumSize: Size.zero,
                    tapTargetSize: MaterialTapTargetSize.shrinkWrap,
                  ),
                ),
              const SizedBox(width: 8),
              if (onConfigure != null)
                TextButton.icon(
                  onPressed: onConfigure,
                  icon: const Icon(Icons.settings_ethernet, size: 15),
                  label: const Text('Configure URL'),
                  style: TextButton.styleFrom(
                    foregroundColor: AppColors.aiBlue,
                    padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 6),
                    minimumSize: Size.zero,
                    tapTargetSize: MaterialTapTargetSize.shrinkWrap,
                  ),
                ),
            ],
          ),
        ],
      ),
    );
  }
}

/// Visual 3-way ML probability bar (DOWN / SIDEWAYS / UP).
class ProbabilityBar extends StatelessWidget {
  final double probUp;
  final double probSideways;
  final double probDown;

  const ProbabilityBar({
    super.key,
    required this.probUp,
    required this.probSideways,
    required this.probDown,
  });

  @override
  Widget build(BuildContext context) {
    final sum = (probUp + probSideways + probDown).clamp(0.001, 10.0);
    final u = (probUp / sum * 100).round();
    final f = (probSideways / sum * 100).round();
    final d = (100 - u - f).clamp(0, 100);
    return Column(
      children: [
        ClipRRect(
          borderRadius: BorderRadius.circular(6),
          child: SizedBox(
            height: 9,
            child: Row(
              children: [
                if (u > 0) Expanded(flex: u, child: Container(color: AppColors.bull)),
                if (f > 0) Expanded(flex: f, child: Container(color: AppColors.neutral)),
                if (d > 0) Expanded(flex: d, child: Container(color: AppColors.bear)),
              ],
            ),
          ),
        ),
        const SizedBox(height: 5),
        Row(
          mainAxisAlignment: MainAxisAlignment.spaceBetween,
          children: [
            Text('UP ${(probUp * 100).toStringAsFixed(1)}%', style: const TextStyle(color: AppColors.bull, fontSize: 10.5, fontWeight: FontWeight.w700)),
            Text('FLAT ${(probSideways * 100).toStringAsFixed(1)}%', style: const TextStyle(color: AppColors.neutral, fontSize: 10.5, fontWeight: FontWeight.w600)),
            Text('DOWN ${(probDown * 100).toStringAsFixed(1)}%', style: const TextStyle(color: AppColors.bear, fontSize: 10.5, fontWeight: FontWeight.w700)),
          ],
        ),
      ],
    );
  }
}

/// Zero-dependency Markdown-lite renderer optimized for AI Analyst responses.
class TradingMarkdown extends StatelessWidget {
  final String text;

  const TradingMarkdown({super.key, required this.text});

  @override
  Widget build(BuildContext context) {
    final lines = text.split('\n');
    final widgets = <Widget>[];
    final tableRows = <List<String>>[];

    void flushTable() {
      if (tableRows.isEmpty) return;
      final header = tableRows.first;
      final body = tableRows.length > 1 ? tableRows.sublist(1) : <List<String>>[];
      widgets.add(
        Container(
          margin: const EdgeInsets.symmetric(vertical: 8),
          decoration: BoxDecoration(
            color: AppColors.bgSecondary,
            borderRadius: BorderRadius.circular(10),
            border: Border.all(color: AppColors.border),
          ),
          child: SingleChildScrollView(
            scrollDirection: Axis.horizontal,
            child: DataTable(
              headingRowHeight: 32,
              dataRowMinHeight: 30,
              dataRowMaxHeight: 42,
              horizontalMargin: 10,
              columnSpacing: 14,
              headingTextStyle: const TextStyle(color: AppColors.aiCyan, fontSize: 11, fontWeight: FontWeight.w700),
              dataTextStyle: const TextStyle(color: AppColors.textPrimary, fontSize: 11),
              columns: header
                  .map((h) => DataColumn(label: Text(_stripMd(h))))
                  .toList(),
              rows: body
                  .map((row) => DataRow(
                        cells: List.generate(
                          header.length,
                          (i) => DataCell(Text(i < row.length ? _stripMd(row[i]) : '')),
                        ),
                      ))
                  .toList(),
            ),
          ),
        ),
      );
      tableRows.clear();
    }

    for (final rawLine in lines) {
      final line = rawLine.trimRight();
      if (line.trim().startsWith('|') && line.trim().endsWith('|')) {
        final cells = line.trim().split('|').where((c) => c.isNotEmpty).map((c) => c.trim()).toList();
        final isSep = cells.every((c) => RegExp(r'^:?-{2,}:?$').hasMatch(c));
        if (!isSep) tableRows.add(cells);
        continue;
      } else {
        flushTable();
      }

      if (line.trim().isEmpty) {
        widgets.add(const SizedBox(height: 5));
      } else if (line.startsWith('### ')) {
        widgets.add(Padding(
          padding: const EdgeInsets.only(top: 6, bottom: 4),
          child: Text(
            _stripMd(line.substring(4)),
            style: const TextStyle(color: AppColors.textPrimary, fontSize: 15, fontWeight: FontWeight.w700),
          ),
        ));
      } else if (line.startsWith('#### ')) {
        widgets.add(Padding(
          padding: const EdgeInsets.only(top: 7, bottom: 3),
          child: Text(
            _stripMd(line.substring(5)),
            style: const TextStyle(color: AppColors.aiCyan, fontSize: 13, fontWeight: FontWeight.w700),
          ),
        ));
      } else if (line.startsWith('- ') || line.startsWith('* ')) {
        widgets.add(Padding(
          padding: const EdgeInsets.only(left: 4, top: 2, bottom: 2),
          child: Row(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              const Text('•  ', style: TextStyle(color: AppColors.aiBlue, fontWeight: FontWeight.bold)),
              Expanded(child: _richInline(line.substring(2))),
            ],
          ),
        ));
      } else if (line.startsWith('_') && line.endsWith('_') && line.length > 2) {
        widgets.add(Padding(
          padding: const EdgeInsets.only(top: 4),
          child: Text(
            line.substring(1, line.length - 1),
            style: const TextStyle(color: AppColors.textMuted, fontSize: 11, fontStyle: FontStyle.italic),
          ),
        ));
      } else {
        widgets.add(Padding(
          padding: const EdgeInsets.symmetric(vertical: 1.5),
          child: _richInline(line),
        ));
      }
    }
    flushTable();

    return Column(crossAxisAlignment: CrossAxisAlignment.start, children: widgets);
  }

  String _stripMd(String s) => s.replaceAll('**', '').replaceAll('`', '').replaceAll('*', '');

  Widget _richInline(String s) {
    final spans = <InlineSpan>[];
    final reg = RegExp(r'(\*\*[^*]+\*\*|`[^`]+`)');
    int idx = 0;
    for (final m in reg.allMatches(s)) {
      if (m.start > idx) {
        spans.add(TextSpan(text: s.substring(idx, m.start)));
      }
      final tok = m.group(0)!;
      if (tok.startsWith('**')) {
        spans.add(TextSpan(
          text: tok.substring(2, tok.length - 2),
          style: const TextStyle(color: AppColors.textPrimary, fontWeight: FontWeight.w700),
        ));
      } else {
        spans.add(TextSpan(
          text: tok.substring(1, tok.length - 1),
          style: const TextStyle(
            color: AppColors.aiCyan,
            fontFamily: 'monospace',
            fontSize: 12,
            backgroundColor: AppColors.bgSecondary,
          ),
        ));
      }
      idx = m.end;
    }
    if (idx < s.length) spans.add(TextSpan(text: s.substring(idx)));
    return RichText(
      text: TextSpan(
        style: const TextStyle(color: AppColors.textSecondary, fontSize: 13, height: 1.42),
        children: spans,
      ),
    );
  }
}

class SectionHeader extends StatelessWidget {
  final String title;
  final String? subtitle;
  final Widget? trailing;

  const SectionHeader({super.key, required this.title, this.subtitle, this.trailing});

  @override
  Widget build(BuildContext context) {
    return Row(
      children: [
        Expanded(
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text(
                title,
                style: const TextStyle(
                  color: AppColors.textPrimary,
                  fontSize: 15,
                  fontWeight: FontWeight.w700,
                  letterSpacing: -0.2,
                ),
              ),
              if (subtitle != null)
                Text(subtitle!, style: const TextStyle(color: AppColors.textMuted, fontSize: 11)),
            ],
          ),
        ),
        ?trailing,
      ],
    );
  }
}
