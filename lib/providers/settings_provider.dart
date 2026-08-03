import 'package:flutter/material.dart';
import 'package:shared_preferences/shared_preferences.dart';

class SettingsProvider extends ChangeNotifier {
  ThemeMode _themeMode = ThemeMode.system;
  String _apiKey = '';
  String _baseUrl = 'https://api.openai.com/v1';
  String _model = 'gpt-4';
  double _temperature = 0.7;
  int _contextLimit = 200000;
  int _reservedOutputTokens = 16000;
  bool _isConnected = false;
  String _deviceId = '';

  ThemeMode get themeMode => _themeMode;
  String get apiKey => _apiKey;
  String get baseUrl => _baseUrl;
  String get model => _model;
  double get temperature => _temperature;
  int get contextLimit => _contextLimit;
  int get reservedOutputTokens => _reservedOutputTokens;
  bool get isConnected => _isConnected;
  String get deviceId => _deviceId;

  Future<void> init() async {
    final prefs = await SharedPreferences.getInstance();
    _apiKey = prefs.getString('flutter.api_key') ?? '';
    _baseUrl = prefs.getString('flutter.llm_base_url') ?? 'https://api.openai.com/v1';
    _model = prefs.getString('flutter.model') ?? 'gpt-4';
    _temperature = prefs.getDouble('flutter.temperature') ?? 0.7;
    _contextLimit = prefs.getInt('flutter.context_limit') ?? 200000;
    _reservedOutputTokens = prefs.getInt('flutter.reserved_output_tokens') ?? 16000;
    _isConnected = prefs.getBool('flutter.is_connected') ?? false;
    _deviceId = prefs.getString('flutter.device_id') ?? '';
    notifyListeners();
  }

  Future<void> setApiKey(String key) async {
    _apiKey = key;
    final prefs = await SharedPreferences.getInstance();
    await prefs.setString('flutter.api_key', key);
    notifyListeners();
  }

  Future<void> setBaseUrl(String url) async {
    _baseUrl = url;
    final prefs = await SharedPreferences.getInstance();
    await prefs.setString('flutter.llm_base_url', url);
    notifyListeners();
  }

  Future<void> setModel(String model) async {
    _model = model;
    final prefs = await SharedPreferences.getInstance();
    await prefs.setString('flutter.model', model);
    notifyListeners();
  }

  Future<void> setTemperature(double t) async {
    _temperature = t;
    final prefs = await SharedPreferences.getInstance();
    await prefs.setDouble('flutter.temperature', t);
    notifyListeners();
  }

  Future<void> setThemeMode(ThemeMode mode) async {
    _themeMode = mode;
    notifyListeners();
  }
}