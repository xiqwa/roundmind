"""The RoundMind tactic book: the 14 tactics the project already ships.

This is a copy of ``BOOK`` in ``awareness.py`` (the "战术库 · 图鉴" catalogue),
kept as data so the analysis side can name a phase with the same vocabulary the
coaching pages use. ``tests/test_tactic_book.py`` compares the two and fails if
they drift, so ``awareness.py`` stays the single place where the wording is
edited.

Fields per entry:
    family  进攻 / 阵型 / 转变 / 防守
    label   the tactic name shown to people
    short   the English shortcut used in the catalogue
    meaning how the tactic is recognised (the project's own wording)
    limit   what the recording cannot settle about it
"""
from __future__ import annotations

BOOK = [
    {
        "family": "进攻",
        "label": "夹 B",
        "short": "B split",
        "meaning": "从两个不同方向接近 B，时间上有一段能相互配合。Mirage 常见的两路是 B 小道和公寓。",
        "limit": "同到 B 不一定是夹 B。先看路线是否不同，再看哪两个人真的在同一段时间到场。"
    },
    {
        "family": "进攻",
        "label": "单路快 B",
        "short": "Fast B",
        "meaning": "开局不久，大部队沿同一方向集中到 B。这里的“快”描述节奏，“单路”描述路线。",
        "limit": "如果五人进的是同一个入口，即使时间很接近，也没有第二路夹击的证据。"
    },
    {
        "family": "进攻",
        "label": "夹 A",
        "short": "A split",
        "meaning": "队伍分路接近 A，在后段形成配合。Mirage 可以从中路方向与宫殿方向的进场时间识别。",
        "limit": "有人在宫殿、有人在中路，只能说明分路。两侧随后确实向 A 汇合，判断才更有把握。"
    },
    {
        "family": "阵型",
        "label": "默认展开",
        "short": "Default",
        "meaning": "队员在不同区域分工，保留不止一个后续选择。等消息更新后，队伍可能集中，也可能继续分散。",
        "limit": "分散的开局可以有严密安排。单看一张截图，很难区分默认展开和预先安排的分路。"
    },
    {
        "family": "阵型",
        "label": "四加一",
        "short": "4 + 1",
        "meaning": "四个人形成主要群体，一个人单独活动。这个标签只描述人员分配，单独行动的人也可能中途改变。",
        "limit": "有一路单人并不自动构成夹击。也不能单凭距离就断定该选手在断后或埋伏。"
    },
    {
        "family": "阵型",
        "label": "中路展开",
        "short": "Mid presence",
        "meaning": "多人先在中路一带活动，后续可从不同方向离开中路。判断重点是这批人最后去了哪里。",
        "limit": "到过中路不能证明已经控制了中路。仅看己方录像，尤其要留出这个不确定性。"
    },
    {
        "family": "转变",
        "label": "回收转点",
        "short": "Regroup & rotate",
        "meaning": "已经散开的队员重新聚拢，团队重心转到另一侧。比较连续几个时点，判断方向什么时候发生改变。",
        "limit": "转点说的是发生过的变化。是否从一开始就计划这样打，通常要结合沟通判断。"
    },
    {
        "family": "转变",
        "label": "假打转点",
        "short": "Fake",
        "meaning": "先有意让另一侧形成错误预期，再把真正的重心放到别处。这里的关键是有意制造误判。",
        "limit": "另一边出现过人或烟，只能证明发生过活动。第 17 回合是“能确认转点、无法确认假打”的对照例。"
    },
    {
        "family": "进攻",
        "label": "集中执行",
        "short": "Execute",
        "meaning": "队伍围绕同一目标，在较短的时间段完成预先分配的多项动作。节奏有快有慢，也可以结合分路。",
        "limit": "多人聚集只是线索。投掷记录、进场时间与分工是否配合，决定是否有理由标为协同执行。"
    },
    {
        "family": "进攻",
        "label": "慢摸后提速",
        "short": "Contact play",
        "meaning": "前段移动谨慎，接触发生后，多人节奏明显变化。复盘时要找由慢转快的时点。",
        "limit": "只看晚到或静止无法确认慢摸。需要结合移动、可听事件和队内约定。当前样本不强行贴这个标签。"
    },
    {
        "family": "防守",
        "label": "分区防守",
        "short": "Spread defense",
        "meaning": "队友分处不同区域，分别提供消息。出现人员变化后，再看原来区域的职责有没有人接续。",
        "limit": "各区人数看起来相同，提供信息的人、消息新旧和接续时间都可能不同。"
    },
    {
        "family": "防守",
        "label": "重防一侧",
        "short": "Stack",
        "meaning": "防守人员明显向一侧集中，另一侧的人更少。队伍可能中途改变重心。",
        "limit": "录像有时只能证明重防，不能证明为什么重防。仅凭移动结果，不能断言这是赌点。"
    },
    {
        "family": "防守",
        "label": "补位与换防",
        "short": "Rotation",
        "meaning": "一人离开、另一人接续，或多名队员重新分配区域。看变化的先后，判断队友站位带来的影响。",
        "limit": "赶到附近和能看见同一片画面是两件事。短暂的区域重叠也不足以确认完整交接。"
    },
    {
        "family": "防守",
        "label": "回防",
        "short": "Retake",
        "meaning": "目标点已被对方占用后，分散的队员重新汇合，试图夺回目标。复盘关注的是谁先到、谁还没到。",
        "limit": "提前补位和下包后回防需要分开记录。仅有下包提示，不能证明所有人都准备回防。"
    }
]

BY_LABEL = {row['label']: row for row in BOOK}
FAMILIES = ('进攻', '阵型', '转变', '防守')


def entry(label):
    """The catalogue row for a tactic name, or None."""
    return BY_LABEL.get(label)


def labels(family=None):
    """Tactic names, optionally restricted to one family, in catalogue order."""
    return [row['label'] for row in BOOK if family is None or row['family'] == family]
