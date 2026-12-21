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
  final _messages = <Map<String, dynamic>>[];
  String? _conversationId;
  bool _shareContext = true;
  bool _sending = false;

  static const _prompts = [
    'Can I afford a ₹10 lakh car?',
    'How long will my emergency savings last?',
    'How much down payment can I allocate safely?',
    'Should I compare loan prepayment with SIP investment?',
  ];

  @override
  void dispose() {
    _inputCtrl.dispose();
    super.dispose();
  }

  Future<void> _send([String? preset]) async {
    final text = (preset ?? _inputCtrl.text).trim();
    if (text.isEmpty || _sending) return;
    _inputCtrl.clear();
    setState(() {
      _messages.add({'role': 'user', 'text': text});
      _sending = true;
    });
    try {
      final res = await context.read<AuthController>().api.post('/assistant/message', data: {
        'message': text,
        'conversation_id': _conversationId,
        'include_financial_context': _shareContext,
        'consent_confirmed': _shareContext,
      }) as Map<String, dynamic>;
      _conversationId = res['conversation_id']?.toString();
      if (mounted) {
        setState(() {
          _messages.add({
            'role': 'assistant',
            'text': res['reply'].toString(),
            'mode': res['mode'],
            'warning': res['warning'],
          });
          _sending = false;
        });
      }
    } catch (e) {
      if (mounted) {
        setState(() {
          _messages.add({'role': 'assistant', 'text': 'Error: $e', 'isError': true});
          _sending = false;
        });
      }
    }
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(
        title: const Text('AI Financial Assistant'),
        actions: [
          Row(
            children: [
              const Text('Use My Data', style: TextStyle(fontSize: 12)),
              Switch(value: _shareContext, onChanged: (v) => setState(() => _shareContext = v)),
            ],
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
                      const SizedBox(height: 16),
                      const Icon(Icons.auto_awesome_rounded, size: 48, color: AppColors.primary),
                      const SizedBox(height: 12),
                      Text(
                        'Ask SpendWise AI',
                        textAlign: TextAlign.center,
                        style: Theme.of(context).textTheme.headlineSmall?.copyWith(fontWeight: FontWeight.w800),
                      ),
                      const SizedBox(height: 6),
                      const Text(
                        'All financial numbers come from verified backend calculation engines. When Gemini API is unconfigured, a deterministic calculation summary is returned.',
                        textAlign: TextAlign.center,
                        style: TextStyle(color: AppColors.mutedLight, fontSize: 13),
                      ),
                      const SizedBox(height: 20),
                      ..._prompts.map((p) => Card(
                            margin: const EdgeInsets.only(bottom: 8),
                            child: ListTile(
                              title: Text(p, style: const TextStyle(fontSize: 13.5, fontWeight: FontWeight.w600)),
                              trailing: const Icon(Icons.send_rounded, size: 18, color: AppColors.primary),
                              onTap: () => _send(p),
                            ),
                          )),
                    ],
                  )
                : ListView.builder(
                    padding: const EdgeInsets.all(16),
                    itemCount: _messages.length,
                    itemBuilder: (_, i) {
                      final m = _messages[i];
                      final isUser = m['role'] == 'user';
                      return Align(
                        alignment: isUser ? Alignment.centerRight : Alignment.centerLeft,
                        child: Container(
                          constraints: BoxConstraints(maxWidth: MediaQuery.of(context).size.width * 0.84),
                          margin: const EdgeInsets.only(bottom: 10),
                          padding: const EdgeInsets.all(14),
                          decoration: BoxDecoration(
                            color: isUser ? AppColors.primary : Theme.of(context).cardColor,
                            borderRadius: BorderRadius.circular(16),
                            border: isUser ? null : Border.all(color: AppColors.borderLight),
                          ),
                          child: Column(
                            crossAxisAlignment: CrossAxisAlignment.start,
                            children: [
                              Text(
                                m['text'].toString(),
                                style: TextStyle(color: isUser ? Colors.white : null, height: 1.4),
                              ),
                              if (m['mode'] != null) ...[
                                const SizedBox(height: 6),
                                Text(
                                  'Mode: ${m['mode']}',
                                  style: const TextStyle(fontSize: 10.5, color: AppColors.mutedLight),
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
                      decoration: const InputDecoration(hintText: 'Ask about loans, FD, SIP, SWP...'),
                      onSubmitted: (_) => _send(),
                    ),
                  ),
                  const SizedBox(width: 8),
                  IconButton.filled(
                    onPressed: _sending ? null : _send,
                    icon: _sending
                        ? const SizedBox(width: 18, height: 18, child: CircularProgressIndicator(strokeWidth: 2, color: Colors.white))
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
