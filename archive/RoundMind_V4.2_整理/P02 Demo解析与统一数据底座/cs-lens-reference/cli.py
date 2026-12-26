"""python -m cslens 的命令行入口。"""
import argparse
import json
from pathlib import Path

from .report import write_report
from .coach import diagnose


def main(argv=None):
    parser = argparse.ArgumentParser(description="CS Lens：CS2 中文复盘")
    commands = parser.add_subparsers(dest="command", required=True)
    analyze = commands.add_parser("analyze", help="解析 demo 并生成离线报告")
    analyze.add_argument("demo", type=Path)
    report = commands.add_parser("report", help="从已有 analysis.json 生成报告，无需解析 demo")
    report.add_argument("analysis", type=Path)
    for sub in (analyze, report):
        sub.add_argument("--out", type=Path)
        sub.add_argument("--team", help="队伍 ID（A/B）或完整队名")
        sub.add_argument("--player", help="完整选手名，区分大小写")
        sub.add_argument("--pro-analysis", type=Path, action="append", default=[], help="导入已确认来自职业比赛的 analysis.json，可多次指定")
    args = parser.parse_args(argv)
    try:
        maps = {}
        if args.command == "analyze":
            if not args.demo.is_file():
                raise ValueError(f"demo 不存在：{args.demo}")
            from .core import DemoAnalyzer
            out = args.out or Path("out") / args.demo.stem
            analyzer = DemoAnalyzer(str(args.demo), out_dir=str(out))
            data = analyzer.analyze()
        else:
            data = json.loads(args.analysis.read_text(encoding="utf-8"))
            out = args.out or args.analysis.parent
        team = args.team
        if team and team not in data["teams"]:
            matches = [k for k, t in data["teams"].items() if t["name"] == team]
            if len(matches) != 1:
                raise ValueError("队伍名无匹配或不唯一，请使用 A/B")
            team = matches[0]
        if not any((not team or p["team"] == team) and (not args.player or p["name"] == args.player) for p in data["players"]):
            raise ValueError("筛选条件没有匹配的选手")
        out.mkdir(parents=True, exist_ok=True)
        if args.command == "analyze":
            (out / "analysis.json").write_text(json.dumps(data, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
            maps = analyzer.render_heatmaps(str(out / "heatmaps"))
        else:
            maps = {p.stem: str(p) for p in (args.analysis.parent / "heatmaps").glob("*.png")}
        references = []
        seen = set()
        for source in args.pro_analysis:
            resolved = source.resolve()
            if resolved in seen:
                continue
            seen.add(resolved)
            reference = json.loads(source.read_text(encoding="utf-8"))
            if reference == data:
                raise ValueError("不能把当前比赛作为自己的职业参考")
            references.append((str(resolved), reference))
        (out / "coach.json").write_text(json.dumps(diagnose(data, references), ensure_ascii=False, indent=2), encoding="utf-8")
        path = write_report(data, out / "report.html", maps, team=team, player=args.player, references=references)
        print(f"报告已生成：{path.resolve()}")
        return 0
    except (ValueError, OSError, RuntimeError, ImportError) as exc:
        parser.exit(1, f"错误：{exc}\n")
