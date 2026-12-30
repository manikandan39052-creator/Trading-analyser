import 'package:material_ui/material_ui.dart';
import 'package:provider/provider.dart';

import '../core/formatters.dart';
import '../core/theme.dart';
import '../providers/app_state.dart';
import '../widgets/terminal_widgets.dart';

class AiAnalystScreen extends StatefulWidget {
  const AiAnalystScreen({super.key});

  @override
  State<AiAnalystScreen> createState() => _AiAnalystScreenState();
}

class _AiAnalystScreenState extends State<AiAnalystScreen> {
  final TextEditingController _ctrl = TextEditingController();
  final ScrollController _scroll = ScrollController();

  final _suggestions = const [
    'Analyse Bitcoin right now',
    'What is the current NIFTY 50 trend?',
    'Compare BTC and ETH',
    'Which assets are showing bullish momentum?',
    'Give me today\'s market summary',
    'What are the support and resistance levels of AAPL?',
  ];

  void _scrollToBottom() {
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (_scroll.hasClients) {
        _scroll.animateTo(
          _scroll.position.maxScrollExtent + 120,
          duration: const Duration(milliseconds: 280),
          curve: Curves.easeOut,
        );
      }
    });
  }

  Future<void> _send([String? override]) async {
    final text = (override ?? _ctrl.text).trim();
    if (text.isEmpty) return;
    _ctrl.clear();
    final state = context.read<AppState>();
    _scrollToBottom();
    await state.sendChatMessage(text);
    _scrollToBottom();
  }

  void _openHistorySheet(BuildContext context, AppState state) {
    showModalBottomSheet(
      context: context,
      backgroundColor: AppColors.surface,
      shape: const RoundedRectangleBorder(borderRadius: BorderRadius.vertical(top: Radius.circular(20))),
      builder: (_) => SafeArea(
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            const SizedBox(height: 12),
            Padding(
              padding: const EdgeInsets.symmetric(horizontal: 16),
              child: Row(
                children: [
                  const Text('Conversation History', style: TextStyle(color: AppColors.textPrimary, fontSize: 16, fontWeight: FontWeight.w700)),
                  const Spacer(),
                  TextButton.icon(
                    onPressed: () {
                      state.startNewChat();
                      Navigator.pop(context);
                    },
                    icon: const Icon(Icons.add_rounded, size: 18),
                    label: const Text('New Chat'),
                  ),
                ],
              ),
            ),
            const Divider(color: AppColors.borderSubtle),
            if (state.chatSessions.isEmpty)
              const Padding(
                padding: EdgeInsets.all(24),
                child: Text('No saved conversations yet.', style: TextStyle(color: AppColors.textMuted)),
              )
            else
              Flexible(
                child: ListView.builder(
                  shrinkWrap: true,
                  itemCount: state.chatSessions.length,
                  itemBuilder: (_, i) {
                    final s = state.chatSessions[i];
                    final active = s['id'] == state.activeSessionId;
                    return ListTile(
                      leading: Icon(Icons.chat_bubble_outline_rounded, size: 18, color: active ? AppColors.aiBlue : AppColors.textMuted),
                      title: Text(s['title']?.toString() ?? 'Session', maxLines: 1, overflow: TextOverflow.ellipsis, style: TextStyle(color: AppColors.textPrimary, fontWeight: active ? FontWeight.w700 : FontWeight.w500)),
                      subtitle: Text(Fmt.dateTime(s['updated_at']?.toString()), style: const TextStyle(color: AppColors.textMuted, fontSize: 11)),
                      trailing: IconButton(
                        icon: const Icon(Icons.delete_outline_rounded, size: 18, color: AppColors.bear),
                        onPressed: () async {
                          await state.deleteActiveOrSession(s['id'].toString());
                          if (context.mounted) Navigator.pop(context);
                        },
                      ),
                      onTap: () {
                        state.openChatSession(s['id'].toString());
                        Navigator.pop(context);
                      },
                    );
                  },
                ),
              ),
            const SizedBox(height: 8),
          ],
        ),
      ),
    );
  }

  @override
  void dispose() {
    _ctrl.dispose();
    _scroll.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final state = context.watch<AppState>();
    // Auto-dispatch prompt sent from Asset Detail ("Ask AI Analyst about SYMBOL")
    final pending = state.consumePendingChatPrompt();
    if (pending != null) {
      WidgetsBinding.instance.addPostFrameCallback((_) => _send(pending));
    }

    return Scaffold(
      appBar: AppBar(
        title: Row(
          children: [
            Container(
              padding: const EdgeInsets.all(6),
              decoration: BoxDecoration(gradient: AppColors.aiGradient, borderRadius: BorderRadius.circular(9)),
              child: const Icon(Icons.auto_awesome_rounded, color: Colors.white, size: 17),
            ),
            const SizedBox(width: 10),
            const Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text('AI Trading Analyst', style: TextStyle(fontSize: 16, fontWeight: FontWeight.w800)),
                Text('Tool-grounded • Zero fabricated numbers', style: TextStyle(fontSize: 10, color: AppColors.aiCyan)),
              ],
            ),
          ],
        ),
        actions: [
          IconButton(
            tooltip: 'Chat History',
            onPressed: () => _openHistorySheet(context, state),
            icon: const Icon(Icons.history_rounded),
          ),
          IconButton(
            tooltip: 'New Conversation',
            onPressed: state.startNewChat,
            icon: const Icon(Icons.add_comment_outlined),
          ),
        ],
      ),
      body: Column(
        children: [
          Expanded(
            child: state.chatMessages.isEmpty
                ? _buildWelcome()
                : ListView.builder(
                    controller: _scroll,
                    padding: const EdgeInsets.fromLTRB(12, 10, 12, 12),
                    itemCount: state.chatMessages.length + (state.chatSending ? 1 : 0),
                    itemBuilder: (_, i) {
                      if (i == state.chatMessages.length) {
                        return _buildThinkingBubble();
                      }
                      return _ChatBubble(entry: state.chatMessages[i]);
                    },
                  ),
          ),
          _buildInputBar(state),
        ],
      ),
    );
  }

  Widget _buildWelcome() {
    return ListView(
      padding: const EdgeInsets.fromLTRB(16, 20, 16, 16),
      children: [
        Center(
          child: Container(
            width: 64,
            height: 64,
            decoration: BoxDecoration(
              gradient: AppColors.aiGradient,
              borderRadius: BorderRadius.circular(20),
              boxShadow: [
                BoxShadow(color: AppColors.aiBlue.withValues(alpha: 0.35), blurRadius: 22),
              ],
            ),
            child: const Icon(Icons.psychology_alt_rounded, color: Colors.white, size: 34),
          ),
        ),
        const SizedBox(height: 14),
        const Text(
          'Your Quantitative AI Analyst',
          textAlign: TextAlign.center,
          style: TextStyle(color: AppColors.textPrimary, fontSize: 19, fontWeight: FontWeight.w800),
        ),
        const SizedBox(height: 6),
        const Text(
          'Every answer invokes live backend tools for market prices, technical indicators, multi-factor trends, XGBoost / LSTM / RF predictions, and risk analysis.',
          textAlign: TextAlign.center,
          style: TextStyle(color: AppColors.textSecondary, fontSize: 12.5, height: 1.4),
        ),
        const SizedBox(height: 22),
        const Text('SUGGESTED QUESTIONS', style: TextStyle(color: AppColors.textMuted, fontSize: 10.5, fontWeight: FontWeight.w700, letterSpacing: 0.9)),
        const SizedBox(height: 8),
        ..._suggestions.map((q) => GlassCard(
              margin: const EdgeInsets.only(bottom: 8),
              padding: const EdgeInsets.symmetric(horizontal: 13, vertical: 11),
              onTap: () => _send(q),
              child: Row(
                children: [
                  const Icon(Icons.bolt_rounded, color: AppColors.aiBlue, size: 17),
                  const SizedBox(width: 9),
                  Expanded(child: Text(q, style: const TextStyle(color: AppColors.textPrimary, fontSize: 13))),
                  const Icon(Icons.arrow_forward_ios_rounded, color: AppColors.textMuted, size: 12),
                ],
              ),
            )),
      ],
    );
  }

  Widget _buildThinkingBubble() {
    return Align(
      alignment: Alignment.centerLeft,
      child: Container(
        margin: const EdgeInsets.symmetric(vertical: 6),
        padding: const EdgeInsets.all(13),
        decoration: BoxDecoration(
          color: AppColors.card,
          borderRadius: BorderRadius.circular(14),
          border: Border.all(color: AppColors.aiBlue.withValues(alpha: 0.4)),
        ),
        child: const Row(
          mainAxisSize: MainAxisSize.min,
          children: [
            SizedBox(width: 15, height: 15, child: CircularProgressIndicator(strokeWidth: 2, color: AppColors.aiCyan)),
            SizedBox(width: 10),
            Text('Calling live market, TA, ML & risk tools…', style: TextStyle(color: AppColors.aiCyan, fontSize: 12)),
          ],
        ),
      ),
    );
  }

  Widget _buildInputBar(AppState state) {
    return SafeArea(
      top: false,
      child: Container(
        padding: const EdgeInsets.fromLTRB(12, 8, 12, 10),
        decoration: const BoxDecoration(
          color: AppColors.bgSecondary,
          border: Border(top: BorderSide(color: AppColors.borderSubtle)),
        ),
        child: Row(
          children: [
            Expanded(
              child: TextField(
                controller: _ctrl,
                minLines: 1,
                maxLines: 3,
                textInputAction: TextInputAction.send,
                onSubmitted: (_) => _send(),
                decoration: const InputDecoration(
                  hintText: 'Ask about BTC, NIFTY 50, AAPL, trends, risk…',
                ),
              ),
            ),
            const SizedBox(width: 8),
            InkWell(
              onTap: state.chatSending ? null : () => _send(),
              borderRadius: BorderRadius.circular(12),
              child: Container(
                width: 46,
                height: 46,
                decoration: BoxDecoration(
                  gradient: state.chatSending ? null : AppColors.aiGradient,
                  color: state.chatSending ? AppColors.cardElevated : null,
                  borderRadius: BorderRadius.circular(12),
                ),
                child: const Icon(Icons.send_rounded, color: Colors.white, size: 20),
              ),
            ),
          ],
        ),
      ),
    );
  }
}

