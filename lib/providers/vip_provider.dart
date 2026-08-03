import 'package:flutter/foundation.dart';
import 'package:shared_preferences/shared_preferences.dart';

class VipProvider extends ChangeNotifier {
  bool _isVip = true;
  String _vipStatus = 'active';
  bool _vipIsLifetime = true;
  int _vipDaysLeft = 36500;
  String _vipExpireTime = '2099-12-31';
  bool _isContributor = true;

  bool get isVip => _isVip;
  String get vipStatus => _vipStatus;
  bool get vipIsLifetime => _vipIsLifetime;
  int get vipDaysLeft => _vipDaysLeft;
  String get vipExpireTime => _vipExpireTime;
  bool get isContributor => _isContributor;

  Future<void> init() async {
    final prefs = await SharedPreferences.getInstance();
    _isVip = prefs.getBool('flutter.is_vip') ?? true;
    _vipStatus = prefs.getString('flutter.vip_status') ?? 'active';
    _vipIsLifetime = prefs.getBool('flutter.vip_is_lifetime') ?? true;
    _vipDaysLeft = prefs.getInt('flutter.vip_days_left') ?? 36500;
    _vipExpireTime = prefs.getString('flutter.vip_expire_time') ?? '2099-12-31';
    _isContributor = prefs.getBool('flutter.is_contributor') ?? true;
    notifyListeners();
  }

  Future<void> checkVipStatus() async {
    // VIP 验证已绕过，始终返回激活状态
    // 可以通过本地服务器验证，也可以直接返回 true
    _isVip = true;
    _vipStatus = 'active';
    _vipDaysLeft = 36500;
    notifyListeners();
  }
}