from typing import Any, Dict, List, Optional


PRESETS: List[Dict[str, Any]] = [
    {
        "id": "male_urban_power",
        "name": "男频都市异能爽文",
        "genre": "都市异能",
        "audience": "男频爽文读者",
        "tone": "直接、强目标、快反馈，中短句推进，动作和对话占比较高。",
        "selling_points": ["重生/觉醒", "隐藏能力", "阶段打脸", "资源争夺", "身份揭露"],
        "opening_hooks": ["开局遭遇压迫或失败回档", "主角掌握别人不知道的信息差", "前三章完成第一次小兑现"],
        "reader_rewards": ["快速成长", "反击压迫者", "获得稀缺资源", "揭开更大势力"],
        "story_structure": {
            "major_arc": "每15-25章一个大故事，目标从自保、立足、扩张到反攻。",
            "small_story": "每3-6章一个小故事：立目标、遇阻碍、反转、兑现、抛新钩子。",
            "chapter": "每章包含明确行动目标、外部阻力、信息增量和章末推进点。",
        },
        "requirements": "主角目标清晰，开篇压力强，爽点要有因果铺垫。避免只靠旁白解释能力，尽量用事件展示成长和压迫反击。",
        "taboo": "避免无成本碾压、连续水日常、反派降智、过度贴近已有作品设定或桥段。",
        "style_prompt": "文风清晰利落，节奏快但保留必要情绪铺垫；冲突用行动、对话和信息差推进。",
    },
    {
        "id": "suspense_mystery",
        "name": "悬疑探案反转流",
        "genre": "悬疑探案",
        "audience": "喜欢谜题、反转和人物秘密的读者",
        "tone": "克制、紧张、线索密集，场景细节服务推理和悬念。",
        "selling_points": ["连续谜案", "身份秘密", "线索回收", "局中局", "反转真相"],
        "opening_hooks": ["开篇出现异常事件或不可能现场", "主角被迫介入且有私人牵连", "第一案背后露出长线组织"],
        "reader_rewards": ["线索拼合", "反转解释", "人物秘密揭露", "伏笔回收"],
        "story_structure": {
            "major_arc": "每12-20章一个案件或组织阶段，结尾揭开更大阴影。",
            "small_story": "每3-5章推进一组线索：发现、误导、突破、代价。",
            "chapter": "每章至少新增一个线索、一个疑点或一次关系压力。",
        },
        "requirements": "线索必须可追踪，反转要提前埋证据。人物动机要自洽，案件真相要服务主线主题。",
        "taboo": "避免结尾机械反转、关键证据凭空出现、主角靠作者视角破案、悬念长期不兑现。",
        "style_prompt": "文风压迫感强，描写重细节和异常感，对话要有试探与隐瞒。",
    },
    {
        "id": "xianxia_progression",
        "name": "仙侠升级长线",
        "genre": "仙侠修真",
        "audience": "喜欢修炼体系、宗门竞争和长线成长的读者",
        "tone": "古意适中、世界观清楚，升级反馈和规则边界明确。",
        "selling_points": ["修炼体系", "宗门/秘境", "资源争夺", "师承因果", "境界突破"],
        "opening_hooks": ["主角处于低位但拥有特殊机缘", "旧规则压迫与新机缘冲突", "第一次突破带来更大危险"],
        "reader_rewards": ["境界突破", "法宝功法", "秘境收获", "师门认可", "强敌伏线"],
        "story_structure": {
            "major_arc": "每20-30章一个修炼阶段或地图阶段，目标是突破、夺资源或解因果。",
            "small_story": "每4-8章一个任务/秘境/比试小故事，必须有阶段收获。",
            "chapter": "每章推进修炼、关系、资源或敌对压力之一。",
        },
        "requirements": "先定义灵力、境界、代价和禁忌；升级必须有资源、风险和选择，不能只堆名词。",
        "taboo": "避免体系失控、境界通胀、法宝随手捡、地图切换无因果。",
        "style_prompt": "文风稳健，有画面感但不堆辞藻；战斗强调规则、代价和转折。",
    },
    {
        "id": "female_modern_identity",
        "name": "现言身份事业线",
        "genre": "现代言情",
        "audience": "喜欢情感拉扯、身份揭露和事业成长的读者",
        "tone": "情绪细腻、节奏明快，关系张力和事业反馈并重。",
        "selling_points": ["退婚/误会", "隐藏身份", "事业逆袭", "情感拉扯", "家庭压力"],
        "opening_hooks": ["关系破裂或重要误会开局", "女主主动做出选择", "隐藏身份或能力带来第一波反击"],
        "reader_rewards": ["情绪释放", "事业证明", "身份揭露", "关系推进", "误会回收"],
        "story_structure": {
            "major_arc": "每12-20章一个事业或关系阶段，阶段结尾完成一次情绪兑现。",
            "small_story": "每3-6章一个事件：冲突、误会、选择、反击或关系升温。",
            "chapter": "每章必须有关系压力、事业动作或人物选择。",
        },
        "requirements": "女主选择要主动，情感关系要有边界和动机；事业线不能只是装饰。",
        "taboo": "避免雌竞单薄、男主无条件兜底、误会拖太久、身份打脸重复使用。",
        "style_prompt": "文风干净有情绪，心理描写和对话拉扯要服务人物选择。",
    },
    {
        "id": "light_fantasy_adventure",
        "name": "轻奇幻冒险群像",
        "genre": "奇幻冒险",
        "audience": "喜欢队伍成长、探索和轻松幽默的读者",
        "tone": "明快、有趣、冒险感强，群像对话有辨识度。",
        "selling_points": ["队伍组建", "未知地图", "奇物规则", "轻松吐槽", "伙伴羁绊"],
        "opening_hooks": ["主角捡到奇物或接到异常委托", "小队成员带着各自秘密登场", "第一次探索暴露世界规则"],
        "reader_rewards": ["地图探索", "奇物发现", "伙伴配合", "小反转", "秘密揭露"],
        "story_structure": {
            "major_arc": "每15-25章一个地图或委托大故事，结尾改变队伍关系或世界认知。",
            "small_story": "每3-7章一个任务节点：进入、发现、危机、配合、奖励。",
            "chapter": "每章保持一个冒险发现或伙伴互动亮点。",
        },
        "requirements": "队友要有分工、缺点和秘密；探索发现必须改变后续选择。",
        "taboo": "避免队友工具人、规则随意改、纯聊天无推进、奖励与风险不匹配。",
        "style_prompt": "文风轻快但不松散，对话有角色差异，场景要有可视化的奇幻元素。",
    },
]


