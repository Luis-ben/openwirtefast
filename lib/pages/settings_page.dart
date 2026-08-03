import 'package:flutter/material.dart';
import 'package:provider/provider.dart';
import '../providers/settings_provider.dart';
import '../providers/vip_provider.dart';

class SettingsPage extends StatelessWidget {
  const SettingsPage({super.key});

  @override
  Widget build(BuildContext context) {
    final settings = context.watch<SettingsProvider>();
    final vip = context.watch<VipProvider>();

    return Scaffold(
      appBar: AppBar(title: const Text('设置')),
      body: ListView(
        padding: const EdgeInsets.all(16),
        children: [
          _buildSection(context, 'VIP 状态', [
            ListTile(
              leading: Icon(vip.isVip ? Icons.verified : Icons.lock, color: Colors.amber),
              title: Text(vip.isVip ? 'VIP 已激活' : '未开通 VIP'),
              subtitle: Text(vip.isVip
                  ? '终身会员 · 已解锁全部功能'
                  : '开通 VIP 以使用全部功能'),
              trailing: FilledButton.tonal(
                onPressed: () {},
                child: const Text(vip.isVip ? '已激活' : '开通'),
              ),
            ),
          ]),
          _buildSection(context, 'API 配置', [
            ListTile(
              title: const Text('API 地址'),
              subtitle: Text(settings.baseUrl),
              trailing: const Icon(Icons.chevron_right),
              onTap: () => _editSetting(context, 'API 地址', settings.baseUrl, (v) => settings.setBaseUrl(v)),
            ),
            ListTile(
              title: const Text('API Key'),
              subtitle: Text(settings.apiKey.isEmpty ? '未设置' : '${settings.apiKey.substring(0, 8)}...'),
              trailing: const Icon(Icons.chevron_right),
              onTap: () => _editSetting(context, 'API Key', settings.apiKey, (v) => settings.setApiKey(v)),
            ),
            ListTile(
              title: const Text('模型'),
              subtitle: Text(settings.model),
              trailing: const Icon(Icons.chevron_right),
              onTap: () => _editSetting(context, '模型', settings.model, (v) => settings.setModel(v)),
            ),
          ]),
          _buildSection(context, '生成参数', [
            ListTile(
              title: const Text('温度'),
              subtitle: Text('${settings.temperature}'),
              trailing: const Icon(Icons.chevron_right),
              onTap: () => _editTemperature(context, settings),
            ),
            ListTile(
              title: const Text('上下文限制'),
              subtitle: Text('${settings.contextLimit} tokens'),
            ),
            ListTile(
              title: const Text('保留输出 Token'),
              subtitle: Text('${settings.reservedOutputTokens} tokens'),
            ),
          ]),
          _buildSection(context, '关于', [
            const ListTile(
              leading: Icon(Icons.info_outline),
              title: Text('OpenWrite'),
              subtitle: Text('v1.3.2 Rebuild'),
            ),
            ListTile(
              leading: const Icon(Icons.fingerprint),
              title: const Text('设备 ID'),
              subtitle: Text(settings.deviceId.isNotEmpty ? settings.deviceId : '未生成'),
            ),
          ]),
        ],
      ),
    );
  }

  Widget _buildSection(BuildContext context, String title, List<Widget> children) {
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Padding(
          padding: const EdgeInsets.only(left: 16, top: 16, bottom: 8),
          child: Text(title, style: Theme.of(context).textTheme.titleSmall),
        ),
        Card(child: Column(children: children)),
      ],
    );
  }

  void _editSetting(BuildContext context, String label, String current, Function(String) onSave) {
    final controller = TextEditingController(text: current);
    showDialog(
      context: context,
      builder: (ctx) => AlertDialog(
        title: Text('编辑 $label'),
        content: TextField(
          controller: controller,
          decoration: InputDecoration(labelText: label),
        ),
        actions: [
          TextButton(onPressed: () => Navigator.pop(ctx), child: const Text('取消')),
          FilledButton(
            onPressed: () {
              onSave(controller.text);
              Navigator.pop(ctx);
            },
            child: const Text('保存'),
          ),
        ],
      ),
    );
  }

  void _editTemperature(BuildContext context, SettingsProvider settings) {
    showDialog(
      context: context,
      builder: (ctx) => AlertDialog(
        title: const Text('设置温度'),
        content: StatefulBuilder(
          builder: (ctx, setState) => Column(
            mainAxisSize: MainAxisSize.min,
            children: [
              Text('${settings.temperature.toStringAsFixed(1)}'),
              Slider(
                value: settings.temperature,
                min: 0.0,
                max: 2.0,
                divisions: 20,
                onChanged: (v) => setState(() => settings.setTemperature(v)),
              ),
            ],
          ),
        ),
        actions: [
          TextButton(onPressed: () => Navigator.pop(ctx), child: const Text('关闭')),
        ],
      ),
    );
  }
}