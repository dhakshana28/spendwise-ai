import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_markdown_plus/flutter_markdown_plus.dart';
import 'package:provider/provider.dart';
import '../../core/network/api_client.dart';
import '../../core/theme/app_theme.dart';
import '../../providers/app_providers.dart';
import '../../shared/widgets/common_widgets.dart';
import '../intelligent/intelligent_screens.dart';
import '../planner/planner_hub_screen.dart';
import '../planner/smart_purchase_planner_screen.dart';

class AiAssistantScreen extends StatefulWidget {
  const AiAssistantScreen({super.key, this.initialPrompt});

  final String? initialPrompt;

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
  String _sendingStatus = 'Connecting securely...';
  bool _initialPromptSent = false;
  int _reqSeq = 0;
  ApiCancelToken? _cancelToken;
  Timer? _stageTimer;

  static const int _maxMessageLength = 2000;

  static const _prompts = [
    'Hi',
    'What is SIP?',
    'What is the difference between FD and RD?',
    'What is my monthly surplus?',
    'How much can I safely spend?',
    'I have 10 lakh rupees. Can I buy a car using a loan?',
    'Explain retirement planning.',
    'Enaku SWP pathi simple ah sollu.',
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
    if (!_initialPromptSent &&
        widget.initialPrompt != null &&
        widget.initialPrompt!.trim().isNotEmpty) {
      _initialPromptSent = true;
      WidgetsBinding.instance.addPostFrameCallback((_) {
        if (mounted) _send(widget.initialPrompt);
      });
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
    _stageTimer?.cancel();
    _cancelToken?.cancel();
    _cancelToken = null;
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
    _stageTimer?.cancel();
    _cancelToken?.cancel();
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

  Future<void> _clearConversation() async {
    final ok = await confirmDestructiveAction(
      context,
      title: 'Clear Chat',
      message: 'Remove all messages from this conversation?',
      confirmLabel: 'Clear',
    );
    if (!ok || !mounted) return;
    _reqSeq++;
    _stageTimer?.cancel();
    _cancelToken?.cancel();
    _cancelToken = null;
    setState(() {
      _messages.clear();
      _conversationId = null;
      _sending = false;
    });
  }

  void _cancelActiveRequest() {
    final lastUserText = _messages.reversed
        .firstWhere(
          (m) => m['role'] == 'user',
          orElse: () => const <String, dynamic>{},
        )['text']
        ?.toString();
    _reqSeq++;
    _stageTimer?.cancel();
    _cancelToken?.cancel();
    _cancelToken = null;
    setState(() {
      _sending = false;
      if (lastUserText != null && lastUserText.isNotEmpty) {
        _messages.add({
          'role': 'assistant',
          'text': 'Request cancelled. You can retry anytime.',
          'mode': 'unavailable',
          'isError': true,
          'retryPrompt': lastUserText,
        });
      }
    });
    _scrollToBottom();
  }

  Widget? _suggestedDest(String label) {
    final low = label.toLowerCase();
    if (low.contains('smart purchase')) {
      return const SmartPurchasePlannerScreen();
    }
    if (low.contains('safe-to-spend')) return const SafeToSpendScreen();
    if (low.contains('budget')) return const BudgetPlannerScreen();
    if (low.contains('calendar')) return const FinancialCalendarScreen();
    if (low.contains('portfolio risk')) return const PortfolioRiskScreen();
    if (low.contains('investment')) return const InvestmentCalculatorsScreen();
    if (low.contains('loan planner') || low.contains('credit card')) {
      return const LoanPlannerScreen();
    }
    if (low.contains('goal') ||
        low.contains('retirement') ||
        low.contains('child')) {
      return const GoalsScreen();
    }
    return null;
  }

  void _openSuggestedPlanner(String label) {
    final dest = _suggestedDest(label);
    if (dest != null) {
      Navigator.push(context, MaterialPageRoute(builder: (_) => dest));
    }
  }

  String _friendlyError(Object e) {
    if (e is ApiException) {
      if (e.code == 'cancelled') {
        return 'Request cancelled. You can retry anytime.';
      }
      if (e.code == 'cold_start' || e.code == 'timeout') {
        return 'The cloud server is taking longer than expected to wake up. Please retry in a moment.';
      }
      if (e.code == 'auth_timeout') {
        return 'Secure sign-in check timed out. Check your internet connection and retry.';
      }
      if (e.code == 'network_error') {
        return 'Please check your internet connection and retry.';
      }
      if (e.code == 'auth_failed' || e.statusCode == 401) {
        return 'Your session has expired. Please sign in again.';
      }
      if (e.statusCode == 429) {
        return 'The AI service is currently busy. Please retry shortly.';
      }
      return 'AI responses are temporarily unavailable. You can still use the financial planners.';
    }
    return 'AI responses are temporarily unavailable. You can still use the financial planners.';
  }

  Future<void> _send([String? preset, bool isRetry = false]) async {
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
    final api = context.read<AuthController>().api;
    final token = ApiCancelToken();
    _stageTimer?.cancel();
    _cancelToken?.cancel();
    _cancelToken = token;

    if (!isRetry) {
      _inputCtrl.clear();
    }
    setState(() {
      if (isRetry &&
          _messages.isNotEmpty &&
          _messages.last['isError'] == true) {
        _messages.removeLast();
      } else {
        _messages.add({'role': 'user', 'text': text});
      }
      _sending = true;
      _sendingStatus = 'Connecting securely...';
    });
    _scrollToBottom();

    try {
      // Stage 1: Verify Firebase ID token readiness (bounded 10s).
      await api.ensureTokenReady();
      if (!mounted ||
          seq != _reqSeq ||
          _lastUid != activeUid ||
          token.isCancelled) {
        return;
      }

      // Stage 2: Ensure cloud backend is awake (deduplicated bounded /health check).
      setState(
        () => _sendingStatus = 'Connecting to the financial assistant...',
      );
      final ready = await api.ensureServerReady(
        cancelToken: token,
        onStage: (stage) {
          if (mounted &&
              seq == _reqSeq &&
              _lastUid == activeUid &&
              !token.isCancelled) {
            setState(() => _sendingStatus = stage);
          }
        },
      );
      if (!ready) {
        throw ApiException(
          code: 'cold_start',
          message: 'Server is still starting up.',
        );
      }
      if (!mounted ||
          seq != _reqSeq ||
          _lastUid != activeUid ||
          token.isCancelled) {
        return;
      }

      // Stage 3: Execute question analysis + backend calculation / Gemini call.
      setState(() => _sendingStatus = 'Analysing your question...');
      // Stage 4: Only show explanation stage if backend is genuinely still processing.
      _stageTimer = Timer(const Duration(milliseconds: 2800), () {
        if (mounted &&
            seq == _reqSeq &&
            _lastUid == activeUid &&
            !token.isCancelled &&
            _sending) {
          setState(
            () => _sendingStatus = 'Preparing your financial explanation...',
          );
        }
      });

      final res =
          await api.post(
                '/assistant/message',
                data: {
                  'message': text,
                  'conversation_id': _conversationId,
                  'include_financial_context': _shareContext,
                  'consent_confirmed': _shareContext,
                },
                cancelToken: token,
                timeout: const Duration(seconds: 34),
              )
              as Map<String, dynamic>;
      _stageTimer?.cancel();
      // Drop stale response if user logged out, switched accounts, cancelled, or cleared chat.
      if (!mounted ||
          seq != _reqSeq ||
          _lastUid != activeUid ||
          token.isCancelled) {
        return;
      }
      _conversationId = res['conversation_id']?.toString();
      setState(() {
        _messages.add({
          'role': 'assistant',
          'text': res['reply'].toString(),
          'mode': res['mode'],
          'warning': res['warning'],
          'suggested_screen': res['suggested_screen'],
          'follow_up_prompts': (res['follow_up_prompts'] as List?)
              ?.map((e) => e.toString())
              .toList(),
          'retryPrompt': res['mode'] == 'deterministic_fallback' ? text : null,
        });
      });
      _scrollToBottom();
    } catch (e) {
      _stageTimer?.cancel();
      if (!mounted || seq != _reqSeq || _lastUid != activeUid) return;
      if (e is ApiException && e.code == 'cancelled') return;
      setState(() {
        _messages.add({
          'role': 'assistant',
          'text': _friendlyError(e),
          'mode': 'unavailable',
          'isError': true,
          'retryPrompt': text,
        });
      });
      _scrollToBottom();
    } finally {
      _stageTimer?.cancel();
      if (identical(_cancelToken, token)) _cancelToken = null;
      if (mounted && seq == _reqSeq && _lastUid == activeUid) {
        setState(() => _sending = false);
      }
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
                                Flexible(
                                  child: Text(
                                    _sendingStatus,
                                    style: const TextStyle(fontSize: 12.5),
                                  ),
                                ),
                                const SizedBox(width: 8),
                                Semantics(
                                  button: true,
                                  label: 'Cancel AI request',
                                  child: TextButton(
                                    style: TextButton.styleFrom(
                                      visualDensity: VisualDensity.compact,
                                      padding: const EdgeInsets.symmetric(
                                        horizontal: 8,
                                      ),
                                      minimumSize: const Size(48, 36),
                                    ),
                                    onPressed: _cancelActiveRequest,
                                    child: const Text('Cancel'),
                                  ),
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
                                      : 'Calculation Mode'));
                      final badgeColor = isGemini
                          ? AppColors.accent
                          : (isUnavailable
                                ? AppColors.warning
                                : AppColors.info);
                      final followUps =
                          (m['follow_up_prompts'] as List<String>?) ?? const [];

                      final mdStyle =
                          MarkdownStyleSheet.fromTheme(
                            Theme.of(context),
                          ).copyWith(
                            p: TextStyle(
                              color: scheme.onSurface,
                              fontSize: 14,
                              height: 1.48,
                            ),
                            strong: TextStyle(
                              color: scheme.onSurface,
                              fontWeight: FontWeight.w800,
                            ),
                            h1: TextStyle(
                              color: scheme.onSurface,
                              fontSize: 17,
                              fontWeight: FontWeight.w800,
                              height: 1.35,
                            ),
                            h2: TextStyle(
                              color: scheme.onSurface,
                              fontSize: 15.5,
                              fontWeight: FontWeight.w800,
                              height: 1.35,
                            ),
                            h3: TextStyle(
                              color: scheme.primary,
                              fontSize: 14.5,
                              fontWeight: FontWeight.w800,
                              height: 1.35,
                            ),
                            listBullet: TextStyle(
                              color: scheme.primary,
                              fontSize: 14,
                              fontWeight: FontWeight.w700,
                            ),
                            tableBorder: TableBorder.all(
                              color: scheme.outlineVariant,
                              width: 0.8,
                            ),
                            tableCellsPadding: const EdgeInsets.symmetric(
                              horizontal: 8,
                              vertical: 6,
                            ),
                            tableHead: TextStyle(
                              color: scheme.onSurface,
                              fontWeight: FontWeight.w700,
                              fontSize: 12.5,
                            ),
                            tableBody: TextStyle(
                              color: scheme.onSurface,
                              fontSize: 12.5,
                            ),
                          );

                      return Align(
                        alignment: isUser
                            ? Alignment.centerRight
                            : Alignment.centerLeft,
                        child: Container(
                          constraints: BoxConstraints(
                            maxWidth: MediaQuery.of(context).size.width * 0.88,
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
                              if (isUser)
                                Text(
                                  m['text'].toString(),
                                  style: const TextStyle(
                                    color: Colors.white,
                                    fontSize: 14,
                                    height: 1.45,
                                  ),
                                )
                              else
                                MarkdownBody(
                                  data: m['text'].toString(),
                                  selectable: true,
                                  shrinkWrap: true,
                                  styleSheet: mdStyle,
                                  // Sanitise unsafe external links & embedded content strictly.
                                  onTapLink: (_, href, _) {
                                    if (href != null &&
                                        href.startsWith('https://')) {
                                      ScaffoldMessenger.of(
                                        context,
                                      ).showSnackBar(
                                        const SnackBar(
                                          content: Text(
                                            'External links are disabled for your safety.',
                                          ),
                                          duration: Duration(seconds: 2),
                                        ),
                                      );
                                    }
                                  },
                                ),
                              if (warning != null && warning.isNotEmpty) ...[
                                const SizedBox(height: 8),
                                Text(
                                  warning,
                                  style: TextStyle(
                                    fontSize: 11.5,
                                    color: scheme.onSurfaceVariant,
                                    fontStyle: FontStyle.italic,
                                  ),
                                ),
                              ],
                              if (modeLabel != null) ...[
                                const SizedBox(height: 8),
                                Wrap(
                                  spacing: 6,
                                  runSpacing: 4,
                                  crossAxisAlignment: WrapCrossAlignment.center,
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
                                    IconButton(
                                      tooltip: 'Copy response',
                                      visualDensity: VisualDensity.compact,
                                      constraints: const BoxConstraints(
                                        minWidth: 30,
                                        minHeight: 30,
                                      ),
                                      padding: EdgeInsets.zero,
                                      icon: const Icon(
                                        Icons.copy_rounded,
                                        size: 15,
                                      ),
                                      onPressed: () {
                                        Clipboard.setData(
                                          ClipboardData(
                                            text: m['text'].toString(),
                                          ),
                                        );
                                        ScaffoldMessenger.of(
                                          context,
                                        ).showSnackBar(
                                          const SnackBar(
                                            content: Text('Response copied.'),
                                            duration: Duration(seconds: 1),
                                          ),
                                        );
                                      },
                                    ),
                                    if (m['suggested_screen'] != null &&
                                        _suggestedDest(
                                              m['suggested_screen'].toString(),
                                            ) !=
                                            null)
                                      ActionChip(
                                        visualDensity: VisualDensity.compact,
                                        label: Text(
                                          'Open ${m['suggested_screen'].toString().split('→').last.trim()}',
                                          style: const TextStyle(fontSize: 11),
                                        ),
                                        onPressed: () => _openSuggestedPlanner(
                                          m['suggested_screen'].toString(),
                                        ),
                                      ),
                                    if (retryPrompt != null)
                                      TextButton(
                                        style: TextButton.styleFrom(
                                          visualDensity: VisualDensity.compact,
                                          padding: const EdgeInsets.symmetric(
                                            horizontal: 8,
                                          ),
                                        ),
                                        onPressed: _sending
                                            ? null
                                            : () => _send(retryPrompt, true),
                                        child: const Text('Retry'),
                                      ),
                                  ],
                                ),
                              ],
                              if (!isUser &&
                                  followUps.isNotEmpty &&
                                  i == _messages.length - 1 &&
                                  !_sending) ...[
                                const SizedBox(height: 10),
                                Wrap(
                                  spacing: 6,
                                  runSpacing: 6,
                                  children: followUps
                                      .take(3)
                                      .map(
                                        (fp) => ActionChip(
                                          visualDensity: VisualDensity.compact,
                                          label: Text(
                                            fp,
                                            style: const TextStyle(
                                              fontSize: 11.5,
                                            ),
                                          ),
                                          onPressed: () => _send(fp),
                                        ),
                                      )
                                      .toList(),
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
                  Semantics(
                    button: true,
                    label: _sending ? 'Stop AI request' : 'Send message',
                    child: IconButton.filled(
                      style: IconButton.styleFrom(
                        minimumSize: const Size(48, 48),
                      ),
                      onPressed: _sending ? _cancelActiveRequest : _send,
                      icon: _sending
                          ? const Icon(Icons.stop_rounded)
                          : const Icon(Icons.send_rounded),
                    ),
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
