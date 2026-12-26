"""职业录像学习入口；示例用于观察，不是统计基准或实时排名。"""
from urllib.parse import urlencode

SOURCE = "https://vitality.gg/pages/teams/counter-strike-2"
PLAYERS = {
    "ZywOo": "https://www.hltv.org/player/11893/zywoo",
    "ropz": "https://www.hltv.org/player/11816/ropz",
    "apEX": "https://www.hltv.org/player/7322/apex",
}
ROLES = {
    "突破": (["ZywOo", "apEX"], "观察首个接触前的闪光、急停与第二人距离。"),
    "狙击": (["ZywOo"], "观察开局架点、空枪后撤退与队友掩护。"),
    "辅助": (["apEX"], "观察出手前报点、队友接触时机与闪光落点。"),
    "自由人": (["ropz"], "观察信息收集、保持存活与回归队伍的时机。"),
    "IGL": (["apEX"], "观察默认、转点和经济选择；POV 无法证明队内语音决策。"),
    "补枪": (["ropz", "ZywOo"], "观察第二身位、交叉火力与补枪路线。"),
}
FOCUS = {
    "aim": "逐帧看接敌前准星高度、急停和短点射。",
    "trade": "看第一人接触时第二人的视野与距离。",
    "utility": "记录道具落点与队友行动之间的时间差。",
    "flash": "记录闪光爆开与队友出身位的时间差。",
    "position": "看拿到信息后如何移动到可被补枪的位置。",
    "opening": "看首个接触的收益、风险与撤退路线。",
    "economy": "对比全队购买、保枪与下一回合装备。",
    "ct_setup": "观察交叉火力、信息位和回防路径。",
}


def learning_references(map_name="", pro_ref=None):
    result = []
    for role, (names, focus) in ROLES.items():
        result.append({"role": role, "focus": FOCUS.get(pro_ref, focus), "players": [
            {"name": name, "profile": PLAYERS[name], "pov":
             "https://www.youtube.com/results?" + urlencode({"search_query": f"{name} POV CS2 {map_name}"})}
            for name in names]})
    return result
