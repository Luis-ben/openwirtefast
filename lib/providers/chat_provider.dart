import 'dart:convert';
import 'package:flutter/foundation.dart';
import 'package:shared_preferences/shared_preferences.dart';
import '../models/message.dart';

class ChatProvider extends ChangeNotifier {
  List<ChatMessage> _messages = [];
  bool _isLoading = false;
  String _currentModel = 'gpt-4';

  List<ChatMessage> get messages => _messages;
  bool get isLoading => _isLoading;
  String get currentModel => _currentModel;

  Future<void> init() async {
    final prefs = await SharedPreferences.getInstance();
    final stored = prefs.getString('flutter.chat_history');
    if (stored != null) {
      final list = jsonDecode(stored) as List;
      _messages = list.map((e) => ChatMessage.fromJson(e)).toList();
    }
    notifyListeners();
  }

  Future<void> sendMessage(String content) async {
    _messages.add(ChatMessage(role: 'user', content: content));
    _isLoading = true;
    notifyListeners();

    try {
      // AI 响应（接入自定义 API）
      final response = await _callAI(content);
      _messages.add(ChatMessage(role: 'assistant', content: response));
    } catch (e) {
      _messages.add(ChatMessage(role: 'assistant', content: '错误: $e'));
    }

    _isLoading = false;
    notifyListeners();
    _save();
  }

  Future<String> _callAI(String prompt) async {
    // 替换为你的 API 调用
    await Future.delayed(const Duration(seconds: 1));
    return '这是 AI 对 "$prompt" 的回复。';
  }

  Future<void> _save() async {
    final prefs = await SharedPreferences.getInstance();
    final data = _messages.map((e) => e.toJson()).toList();
    await prefs.setString('flutter.chat_history', jsonEncode(data));
  }

  void clearMessages() {
    _messages.clear();
    notifyListeners();
    _save();
  }
}