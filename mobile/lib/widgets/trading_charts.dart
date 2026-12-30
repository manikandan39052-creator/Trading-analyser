import 'dart:math' as math;

import 'package:material_ui/material_ui.dart';

import '../core/formatters.dart';
import '../core/theme.dart';

/// Interactive Candlestick chart with EMA, Bollinger Bands, VWAP, Support/Resistance, and Volume.
class InteractiveCandlestickChart extends StatefulWidget {
  final List<Map<String, dynamic>> candles;
  final Map<String, dynamic>? series;
  final List<double> supports;
  final List<double> resistances;
  final bool showEma9;
  final bool showEma20;
  final bool showEma50;
  final bool showBb;
  final bool showVwap;
  final bool showSr;
  final String currency;

  const InteractiveCandlestickChart({
    super.key,
    required this.candles,
    this.series,
    this.supports = const [],
    this.resistances = const [],
    this.showEma9 = true,
    this.showEma20 = true,
    this.showEma50 = false,
    this.showBb = false,
    this.showVwap = false,
    this.showSr = true,
    this.currency = 'USD',
  });

  @override
  State<InteractiveCandlestickChart> createState() => _InteractiveCandlestickChartState();
}

class _InteractiveCandlestickChartState extends State<InteractiveCandlestickChart> {
  int? _selectedIdx;

  List<double?> _tailSeries(String key, int len) {
    final raw = widget.series?[key];
    if (raw is! List || raw.isEmpty) return List.filled(len, null);
    final vals = raw.map<double?>((e) => e is num ? e.toDouble() : null).toList();
    if (vals.length >= len) return vals.sublist(vals.length - len);
    return [...List<double?>.filled(len - vals.length, null), ...vals];
  }

  @override
  Widget build(BuildContext context) {
    final bars = widget.candles.length > 75
        ? widget.candles.sublist(widget.candles.length - 75)
        : widget.candles;
    if (bars.isEmpty) {
      return const SizedBox(
        height: 220,
        child: Center(child: Text('No chart data available', style: TextStyle(color: AppColors.textMuted))),
      );
    }

    final n = bars.length;
    final sel = _selectedIdx?.clamp(0, n - 1);
    final activeBar = sel != null ? bars[sel] : bars.last;

    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        // Live OHLCV Crosshair Readout Bar
        Padding(
          padding: const EdgeInsets.only(bottom: 6),
          child: Wrap(
            spacing: 10,
            runSpacing: 2,
            children: [
              _ohlcChip('O', activeBar['open'], AppColors.textSecondary),
              _ohlcChip('H', activeBar['high'], AppColors.bull),
              _ohlcChip('L', activeBar['low'], AppColors.bear),
              _ohlcChip('C', activeBar['close'], AppColors.textPrimary),
              Text(
                'V ${Fmt.compactVol(activeBar['volume'] as num?)}',
                style: const TextStyle(color: AppColors.textMuted, fontSize: 10.5, fontFamily: 'monospace'),
              ),
              if (sel != null)
                Text(
                  Fmt.shortTime(activeBar['timestamp']?.toString()),
                  style: const TextStyle(color: AppColors.aiCyan, fontSize: 10.5, fontWeight: FontWeight.w600),
                ),
            ],
          ),
        ),
        GestureDetector(
          onHorizontalDragUpdate: (d) => _updateSelection(d.localPosition.dx, context, n),
          onTapDown: (d) => _updateSelection(d.localPosition.dx, context, n),
          onTapUp: (_) {},
          onLongPressEnd: (_) => setState(() => _selectedIdx = null),
          child: SizedBox(
            height: 245,
            width: double.infinity,
            child: LayoutBuilder(
              builder: (context, constraints) {
                return CustomPaint(
                  size: Size(constraints.maxWidth, 245),
                  painter: _CandlePainter(
                    bars: bars,
                    ema9: widget.showEma9 ? _tailSeries('ema_9', n) : const [],
                    ema20: widget.showEma20 ? _tailSeries('ema_20', n) : const [],
                    ema50: widget.showEma50 ? _tailSeries('ema_50', n) : const [],
                    bbUpper: widget.showBb ? _tailSeries('bb_upper', n) : const [],
                    bbLower: widget.showBb ? _tailSeries('bb_lower', n) : const [],
                    vwap: widget.showVwap ? _tailSeries('vwap', n) : const [],
                    supports: widget.showSr ? widget.supports : const [],
                    resistances: widget.showSr ? widget.resistances : const [],
                    selectedIndex: sel,
                  ),
                );
              },
            ),
          ),
        ),
      ],
    );
  }

  void _updateSelection(double dx, BuildContext ctx, int n) {
    final w = (ctx.size?.width ?? 320) - 56;
    if (w <= 0) return;
    final idx = ((dx / w) * n).floor().clamp(0, n - 1);
    setState(() => _selectedIdx = idx);
  }

  Widget _ohlcChip(String label, dynamic val, Color color) {
    final numVal = val is num ? val : null;
    return RichText(
      text: TextSpan(
        style: const TextStyle(fontSize: 10.5, fontFamily: 'monospace'),
        children: [
          TextSpan(text: '$label ', style: const TextStyle(color: AppColors.textMuted)),
          TextSpan(text: Fmt.price(numVal), style: TextStyle(color: color, fontWeight: FontWeight.w600)),
        ],
      ),
    );
  }
}