class _ChatBubble extends StatelessWidget {
  final ChatEntry entry;
  const _ChatBubble({required this.entry});

  @override
  Widget build(BuildContext context) {
    final isUser = entry.role == 'user';
    return Align(
      alignment: isUser ? Alignment.centerRight : Alignment.centerLeft,
      child: Container(
        margin: const EdgeInsets.symmetric(vertical: 6),
        padding: const EdgeInsets.all(13),
        constraints: BoxConstraints(maxWidth: MediaQuery.of(context).size.width * (isUser ? 0.80 : 0.94)),
        decoration: BoxDecoration(
          gradient: isUser ? AppColors.aiGradient : AppColors.cardGradient,
          borderRadius: BorderRadius.only(
            topLeft: const Radius.circular(16),
            topRight: const Radius.circular(16),
            bottomLeft: Radius.circular(isUser ? 16 : 4),
            bottomRight: Radius.circular(isUser ? 4 : 16),
          ),
          border: isUser ? null : Border.all(color: AppColors.border),
        ),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            if (!isUser && entry.toolsUsed.isNotEmpty) ...[
              Wrap(
                spacing: 5,
                runSpacing: 4,
                children: entry.toolsUsed
                    .take(5)
                    .map((t) => Container(
                          padding: const EdgeInsets.symmetric(horizontal: 6, vertical: 2),
                          decoration: BoxDecoration(
                            color: AppColors.aiBlue.withValues(alpha: 0.14),
                            borderRadius: BorderRadius.circular(6),
                            border: Border.all(color: AppColors.aiBlue.withValues(alpha: 0.35)),
                          ),
                          child: Text(t, style: const TextStyle(color: AppColors.aiCyan, fontSize: 9.5, fontFamily: 'monospace')),
                        ))
                    .toList(),
              ),
              const SizedBox(height: 8),
            ],
            if (isUser)
              Text(entry.content, style: const TextStyle(color: Colors.white, fontSize: 13.5, fontWeight: FontWeight.w500))
            else
              TradingMarkdown(text: entry.content),
            if (entry.timestamp != null) ...[
              const SizedBox(height: 5),
              Text(
                '${Fmt.shortTime(entry.timestamp)}${entry.llmMode != null ? ' • ${entry.llmMode}' : ''}',
                style: TextStyle(color: isUser ? Colors.white70 : AppColors.textMuted, fontSize: 9.5),
              ),
            ],
          ],
        ),
      ),
    );
  }
}
