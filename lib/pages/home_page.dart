import 'package:flutter/material.dart';
import 'package:provider/provider.dart';
import '../providers/vip_provider.dart';

class HomePage extends StatelessWidget {
  const HomePage({super.key});

  @override
  Widget build(BuildContext context) {
    final vip = context.watch<VipProvider>();
    return Scaffold(
      appBar: AppBar(
        title: const Text('OpenWrite'),
        actions: [
          if (vip.isVip)
            Chip(
              avatar: const Icon(Icons.verified, size: 18, color: Colors.amber),
              label: Text('VIP ${vip.vipIsLifetime ? "终身" : "${vip.vipDaysLeft}天"}'),
              visualDensity: VisualDensity.compact,
            )
          else
            FilledButton.tonalIcon(
              onPressed: () => _showVipDialog(context),
              icon: const Icon(Icons.diamond, size: 18),
              label: const Text('开通VIP'),
            ),
          const SizedBox(width: 8),
        ],
      ),
      body: ListView(
        padding: const EdgeInsets.all(16),
        children: [
          _buildFeatureCard(
            context,
            icon: Icons.chat,
            title: 'AI 对话',
            subtitle: '与 AI 进行智能对话',
            onTap: () => _navigateTo(context, 1),
          ),
          _buildFeatureCard(
            context,
            icon: Icons.auto_stories,
            title: '小说创作',
            subtitle: 'AI 辅助小说写作',
            needVip: true,
            vip: vip.isVip,
          ),
          _buildFeatureCard(
            context,
            icon: Icons.psychology,
            title: '技能系统',
            subtitle: '自定义 AI 技能',
            needVip: true,
            vip: vip.isVip,
          ),
          _buildFeatureCard(
            context,
            icon: Icons.sync,
            title: '云同步',
            subtitle: '多设备数据同步',
            needVip: true,
            vip: vip.isVip,
          ),
        ],
      ),
    );
  }

  Widget _buildFeatureCard(
    BuildContext context, {
    required IconData icon,
    required String title,
    required String subtitle,
    VoidCallback? onTap,
    bool needVip = false,
    bool vip = true,
  }) {
    final locked = needVip && !vip;
    return Card(
      child: ListTile(
        leading: Icon(locked ? Icons.lock : icon),
        title: Text(title),
        subtitle: Text(subtitle),
        trailing: locked
            ? Chip(
                label: const Text('VIP', style: TextStyle(fontSize: 12)),
                visualDensity: VisualDensity.compact,
              )
            : const Icon(Icons.chevron_right),
        enabled: !locked,
        onTap: locked ? () => _showVipDialog(context) : onTap,
      ),
    );
  }

  void _navigateTo(BuildContext context, int index) {
    final shell = context.findAncestorStateOfType<_ShellState>();
    shell?.switchTo(index);
  }

  void _showVipDialog(BuildContext context) {
    showDialog(
      context: context,
      builder: (ctx) => AlertDialog(
        title: const Row(
          children: [
            Icon(Icons.diamond, color: Colors.amber),
            SizedBox(width: 8),
            Text('开通 VIP'),
          ],
        ),
        content: const Text('所有 VIP 功能已默认解锁，无需额外付费。'),
        actions: [
          TextButton(onPressed: () => Navigator.pop(ctx), child: const Text('关闭')),
        ],
      ),
    );
  }
}

class _ShellState {} // Placeholder for shell navigation