class _CandlePainter extends CustomPainter {
  final List<Map<String, dynamic>> bars;
  final List<double?> ema9;
  final List<double?> ema20;
  final List<double?> ema50;
  final List<double?> bbUpper;
  final List<double?> bbLower;
  final List<double?> vwap;
  final List<double> supports;
  final List<double> resistances;
  final int? selectedIndex;

  _CandlePainter({
    required this.bars,
    required this.ema9,
    required this.ema20,
    required this.ema50,
    required this.bbUpper,
    required this.bbLower,
    required this.vwap,
    required this.supports,
    required this.resistances,
    this.selectedIndex,
  });

  @override
  void paint(Canvas canvas, Size size) {
    const rightAxis = 56.0;
    final plotW = size.width - rightAxis;
    final priceH = size.height * 0.77;
    final volTop = priceH + 8;
    final volH = size.height - volTop - 2;
    final n = bars.length;
    if (n == 0 || plotW <= 0) return;

    double minP = double.infinity;
    double maxP = -double.infinity;
    double maxVol = 0.0;

    for (final b in bars) {
      final h = (b['high'] as num).toDouble();
      final l = (b['low'] as num).toDouble();
      final v = (b['volume'] as num?)?.toDouble() ?? 0.0;
      if (h > maxP) maxP = h;
      if (l < minP) minP = l;
      if (v > maxVol) maxVol = v;
    }
    for (final x in bbUpper) {
      if (x != null && x > maxP) maxP = x;
    }
    for (final x in bbLower) {
      if (x != null && x < minP) minP = x;
    }
    final pad = (maxP - minP) * 0.08;
    if (pad == 0) {
      minP -= 1;
      maxP += 1;
    } else {
      minP -= pad;
      maxP += pad;
    }
    double yForPrice(double p) => priceH - ((p - minP) / (maxP - minP)) * priceH;
    final step = plotW / n;
    final bodyW = math.max(2.2, step * 0.62);

    // Subtle horizontal grid + right price axis labels
    final gridPaint = Paint()..color = AppColors.borderSubtle..strokeWidth = 0.6;
    for (int i = 0; i <= 4; i++) {
      final y = priceH * (i / 4);
      canvas.drawLine(Offset(0, y), Offset(plotW, y), gridPaint);
      final pv = maxP - (maxP - minP) * (i / 4);
      final tp = TextPainter(
        text: TextSpan(
          text: pv >= 1000 ? pv.toStringAsFixed(0) : (pv >= 1 ? pv.toStringAsFixed(2) : pv.toStringAsFixed(4)),
          style: const TextStyle(color: AppColors.textMuted, fontSize: 9.5, fontFamily: 'monospace'),
        ),
        textDirection: TextDirection.ltr,
      )..layout();
      tp.paint(canvas, Offset(plotW + 5, y - tp.height / 2));
    }

    // Support & resistance dashed lines
    void drawSr(List<double> levels, Color color) {
      final p = Paint()..color = color.withValues(alpha: 0.45)..strokeWidth = 1.0;
      for (final lv in levels) {
        if (lv < minP || lv > maxP) continue;
        final y = yForPrice(lv);
        for (double x = 0; x < plotW; x += 8) {
          canvas.drawLine(Offset(x, y), Offset(math.min(x + 4, plotW), y), p);
        }
      }
    }
    drawSr(supports, AppColors.bull);
    drawSr(resistances, AppColors.bear);

    // Candles + volume bars
    for (int i = 0; i < n; i++) {
      final b = bars[i];
      final o = (b['open'] as num).toDouble();
      final h = (b['high'] as num).toDouble();
      final l = (b['low'] as num).toDouble();
      final c = (b['close'] as num).toDouble();
      final v = (b['volume'] as num?)?.toDouble() ?? 0.0;
      final cx = i * step + step / 2;
      final isBull = c >= o;
      final col = isBull ? AppColors.bull : AppColors.bear;

      final wickP = Paint()..color = col..strokeWidth = 1.1;
      canvas.drawLine(Offset(cx, yForPrice(h)), Offset(cx, yForPrice(l)), wickP);

      final yOpen = yForPrice(o);
      final yClose = yForPrice(c);
      final top = math.min(yOpen, yClose);
      final bot = math.max(yOpen, yClose);
      final rect = Rect.fromLTWH(cx - bodyW / 2, top, bodyW, math.max(1.4, bot - top));
      canvas.drawRect(rect, Paint()..color = col);

      if (maxVol > 0) {
        final vh = (v / maxVol) * volH;
        canvas.drawRect(
          Rect.fromLTWH(cx - bodyW / 2, volTop + volH - vh, bodyW, vh),
          Paint()..color = col.withValues(alpha: 0.35),
        );
      }
    }

    // Indicator overlay helper
    void drawLineSeries(List<double?> vals, Color color, {double stroke = 1.3}) {
      if (vals.isEmpty) return;
      final path = Path();
      bool started = false;
      for (int i = 0; i < math.min(n, vals.length); i++) {
        final v = vals[i];
        if (v == null || v.isNaN) {
          started = false;
          continue;
        }
        final pt = Offset(i * step + step / 2, yForPrice(v));
        if (!started) {
          path.moveTo(pt.dx, pt.dy);
          started = true;
        } else {
          path.lineTo(pt.dx, pt.dy);
        }
      }
      canvas.drawPath(
        path,
        Paint()
          ..color = color
          ..strokeWidth = stroke
          ..style = PaintingStyle.stroke,
      );
    }

    drawLineSeries(bbUpper, AppColors.aiPurple.withValues(alpha: 0.65), stroke: 1.0);
    drawLineSeries(bbLower, AppColors.aiPurple.withValues(alpha: 0.65), stroke: 1.0);
    drawLineSeries(vwap, AppColors.aiCyan, stroke: 1.2);
    drawLineSeries(ema50, const Color(0xFFFF8C42), stroke: 1.3);
    drawLineSeries(ema20, AppColors.aiBlue, stroke: 1.3);
    drawLineSeries(ema9, AppColors.neutral, stroke: 1.2);

    // Crosshair on selected bar
    if (selectedIndex != null && selectedIndex! < n) {
      final cx = selectedIndex! * step + step / 2;
      final c = (bars[selectedIndex!]['close'] as num).toDouble();
      final cy = yForPrice(c);
      final cp = Paint()..color = AppColors.textSecondary.withValues(alpha: 0.65)..strokeWidth = 0.8;
      canvas.drawLine(Offset(cx, 0), Offset(cx, size.height), cp);
      canvas.drawLine(Offset(0, cy), Offset(plotW, cy), cp);
      canvas.drawCircle(Offset(cx, cy), 3.5, Paint()..color = AppColors.aiBlue);
    }
  }

