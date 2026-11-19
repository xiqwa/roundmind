"""Measure browser playback and 30 deterministic seeks on a running viewer."""

import argparse
import json
from statistics import median
from time import perf_counter

from playwright.sync_api import expect, sync_playwright

parser = argparse.ArgumentParser()
parser.add_argument('url', help='Loopback URL printed by serve.py')
parser.add_argument('--chrome', help='Path to an existing Chromium or Chrome executable')
parser.add_argument('--software', action='store_true', help='Allow SwiftShader when a GPU is unavailable')
parser.add_argument('--width', type=int, default=960)
parser.add_argument('--height', type=int, default=600)
parser.add_argument('--seconds', type=int, default=8)
parser.add_argument('--output', help='Optional JSON output file')
arguments = parser.parse_args()

with sync_playwright() as playwright:
    flags = ['--enable-unsafe-swiftshader'] if arguments.software else []
    browser = playwright.chromium.launch(executable_path=arguments.chrome, args=flags)
    page = browser.new_page(viewport={'width': arguments.width, 'height': arguments.height}, device_scale_factor=1, reduced_motion='reduce')
    errors = []
    page.on('pageerror', lambda error: errors.append(str(error)))
    page.add_init_script("""{
      window.rmFrames = [];
      let previous;
      let calls = 0;
      let triangles = 0;
      const draws = WebGL2RenderingContext.prototype.drawElements;
      WebGL2RenderingContext.prototype.drawElements = function(mode, count, ...rest) {
        calls++;
        if (mode === this.TRIANGLES) triangles += count / 3;
        return draws.call(this, mode, count, ...rest);
      };
      const schedule = window.requestAnimationFrame.bind(window);
      window.requestAnimationFrame = callback => schedule(now => {
        const elapsed = now - (previous ?? now);
        if (calls && elapsed > 0) {
          window.rmFrames.push([elapsed, calls, triangles]);
          if (window.rmFrames.length > 2000) window.rmFrames.shift();
        }
        previous = now;
        calls = triangles = 0;
        callback(now);
      });
    }""")
    begin = perf_counter()
    page.goto(arguments.url, wait_until='domcontentloaded')
    expect(page.locator('#sample-demo')).to_be_visible(timeout=45000)
    ready = perf_counter()
    page.locator('#sample-demo').click()
    expect(page.locator('#timeline')).to_be_visible(timeout=45000)
    load = perf_counter()
    page.evaluate('window.rmFrames.length=0')
    page.locator('#play-demo').click()
    page.wait_for_timeout(arguments.seconds * 1000)
    samples = page.evaluate('window.rmFrames.slice()')
    page.locator('#play-demo').click()
    seeks = page.evaluate("""async () => {
      const seek = document.getElementById('seek-demo');
      const start = Number(seek.min);
      const span = Number(seek.max) - start;
      let random = 4763;
      const samples = [];
      for (let i = 0; i < 30; i++) {
        random = (Math.imul(random, 1664525) + 1013904223) >>> 0;
        const begin = performance.now();
        seek.value = start + Math.floor(span * random / 4294967296);
        seek.dispatchEvent(new Event('input', {bubbles:true}));
        await new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)));
        samples.push(performance.now() - begin);
      }
      return samples;
    }""")
    session = page.context.new_cdp_session(page)
    session.send('Performance.enable')
    metrics = {m['name']: m['value'] for m in session.send('Performance.getMetrics')['metrics']}

    def p95(samples):
        return sorted(samples)[int(len(samples) * .95) - 1]

    results = {
        'viewport': [arguments.width, arguments.height],
        'previewReadyMs': round(1000 * (ready - begin)),
        'replayLoadMs': round(1000 * (load - ready)),
        'frames': len(samples),
        'frameP50Ms': round(median(row[0] for row in samples), 2),
        'frameP95Ms': round(p95([row[0] for row in samples]), 2),
        'medianDraws': median(row[1] for row in samples),
        'medianTriangles': median(row[2] for row in samples),
        'seekP50Ms': round(median(seeks), 2),
        'seekP95Ms': round(p95(seeks), 2),
        'seekMaxMs': round(max(seeks), 2),
        'heapMB': round(metrics['JSHeapUsedSize']/1024**2, 1),
        'pageErrors': errors,
    }
    print(json.dumps(results, ensure_ascii=False))
    if arguments.output:
        with open(arguments.output, 'w', encoding='utf-8') as output:
            json.dump(results, output, indent=2)
    assert not errors, errors
    browser.close()
