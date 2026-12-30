import 'package:material_ui/material_ui.dart';
import 'package:provider/provider.dart';

import '../core/formatters.dart';
import '../core/theme.dart';
import '../providers/app_state.dart';
import '../widgets/terminal_widgets.dart';

class ProfileScreen extends StatefulWidget {
  const ProfileScreen({super.key});

  @override
  State<ProfileScreen> createState() => _ProfileScreenState();
}

class _ProfileScreenState extends State<ProfileScreen> {
  final TextEditingController _urlCtrl = TextEditingController();
  bool _savingUrl = false;

  @override
  void initState() {
    super.initState();
    _urlCtrl.text = context.read<AppState>().backendUrl;
  }

  @override
  void dispose() {
    _urlCtrl.dispose();
    super.dispose();
  }

  void _openAuthSheet(BuildContext context, {bool isRegister = false}) {
    final emailCtrl = TextEditingController();
    final passCtrl = TextEditingController();
    final nameCtrl = TextEditingController();
    bool reg = isRegister;
    bool busy = false;
    String? err;

    showModalBottomSheet(
      context: context,
      isScrollControlled: true,
      backgroundColor: AppColors.surface,
      shape: const RoundedRectangleBorder(borderRadius: BorderRadius.vertical(top: Radius.circular(20))),
      builder: (ctx) => StatefulBuilder(
        builder: (ctx, setM) => Padding(
          padding: EdgeInsets.fromLTRB(20, 18, 20, MediaQuery.of(ctx).viewInsets.bottom + 24),
          child: Column(
            mainAxisSize: MainAxisSize.min,
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              Text(reg ? 'Create TradeMind AI Account' : 'Sign In to TradeMind AI', style: const TextStyle(color: AppColors.textPrimary, fontSize: 18, fontWeight: FontWeight.w800)),
              const SizedBox(height: 12),
              if (reg) ...[
                TextField(controller: nameCtrl, decoration: const InputDecoration(labelText: 'Full Name')),
                const SizedBox(height: 10),
              ],
              TextField(controller: emailCtrl, keyboardType: TextInputType.emailAddress, decoration: const InputDecoration(labelText: 'Email')),
              const SizedBox(height: 10),
              TextField(controller: passCtrl, obscureText: true, decoration: const InputDecoration(labelText: 'Password (min 6 chars)')),
              if (err != null) ...[
                const SizedBox(height: 8),
                Text(err!, style: const TextStyle(color: AppColors.bear, fontSize: 12)),
              ],
              const SizedBox(height: 14),
              ElevatedButton(
                onPressed: busy
                    ? null
                    : () async {
                        setM(() {
                          busy = true;
                          err = null;
                        });
                        try {
                          final st = context.read<AppState>();
                          if (reg) {
                            await st.register(emailCtrl.text.trim(), passCtrl.text, nameCtrl.text.trim().isEmpty ? 'Trader' : nameCtrl.text.trim());
                          } else {
                            await st.login(emailCtrl.text.trim(), passCtrl.text);
                          }
                          if (ctx.mounted) Navigator.pop(ctx);
                        } catch (e) {
                          setM(() => err = e.toString());
                        } finally {
                          setM(() => busy = false);
                        }
                      },
                style: ElevatedButton.styleFrom(
                  backgroundColor: AppColors.aiBlue,
                  foregroundColor: Colors.white,
                  padding: const EdgeInsets.symmetric(vertical: 13),
                  shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(12)),
                ),
                child: Text(busy ? 'Please wait…' : (reg ? 'Create Account' : 'Sign In')),
              ),
              TextButton(
                onPressed: () => setM(() {
                  reg = !reg;
                  err = null;
                }),
                child: Text(reg ? 'Already have an account? Sign In' : 'New to TradeMind AI? Create Account'),
              ),
            ],
          ),
        ),
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final state = context.watch<AppState>();
    final providers = ((state.systemStatus?['providers'] as List?) ?? [])
        .whereType<Map<String, dynamic>>()
        .toList();
    final activeModels = ((state.systemStatus?['active_models'] as List?) ?? [])
        .whereType<Map<String, dynamic>>()
        .toList();

    return Scaffold(
      appBar: AppBar(title: const Text('Profile & Settings')),
      body: ListView(
        padding: const EdgeInsets.fromLTRB(14, 6, 14, 28),
        children: [
          // User Profile Card
          GlassCard(
            child: state.isAuthenticated
                ? Row(
                    children: [
                      CircleAvatar(
                        radius: 24,
                        backgroundColor: AppColors.aiBlue,
                        child: Text(
                          (state.user?['full_name']?.toString() ?? 'T').substring(0, 1).toUpperCase(),
                          style: const TextStyle(color: Colors.white, fontSize: 18, fontWeight: FontWeight.w800),
                        ),
                      ),
                      const SizedBox(width: 12),
                      Expanded(
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: [
                            Text(state.user?['full_name']?.toString() ?? 'Trader', style: const TextStyle(color: AppColors.textPrimary, fontSize: 15.5, fontWeight: FontWeight.w800)),
                            Text(state.user?['email']?.toString() ?? '', style: const TextStyle(color: AppColors.textSecondary, fontSize: 12)),
                          ],
                        ),
                      ),
                      TextButton.icon(
                        onPressed: state.logout,
                        icon: const Icon(Icons.logout_rounded, size: 17, color: AppColors.bear),
                        label: const Text('Logout', style: TextStyle(color: AppColors.bear)),
                      ),
                    ],
                  )
                : Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      const Text('Guest Terminal Mode', style: TextStyle(color: AppColors.textPrimary, fontSize: 15.5, fontWeight: FontWeight.w800)),
                      const SizedBox(height: 4),
                      const Text('Sign in to sync your watchlist, preferences, and alerts across sessions.', style: TextStyle(color: AppColors.textSecondary, fontSize: 12)),
                      const SizedBox(height: 12),
                      Row(
                        children: [
                          Expanded(
                            child: ElevatedButton(
                              onPressed: () => _openAuthSheet(context, isRegister: false),
                              style: ElevatedButton.styleFrom(backgroundColor: AppColors.aiBlue, foregroundColor: Colors.white),
                              child: const Text('Sign In'),
                            ),
                          ),
                          const SizedBox(width: 10),
                          Expanded(
                            child: OutlinedButton(
                              onPressed: () => _openAuthSheet(context, isRegister: true),
                              child: const Text('Register'),
                            ),
                          ),
                        ],
                      ),
                    ],
                  ),
          ),
          const SizedBox(height: 14),

          // Backend URL & Live Connection Status
          const SectionHeader(
            title: 'Backend & API Connection',
            subtitle: 'Private broker & LLM keys live ONLY on the backend server',
          ),
          const SizedBox(height: 8),
          GlassCard(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Row(
                  children: [
                    StatusPill(
                      label: state.backendOnline ? 'SERVER ONLINE' : 'DISCONNECTED',
                      color: state.backendOnline ? AppColors.bull : AppColors.bear,
                      dense: true,
                    ),
                    const SizedBox(width: 8),
                    if (state.systemStatus?['database'] != null)
                      StatusPill(label: 'DB: ${state.systemStatus!['database'].toString().toUpperCase()}', color: AppColors.aiCyan, dense: true),
                    const SizedBox(width: 6),
                    if (state.systemStatus?['cache']?['backend'] != null)
                      StatusPill(label: 'CACHE: ${state.systemStatus!['cache']['backend'].toString().toUpperCase()}', color: AppColors.aiPurple, dense: true),
                  ],
                ),
                const SizedBox(height: 10),
                TextField(
                  controller: _urlCtrl,
                  decoration: const InputDecoration(
                    labelText: 'FastAPI Backend Base URL',
                    hintText: 'https://your-backend.example.com or http://10.0.2.2:8000',
                    isDense: true,
                  ),
                ),
                const SizedBox(height: 8),
                SizedBox(
                  width: double.infinity,
                  child: ElevatedButton.icon(
                    onPressed: _savingUrl
                        ? null
                        : () async {
                          final messenger = ScaffoldMessenger.of(context);
                            setState(() => _savingUrl = true);
                            await state.setBackendUrl(_urlCtrl.text);
                            if (mounted) {
                              setState(() => _savingUrl = false);
                              messenger.showSnackBar(
                                SnackBar(content: Text(state.backendOnline ? 'Connected to backend!' : 'Could not reach backend URL.')),
                              );
                            }
                          },
                    icon: const Icon(Icons.sync_rounded, size: 17),
                    label: Text(_savingUrl ? 'Connecting…' : 'Save & Test Connection'),
                    style: ElevatedButton.styleFrom(backgroundColor: AppColors.aiBlue, foregroundColor: Colors.white),
                  ),
                ),
                if (providers.isNotEmpty) ...[
                  const Divider(color: AppColors.borderSubtle, height: 18),
                  const Text('Data Providers Status', style: TextStyle(color: AppColors.textSecondary, fontSize: 11.5, fontWeight: FontWeight.w700)),
                  const SizedBox(height: 6),
                  ...providers.map((p) {
                    final conf = p['configured'] == true;
                    final ok = p['healthy'] == true && conf;
                    return Padding(
                      padding: const EdgeInsets.symmetric(vertical: 4),
                      child: Row(
                        children: [
                          Icon(ok ? Icons.check_circle_rounded : (conf ? Icons.error_rounded : Icons.key_off_rounded), size: 15, color: ok ? AppColors.bull : (conf ? AppColors.bear : AppColors.textMuted)),
                          const SizedBox(width: 8),
                          Expanded(
                            child: Column(
                              crossAxisAlignment: CrossAxisAlignment.start,
                              children: [
                                Text('${p['name']} (${p['feed_type']})', style: const TextStyle(color: AppColors.textPrimary, fontSize: 12, fontWeight: FontWeight.w600)),
                                Text(p['notes']?.toString() ?? '', style: const TextStyle(color: AppColors.textMuted, fontSize: 10), maxLines: 1, overflow: TextOverflow.ellipsis),
                              ],
                            ),
                          ),
                          if (p['last_latency_ms'] != null)
                            Text('${p['last_latency_ms']}ms', style: const TextStyle(color: AppColors.aiCyan, fontSize: 10.5, fontFamily: 'monospace')),
                        ],
                      ),
                    );
                  }),
                ],
              ],
            ),
          ),
          const SizedBox(height: 14),

          // ML Model Versions & Validation Metrics
          if (activeModels.isNotEmpty) ...[
            const SectionHeader(
              title: 'Trained ML Models & Validation',
              subtitle: 'Honest out-of-sample walk-forward metrics (no fabricated accuracy)',
            ),
            const SizedBox(height: 8),
            GlassCard(
              child: Column(
                children: activeModels.map((m) {
                  final acc = (m['accuracy'] as num?)?.toDouble();
                  final hit = (m['directional_hit_rate'] as num?)?.toDouble();
                  return Padding(
                    padding: const EdgeInsets.symmetric(vertical: 5),
                    child: Row(
                      children: [
                        const Icon(Icons.model_training_rounded, size: 18, color: AppColors.aiPurple),
                        const SizedBox(width: 8),
                        Expanded(
                          child: Column(
                            crossAxisAlignment: CrossAxisAlignment.start,
                            children: [
                              Text('${m['name'].toString().toUpperCase()} • ${m['version']}', style: const TextStyle(color: AppColors.textPrimary, fontSize: 11.5, fontWeight: FontWeight.w700)),
                              Text('${m['samples']} samples • ${Fmt.dateTime(m['trained_at']?.toString())}', style: const TextStyle(color: AppColors.textMuted, fontSize: 10)),
                            ],
                          ),
                        ),
                        Column(
                          crossAxisAlignment: CrossAxisAlignment.end,
                          children: [
                            Text('Acc ${acc != null ? '${(acc * 100).toStringAsFixed(1)}%' : '—'}', style: const TextStyle(color: AppColors.aiCyan, fontSize: 10.5, fontWeight: FontWeight.w700)),
                            Text('Hit ${hit != null ? '${(hit * 100).toStringAsFixed(1)}%' : '—'}', style: const TextStyle(color: AppColors.textSecondary, fontSize: 10)),
                          ],
                        ),
                      ],
                    ),
                  );
                }).toList(),
              ),
            ),
            const SizedBox(height: 14),
          ],

          // Preferences
          const SectionHeader(title: 'Trading Preferences'),
          const SizedBox(height: 8),
          GlassCard(
            child: Column(
              children: [
                DropdownButtonFormField<String>(
                  initialValue: state.preferredMarket,
                  dropdownColor: AppColors.cardElevated,
                  decoration: const InputDecoration(labelText: 'Preferred Market', isDense: true),
                  items: ['CRYPTO', 'INDIA', 'US', 'FOREX'].map((m) => DropdownMenuItem(value: m, child: Text(m))).toList(),
                  onChanged: (v) => state.updateLocalSettings(market: v),
                ),
                const SizedBox(height: 10),
                DropdownButtonFormField<String>(
                  initialValue: state.defaultTimeframe,
                  dropdownColor: AppColors.cardElevated,
                  decoration: const InputDecoration(labelText: 'Default Timeframe', isDense: true),
                  items: ['1m', '5m', '15m', '30m', '1h', '4h', '1d', '1wk'].map((m) => DropdownMenuItem(value: m, child: Text(m))).toList(),
                  onChanged: (v) => state.updateLocalSettings(timeframe: v),
                ),
                const SizedBox(height: 10),
                DropdownButtonFormField<int>(
                  initialValue: state.refreshSeconds,
                  dropdownColor: AppColors.cardElevated,
                  decoration: const InputDecoration(labelText: 'Data Refresh Interval', isDense: true),
                  items: [10, 15, 20, 30, 60].map((s) => DropdownMenuItem(value: s, child: Text('Every $s seconds'))).toList(),
                  onChanged: (v) => state.updateLocalSettings(refresh: v),
                ),
                const SizedBox(height: 10),
                DropdownButtonFormField<String>(
                  initialValue: state.accentName,
                  dropdownColor: AppColors.cardElevated,
                  decoration: const InputDecoration(labelText: 'Terminal Accent Color', isDense: true),
                  items: const [
                    DropdownMenuItem(value: 'blue', child: Text('AI Electric Blue')),
                    DropdownMenuItem(value: 'purple', child: Text('AI Violet Purple')),
                    DropdownMenuItem(value: 'emerald', child: Text('Emerald Bull')),
                    DropdownMenuItem(value: 'cyan', child: Text('Terminal Cyan')),
                  ],
                  onChanged: (v) => state.updateLocalSettings(accent: v),
                ),
              ],
            ),
          ),
          const SizedBox(height: 14),

          // Notification Preferences & Active Alerts
          const SectionHeader(title: 'Notifications & Price Alerts'),
          const SizedBox(height: 8),
          GlassCard(
            child: Column(
              children: [
                ...state.notificationPrefs.entries.map((e) => SwitchListTile(
                      dense: true,
                      contentPadding: EdgeInsets.zero,
                      title: Text(
                        e.key.replaceAll('_', ' ').toUpperCase(),
                        style: const TextStyle(color: AppColors.textPrimary, fontSize: 11.5, fontWeight: FontWeight.w600),
                      ),
                      value: e.value,
                      activeThumbColor: AppColors.aiBlue,
                      onChanged: (val) {
                        final copy = Map<String, bool>.from(state.notificationPrefs);
                        copy[e.key] = val;
                        state.updateLocalSettings(notifPrefs: copy);
                      },
                    )),
                if (state.alerts.isNotEmpty) ...[
                  const Divider(color: AppColors.borderSubtle),
                  ...state.alerts.take(5).map((a) => ListTile(
                        dense: true,
                        contentPadding: EdgeInsets.zero,
                        leading: Icon(a['is_triggered'] == true ? Icons.notifications_active : Icons.notifications_outlined, size: 18, color: a['is_triggered'] == true ? AppColors.bull : AppColors.aiBlue),
                        title: Text(a['message']?.toString() ?? '', style: const TextStyle(color: AppColors.textPrimary, fontSize: 11.5)),
                        trailing: IconButton(
                          icon: const Icon(Icons.delete_outline, size: 17, color: AppColors.bear),
                          onPressed: () => state.removeAlert((a['id'] as num).toInt()),
                        ),
                      )),
                ],
              ],
            ),
          ),
          const SizedBox(height: 14),

          // Privacy & Security Note
          const GlassCard(
            child: Row(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Icon(Icons.shield_outlined, color: AppColors.bull, size: 19),
                SizedBox(width: 10),
                Expanded(
                  child: Text(
                    'Security Guarantee: Zero private broker, market-data, or LLM API keys are embedded inside this Android APK. All market analysis is educational only and not financial advice.',
                    style: TextStyle(color: AppColors.textSecondary, fontSize: 11, height: 1.4),
                  ),
                ),
              ],
            ),
          ),
        ],
      ),
    );
  }
}
