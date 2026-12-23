import 'package:flutter/material.dart';
import 'package:provider/provider.dart';
import '../../core/theme/app_theme.dart';
import '../../providers/app_providers.dart';

class AiAssistantScreen extends StatefulWidget {
  const AiAssistantScreen({super.key});

  @override
  State<AiAssistantScreen> createState() => _AiAssistantScreenState();
}

class _AiAssistantScreenState extends State<AiAssistantScreen> {
  final _inputCtrl = TextEditingController();
  final _scrollCtrl = ScrollController();
  final _messages = <Map<String, dynamic>>[];
  AuthController? _auth;
  String? _lastUid;
  String? _conversationId;
  bool _shareContext = true;
  bool _sending = false;
  int _reqSeq = 0;

  static const int _maxMessageLength = 2000;

  static const _prompts = [
    'Can I afford a car?',
    'How much should I save every month?',
    'What is the difference between FD and SIP?',
    'How does SWP work?',
    'Should I compare loan prepayment and investing?',
    'How much emergency money should I keep?',
    'Explain my financial plan.',
    'Why is my financial health score low?',
  ];

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    final nextAuth = context.read<AuthController>();
    if (!identical(_auth, nextAuth)) {
      _auth?.removeListener(_onAuthChanged);
      _auth = nextAuth;
      _auth!.addListener(_onAuthChanged);
      _syncUid(nextAuth.userId, fromInit: true);
    }
  }

  void _onAuthChanged() {
    if (!mounted) return;
    _syncUid(_auth?.userId, fromInit: false);
  }

  void _syncUid(String? uid, {required bool fromInit}) {
    if (uid == _lastUid) return;
    final switched = _lastUid != null;
    _lastUid = uid;
    _reqSeq++; // Invalidates any in-flight AI reply belonging to the previous user.
    if (switched && !fromInit) {
      setState(() {
        _messages.clear();
        _conversationId = null;
        _sending = false;
        _inputCtrl.clear();
      });
    }
  }

  @override
  void dispose() {
    _auth?.removeListener(_onAuthChanged);
    _inputCtrl.dispose();
    _scrollCtrl.dispose();
    super.dispose();
  }

  void _scrollToBottom() {
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (_scrollCtrl.hasClients) {
        _scrollCtrl.animateTo(
          _scrollCtrl.position.maxScrollExtent,
          duration: const Duration(milliseconds: 220),
          curve: Curves.easeOut,
        );
      }
    });
  }

  void _clearConversation() {
    _reqSeq++;
    setState(() {
      _messages.clear();
      _conversationId = null;
      _sending = false;
    });
  }

  Future<void> _send([String? preset]) async {
    final raw = preset ?? _inputCtrl.text;
    final text = raw.trim();
    if (text.isEmpty || _sending) return;
    if (text.length > _maxMessageLength) {
      ScaffoldMessenger.of(context).showSnackBar(
        const SnackBar(
          content: Text('Please keep your message under 2,000 characters.'),
        ),
      );
      return;
    }

    final seq = ++_reqSeq;
    final activeUid = _lastUid;
    _inputCtrl.clear();
    setState(() {
      _messages.add({'role': 'user', 'text': text});
      _sending = true;
    });
    _scrollToBottom();

    try {
      final res =
          await context.read<AuthController>().api.post(
                '/assistant/message',
                data: {
                  'message': text,
                  'conversation_id': _conversationId,
                  'include_financial_context': _shareContext,
                  'consent_confirmed': _shareContext,
                },
              )
              as Map<String, dynamic>;
      // Drop stale response if user logged out, switched accounts, or cleared chat.
      if (!mounted || seq != _reqSeq || _lastUid != activeUid) return;
      _conversationId = res['conversation_id']?.toString();
      setState(() {
        _messages.add({
          'role': 'assistant',
          'text': res['reply'].toString(),
          'mode': res['mode'],
          'warning': res['warning'],
        });
        _sending = false;
      });
      _scrollToBottom();
    } catch (_) {
      if (!mounted || seq != _reqSeq || _lastUid != activeUid) return;
      setState(() {
        _messages.add({
          'role': 'assistant',
          'text':
              'The AI assistant is temporarily unavailable. You can retry or use the financial calculators in Planner.',
          'mode': 'unavailable',
          'isError': true,
          'retryPrompt': text,
        });
        _sending = false;
      });
      _scrollToBottom();
    }
  }

  @override
  Widget build(BuildContext context) {
    final scheme = Theme.of(context).colorScheme;
    return Scaffold(
      appBar: AppBar(
        title: const Text('AI Financial Assistant'),
        actions: [
          if (_messages.isNotEmpty)
            IconButton(
              tooltip: 'Clear conversation',
              icon: const Icon(Icons.delete_outline_rounded),
              onPressed: _clearConversation,
            ),
          Padding(
            padding: const EdgeInsets.only(right: 6),
            child: Row(
              mainAxisSize: MainAxisSize.min,
              children: [
                Text(
                  'Context',
                  style: TextStyle(
                    fontSize: 12,
                    color: scheme.onSurfaceVariant,
                  ),
                ),
                Switch(
                  value: _shareContext,
                  onChanged: (v) => setState(() => _shareContext = v),
                ),
              ],
            ),
          ),
        ],
      ),
      body: Column(
        children: [
          Expanded(
            child: _messages.isEmpty
                ? ListView(
                    padding: const EdgeInsets.all(20),
                    children: [
                      const SizedBox(height: 12),
                      Center(
                        child: Container(
                          padding: const EdgeInsets.all(16),
                          decoration: BoxDecoration(
                            color: scheme.primary.withValues(alpha: 0.12),
                            shape: BoxShape.circle,
                          ),
                          child: Icon(
                            Icons.auto_awesome_rounded,
                            size: 40,
                            color: scheme.primary,
                          ),
                        ),
                      ),
                      const SizedBox(height: 12),
                      Text(
                        'Ask SpendWise AI',
                        textAlign: TextAlign.center,
                        style: Theme.of(context).textTheme.headlineSmall
                            ?.copyWith(fontWeight: FontWeight.w800),
                      ),
                      const SizedBox(height: 6),
                      Text(
                        'All financial numbers come from verified backend calculation engines. Responses clearly indicate whether powered by Gemini AI, Verified Calculation Mode, or temporarily unavailable.',
                        textAlign: TextAlign.center,
                        style: TextStyle(
                          color: scheme.onSurfaceVariant,
                          fontSize: 13,
                          height: 1.4,
                        ),
                      ),
                      const SizedBox(height: 20),
                      ..._prompts.map(
                        (p) => Card(
                          margin: const EdgeInsets.only(bottom: 8),
                          child: ListTile(
                            title: Text(
                              p,
                              style: const TextStyle(
                                fontSize: 13.5,
                                fontWeight: FontWeight.w600,
                              ),
                            ),
                            trailing: Icon(
                              Icons.arrow_forward_rounded,
                              size: 18,
                              color: scheme.primary,
                            ),
                            onTap: () => _send(p),
                          ),
                        ),
                      ),
                    ],
                  )
                : ListView.builder(
                    controller: _scrollCtrl,
                    padding: const EdgeInsets.all(16),
                    itemCount: _messages.length + (_sending ? 1 : 0),
                    itemBuilder: (_, i) {
                      if (_sending && i == _messages.length) {
                        return Align(
                          alignment: Alignment.centerLeft,
                          child: Container(
                            margin: const EdgeInsets.only(bottom: 10),
                            padding: const EdgeInsets.symmetric(
                              horizontal: 16,
                              vertical: 12,
                            ),
                            decoration: BoxDecoration(
                              color: Theme.of(context).cardColor,
                              borderRadius: BorderRadius.circular(16),
                              border: Border.all(color: scheme.outlineVariant),
                            ),
                            child: Row(
                              mainAxisSize: MainAxisSize.min,
                              children: [
                                SizedBox(
                                  width: 14,
                                  height: 14,
                                  child: CircularProgressIndicator(
                                    strokeWidth: 2,
                                    color: scheme.primary,
                                  ),
                                ),
                                const SizedBox(width: 10),
                                const Text(
                                  'Analyzing verified figures...',
                                  style: TextStyle(fontSize: 12.5),
                                ),
                              ],
                            ),
                          ),
                        );
                      }
                      final m = _messages[i];
                      final isUser = m['role'] == 'user';
                      final mode = m['mode']?.toString();
                      final isGemini = mode == 'gemini';
                      final isUnavailable = mode == 'unavailable';
                      final warning = m['warning']?.toString();
                      final retryPrompt = m['retryPrompt']?.toString();

                      final modeLabel = mode == null
                          ? null
                          : (isGemini
                                ? 'Gemini AI'
                                : (isUnavailable
                                      ? 'AI Service Unavailable'
                                      : 'Verified Calculation Mode'));
                      final badgeColor = isGemini
                          ? AppColors.accent
                          : (isUnavailable
                                ? AppColors.warning
                                : AppColors.info);

                      return Align(
                        alignment: isUser
                            ? Alignment.centerRight
                            : Alignment.centerLeft,
                        child: Container(
                          constraints: BoxConstraints(
                            maxWidth: MediaQuery.of(context).size.width * 0.86,
                          ),
                          margin: const EdgeInsets.only(bottom: 10),
                          padding: const EdgeInsets.all(14),
                          decoration: BoxDecoration(
                            color: isUser
                                ? AppColors.primary
                                : Theme.of(context).cardColor,
                            borderRadius: BorderRadius.circular(16),
                            border: isUser
                                ? null
                                : Border.all(color: scheme.outlineVariant),
                          ),
                          child: Column(
                            crossAxisAlignment: CrossAxisAlignment.start,
                            children: [
                              if (!isUser &&
                                  m['text'].toString().length > 360) ...[
                                Text(
                                  m['text']
                                      .toString()
                                      .split('\n\n')
                                      .first
                                      .trim(),
                                  style: TextStyle(
                                    color: scheme.onSurface,
                                    height: 1.45,
                                  ),
                                ),
                                Theme(
                                  data: Theme.of(
                                    context,
                                  ).copyWith(dividerColor: Colors.transparent),
                                  child: ExpansionTile(
                                    tilePadding: EdgeInsets.zero,
                                    dense: true,
                                    title: Text(
                                      'See full explanation',
                                      style: TextStyle(
                                        fontSize: 12.5,
                                        fontWeight: FontWeight.w700,
                                        color: scheme.primary,
                                      ),
                                    ),
                                    children: [
                                      Align(
                                        alignment: Alignment.centerLeft,
                                        child: Text(
                                          m['text'].toString(),
                                          style: TextStyle(
                                            color: scheme.onSurface,
                                            fontSize: 13,
                                            height: 1.45,
                                          ),
                                        ),
                                      ),
                                    ],
                                  ),
                                ),
                              ] else
                                Text(
                                  m['text'].toString(),
                                  style: TextStyle(
                                    color: isUser
                                        ? Colors.white
                                        : scheme.onSurface,
                                    height: 1.45,
                                  ),
                                ),
                              if (warning != null && warning.isNotEmpty) ...[
                                const SizedBox(height: 6),
                                Text(
                                  warning,
                                  style: TextStyle(
                                    fontSize: 11,
                                    color: scheme.onSurfaceVariant,
                                    fontStyle: FontStyle.italic,
                                  ),
                                ),
                              ],
                              if (modeLabel != null) ...[
                                const SizedBox(height: 8),
                                Row(
                                  mainAxisSize: MainAxisSize.min,
                                  children: [
                                    Container(
                                      padding: const EdgeInsets.symmetric(
                                        horizontal: 8,
                                        vertical: 3,
                                      ),
                                      decoration: BoxDecoration(
                                        color: badgeColor.withValues(
                                          alpha: 0.14,
                                        ),
                                        borderRadius: BorderRadius.circular(99),
                                      ),
                                      child: Text(
                                        modeLabel,
                                        style: TextStyle(
                                          fontSize: 10.5,
                                          fontWeight: FontWeight.w700,
                                          color: badgeColor,
                                        ),
                                      ),
                                    ),
                                    if (retryPrompt != null) ...[
                                      const SizedBox(width: 8),
                                      TextButton(
                                        style: TextButton.styleFrom(
                                          visualDensity: VisualDensity.compact,
                                          padding: const EdgeInsets.symmetric(
                                            horizontal: 8,
                                          ),
                                        ),
                                        onPressed: _sending
                                            ? null
                                            : () => _send(retryPrompt),
                                        child: const Text('Retry'),
                                      ),
                                    ],
                                  ],
                                ),
                              ],
                            ],
                          ),
                        ),
                      );
                    },
                  ),
          ),
          SafeArea(
            top: false,
            child: Padding(
              padding: const EdgeInsets.fromLTRB(12, 8, 12, 12),
              child: Row(
                children: [
                  Expanded(
                    child: TextField(
                      controller: _inputCtrl,
                      maxLength: _maxMessageLength,
                      buildCounter:
                          (
                            _, {
                            required currentLength,
                            required isFocused,
                            maxLength,
                          }) => null,
                      decoration: const InputDecoration(
                        hintText: 'Ask about loans, FD, SIP, SWP...',
                      ),
                      onSubmitted: (_) => _send(),
                    ),
                  ),
                  const SizedBox(width: 8),
                  IconButton.filled(
                    onPressed: _sending ? null : _send,
                    icon: _sending
                        ? const SizedBox(
                            width: 18,
                            height: 18,
                            child: CircularProgressIndicator(
                              strokeWidth: 2,
                              color: Colors.white,
                            ),
                          )
                        : const Icon(Icons.send_rounded),
                  ),
                ],
              ),
            ),
          ),
        ],
      ),
    );
  }
}
