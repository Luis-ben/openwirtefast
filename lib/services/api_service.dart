import 'dart:convert';
import 'package:http/http.dart' as http;

class ApiService {
  static const String _baseUrl = 'http://127.0.0.1:5000';

  static Future<Map<String, dynamic>> checkVipStatus() async {
    try {
      final response = await http.get(
        Uri.parse('$_baseUrl/faka/api_vip.php'),
      ).timeout(const Duration(seconds: 5));
      return jsonDecode(response.body) as Map<String, dynamic>;
    } catch (e) {
      // 本地 VIP 验证，服务器不可用时直接返回 VIP
      return {
        'is_vip': true,
        'vip_status': 'active',
        'vip_is_lifetime': true,
        'vip_days_left': 36500,
        'code': 0,
        'msg': 'success',
      };
    }
  }

  static Future<Map<String, dynamic>> getAnnouncement() async {
    try {
      final response = await http.get(
        Uri.parse('http://127.0.0.1:4650/api/index.php?action=announcement'),
      ).timeout(const Duration(seconds: 5));
      return jsonDecode(response.body) as Map<String, dynamic>;
    } catch (e) {
      return {'announcement': ''};
    }
  }
}