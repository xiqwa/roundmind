import base64
import json
import re
from pathlib import Path


ROOT = Path(__file__).resolve().parent


def source(name):
    return (ROOT / name).read_text(encoding="utf-8")


def main():
    modules = [
        (
            "core",
            source("vendor/three.core.min.js"),
        ),
        (
            "three",
            source("vendor/three.module.min.js"),
        ),
        (
            "collision",
            source("collision.mjs"),
        ),
        (
            "official",
            source("official-map.mjs"),
        ),
        (
            "weapons",
            source("weapons.mjs"),
        ),
        (
            "landings",
            source("landings.mjs"),
        ),
        (
            "scoreboard",
            source("scoreboard.mjs"),
        ),
        (
            "motion",
            source("motion.mjs"),
        ),
        (
            "actions",
            source("replay-actions.mjs"),
        ),
        (
            "replay",
            source("replay.mjs"),
        ),
        (
            "scene",
            source("scene.mjs"),
        ),
    ]
    serialized = json.dumps(dict(modules), ensure_ascii=False).replace("</", "<\\/")
    pack = base64.b64encode((ROOT / "assets/de_inferno.mesh").read_bytes()).decode("ascii")
    preview = base64.b64encode((ROOT / "assets/de_inferno.preview.mesh").read_bytes()).decode("ascii")
    agents = base64.b64encode((ROOT / "assets/Inferno-agents.rmin").read_bytes()).decode("ascii")
    license_text = source("vendor/LICENSE")
    bootstrap = f"""
<script id="packed-map" type="application/octet-stream">{pack}</script>
<script id="packed-preview" type="application/octet-stream">{preview}</script>
<script id="packed-agents" type="application/octet-stream">{agents}</script>
<script id="packed-spawns" type="application/json">{source('assets/spawns.json')}</script>
<script type="module">
const modules = {serialized};
const url = (source) => URL.createObjectURL(new Blob([source], {{ type: 'text/javascript' }}));
const core = url(modules.core);
const three = url(modules.three.replaceAll('./three.core.min.js', core));
const collision = url(modules.collision.replace('./vendor/three.module.min.js', three));
const withImports = (source) => source.replace("from 'three'", "from '" + three + "'")
    .replace('./collision.mjs', collision);
const motion = url(withImports(modules.motion));
const official = url(withImports(modules.official).replace('./motion.mjs', motion));
const landings = url(withImports(modules.landings));
const scoreboard = url(modules.scoreboard);
const actions = url(withImports(modules.actions));
const replay = url(withImports(modules.replay).replace('./landings.mjs', landings).replace('./scoreboard.mjs', scoreboard)
    .replace('./motion.mjs', motion).replace('./replay-actions.mjs', actions));
const weapons = url(withImports(modules.weapons));
const scene = url(withImports(modules.scene).replace('./official-map.mjs', official).replace('./replay.mjs', replay)
    .replace('./weapons.mjs', weapons).replace('./motion.mjs', motion));
import(scene).catch(error => {{
  document.querySelector('#asset').textContent = '无法启动场景：' + error.message;
}});
</script>"""
    html = source("index.html").replace(
        '<link rel="stylesheet" href="style.css">',
        f"<style>\n{source('style.css')}</style>",
    )
    html = re.sub(r'^  <script type="importmap">[^<]*</script>\n', "", html, flags=re.M)
    radar = base64.b64encode((ROOT / "assets/inferno-radar.png").read_bytes()).decode("ascii")
    html = html.replace('src="assets/inferno-radar.png"', f'src="data:image/png;base64,{radar}"')
    html = html.replace('  <script type="module" src="scene.mjs"></script>', bootstrap.strip())
    (ROOT / "Inferno.html").write_text(
        html.replace("</body>", f"<!-- Three.js license\n{license_text}\n-->\n</body>"),
        encoding="utf-8",
        newline="\r\n",
    )


if __name__ == "__main__":
    main()