def list_presets() -> List[Dict[str, Any]]:
    return [
        {
            "id": preset["id"],
            "name": preset["name"],
            "genre": preset["genre"],
            "audience": preset["audience"],
            "selling_points": preset["selling_points"],
        }
        for preset in PRESETS
    ]


def get_preset(preset_id: str) -> Optional[Dict[str, Any]]:
    for preset in PRESETS:
        if preset["id"] == preset_id:
            return preset
    return None


def preset_instruction(preset: Dict[str, Any]) -> str:
    structure = preset.get("story_structure", {})
    return "\n".join(
        [
            f"题材模板：{preset.get('name')}",
            f"题材：{preset.get('genre')}",
            f"目标受众：{preset.get('audience')}",
            f"核心卖点：{'、'.join(preset.get('selling_points', []))}",
            f"开篇钩子：{'、'.join(preset.get('opening_hooks', []))}",
            f"读者奖励：{'、'.join(preset.get('reader_rewards', []))}",
            f"大故事：{structure.get('major_arc', '')}",
            f"小故事：{structure.get('small_story', '')}",
            f"单章：{structure.get('chapter', '')}",
            f"写作要求：{preset.get('requirements', '')}",
            f"文风方向：{preset.get('style_prompt', '')}",
            f"禁忌：{preset.get('taboo', '')}",
        ]
    )
