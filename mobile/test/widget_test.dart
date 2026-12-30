import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:trademind_ai/core/formatters.dart';
import 'package:trademind_ai/main.dart';
import 'package:trademind_ai/widgets/terminal_widgets.dart';

void main() {
  setUp(() {
    SharedPreferences.setMockInitialValues({});
  });

  test('Fmt formats prices, percentages, and volumes accurately', () {
    expect(Fmt.price(48500.25, currency: 'USD'), r'$48,500.25');
    expect(Fmt.price(24510.5, currency: 'INR'), '₹24,510.50');
    expect(Fmt.pct(2.345), '+2.35%');
    expect(Fmt.pct(-1.2), '-1.20%');
    expect(Fmt.compactVol(1250000), '1.25M');
  });

  testWidgets('TradeMind AI renders all 5 bottom navigation tabs', (WidgetTester tester) async {
    await tester.pumpWidget(const TradeMindApp());
    await tester.pump(const Duration(milliseconds: 200));

    expect(find.text('Home'), findsOneWidget);
    expect(find.text('Markets'), findsOneWidget);
    expect(find.text('AI Analyst'), findsOneWidget);
    expect(find.text('Watchlist'), findsOneWidget);
    expect(find.text('Profile'), findsOneWidget);

    await tester.tap(find.text('AI Analyst'));
    await tester.pump(const Duration(milliseconds: 200));
    expect(find.text('Your Quantitative AI Analyst'), findsOneWidget);

    await tester.tap(find.text('Profile'));
    await tester.pump(const Duration(milliseconds: 200));
    expect(find.text('Backend & API Connection'), findsOneWidget);
  });

  testWidgets('TradingMarkdown and ProbabilityBar render cleanly', (WidgetTester tester) async {
    await tester.pumpWidget(
      const MaterialApp(
        home: Scaffold(
          body: Column(
            children: [
              TradingMarkdown(text: '### Bitcoin\n**Price:** `\$48,000`\n- Bullish EMA stack'),
              ProbabilityBar(probUp: 0.52, probSideways: 0.28, probDown: 0.20),
            ],
          ),
        ),
      ),
    );
    expect(find.text('Bitcoin'), findsOneWidget);
    expect(find.text('UP 52.0%'), findsOneWidget);
    expect(find.text('FLAT 28.0%'), findsOneWidget);
    expect(find.text('DOWN 20.0%'), findsOneWidget);
  });
}