  @override
  bool shouldRepaint(covariant _CandlePainter oldDelegate) => true;
}

/// RSI (14) sub-chart with 70/30 reference bands.
class RsiMiniChart extends StatelessWidget {
  final List<double?> values;

  const RsiMiniChart({super.key, required this.values});

  @override
  Widget build(BuildContext context) {
    final tail = values.length > 75 ? values.sublist(values.length - 75) : values;
    return SizedBox(
      height: 76,
      width: double.infinity,
      child: CustomPaint(painter: _RsiPainter(tail)),
    );
  }
}

class _RsiPainter extends CustomPainter {
  final List<double?> vals;
  _RsiPainter(this.vals);

  @override
  void paint(Canvas canvas, Size size) {
    final w = size.width;
    final h = size.height;
    double yFor(double v) => h - (v.clamp(0, 100) / 100.0) * h;

    // OB/OS shaded band
    canvas.drawRect(
      Rect.fromLTRB(0, yFor(70), w, yFor(30)),
      Paint()..color = AppColors.aiPurple.withValues(alpha: 0.08),
    );
    canvas.drawLine(Offset(0, yFor(70)), Offset(w, yFor(70)), Paint()..color = AppColors.bear.withValues(alpha: 0.45)..strokeWidth = 0.7);
    canvas.drawLine(Offset(0, yFor(50)), Offset(w, yFor(50)), Paint()..color = AppColors.border..strokeWidth = 0.6);
    canvas.drawLine(Offset(0, yFor(30)), Offset(w, yFor(30)), Paint()..color = AppColors.bull.withValues(alpha: 0.45)..strokeWidth = 0.7);

    final validCount = vals.where((v) => v != null).length;
    if (validCount < 2) return;
    final step = w / math.max(1, vals.length - 1);
    final path = Path();
    bool started = false;
    for (int i = 0; i < vals.length; i++) {
      final v = vals[i];
      if (v == null) {
        started = false;
        continue;
      }
      final pt = Offset(i * step, yFor(v));
      if (!started) {
        path.moveTo(pt.dx, pt.dy);
        started = true;
      } else {
        path.lineTo(pt.dx, pt.dy);
      }
    }
    canvas.drawPath(
      path,
      Paint()
        ..color = AppColors.aiPurple
        ..strokeWidth = 1.6
        ..style = PaintingStyle.stroke,
    );
  }

  @override
  bool shouldRepaint(covariant _RsiPainter oldDelegate) => true;
}

/// MACD line + Signal line + Histogram sub-chart.
class MacdMiniChart extends StatelessWidget {
  final List<double?> macd;
  final List<double?> signal;
  final List<double?> hist;

  const MacdMiniChart({super.key, required this.macd, required this.signal, required this.hist});

  @override
  Widget build(BuildContext context) {
    final len = math.min(75, hist.length);
    return SizedBox(
      height: 82,
      width: double.infinity,
      child: CustomPaint(
        painter: _MacdPainter(
          macd.length > len ? macd.sublist(macd.length - len) : macd,
          signal.length > len ? signal.sublist(signal.length - len) : signal,
          hist.length > len ? hist.sublist(hist.length - len) : hist,
        ),
      ),
    );
  }
}

class _MacdPainter extends CustomPainter {
  final List<double?> macd;
  final List<double?> signal;
  final List<double?> hist;
  _MacdPainter(this.macd, this.signal, this.hist);

  @override
  void paint(Canvas canvas, Size size) {
    final n = hist.length;
    if (n < 2) return;
    double absMax = 0.0001;
    for (final list in [macd, signal, hist]) {
      for (final v in list) {
        if (v != null && v.abs() > absMax) absMax = v.abs();
      }
    }
    final midY = size.height / 2;
    double yFor(double v) => midY - (v / (absMax * 1.15)) * (size.height / 2);

    canvas.drawLine(Offset(0, midY), Offset(size.width, midY), Paint()..color = AppColors.border..strokeWidth = 0.7);
    final step = size.width / n;
    final barW = math.max(1.5, step * 0.6);

    for (int i = 0; i < n; i++) {
      final hv = hist[i];
      if (hv == null) continue;
      final cx = i * step + step / 2;
      final y = yFor(hv);
      canvas.drawRect(
        Rect.fromLTRB(cx - barW / 2, math.min(midY, y), cx + barW / 2, math.max(midY, y)),
        Paint()..color = (hv >= 0 ? AppColors.bull : AppColors.bear).withValues(alpha: 0.65),
      );
    }

    void drawLine(List<double?> vals, Color color) {
      final path = Path();
      bool started = false;
      for (int i = 0; i < math.min(n, vals.length); i++) {
        final v = vals[i];
        if (v == null) {
          started = false;
          continue;
        }
        final pt = Offset(i * step + step / 2, yFor(v));
        if (!started) {
          path.moveTo(pt.dx, pt.dy);
          started = true;
        } else {
          path.lineTo(pt.dx, pt.dy);
        }
      }
      canvas.drawPath(path, Paint()..color = color..strokeWidth = 1.3..style = PaintingStyle.stroke);
    }

    drawLine(macd, AppColors.aiBlue);
    drawLine(signal, AppColors.neutral);
  }

  @override
  bool shouldRepaint(covariant _MacdPainter oldDelegate) => true;
}
