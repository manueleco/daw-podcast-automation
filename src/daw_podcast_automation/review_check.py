"""Exercise the packaged bridge and native transport at zero monitoring volume."""
from time import monotonic, sleep

from .runtime_logs import append_general_log, log_exception


def check_window(window, success):
    def wait(expression, timeout=20):
        end = monotonic() + timeout
        while monotonic() < end:
            if window.evaluate_js(expression):
                return
            sleep(0.25)
        hint = window.evaluate_js("document.getElementById('feedback').textContent.slice(0, 100)")
        raise RuntimeError(f"No se cumplió {expression}: {hint}")

    try:
        import ApplicationServices as ax
        if not hasattr(ax, "AXUIElementCopyAttributeValue"):
            raise RuntimeError("Falta el lector de Accesibilidad")
        window.events.loaded.wait(12)
        wait("versions.size >= 2 && !byId('panel-compare').hidden", 30)
        count = window.evaluate_js("versions.size")
        if count == 3:
            wait("referenceLane()?.letter === 'V' && !referenceLane().cuts.length")
            window.evaluate_js("document.querySelector('.lane').click(); true")
        window.evaluate_js("byId('options-button').click(); true")
        wait("!byId('app-menu').hidden && byId('options-button').getAttribute('aria-expanded') === 'true'")
        window.evaluate_js("document.dispatchEvent(new KeyboardEvent('keydown', {key:'Escape'})); true")
        wait("byId('app-menu').hidden")
        wait("!document.body.textContent.includes(String.fromCharCode(183))")
        wait("document.querySelectorAll('.lane canvas[data-ready]').length === versions.size", 185)
        window.evaluate_js("byId('zoom-in').click(); byId('edit-toggle').click(); true")
        wait("viewport.zoom === 2 && !byId('pan-row').hidden && !byId('edit-panel').hidden")
        window.evaluate_js("""
            byId('timeline-pan').value = review.original / 4;
            byId('timeline-pan').dispatchEvent(new Event('input'));
            byId('cut-in').value = stamp(viewTime(.25));
            byId('cut-out').value = stamp(viewTime(.75));
            byId('cut-out').dispatchEvent(new Event('input'));
            true
        """)
        wait("Math.abs(viewTime(.5) - review.original/2) < .01 && document.querySelector('.arrange.selected') !== null")
        window.evaluate_js("byId('edit-toggle').click(); byId('zoom-reset').click(); true")
        wait("viewport.zoom === 1 && byId('pan-row').hidden && byId('edit-panel').hidden")
        wait("[...versions.values()].every(item => item.levels?.master.length > 0 && item.levels?.pcm)", 180)
        if window.evaluate_js("versions.size === 3 && [...versions.values()].some(v => v.qc.bus_trim_db < 0)"):
            window.evaluate_js("[...versions.values()].find(v => v.qc.bus_trim_db < 0).button.click(); true")
            wait("byId('review-level').textContent.includes('Ajuste de suma')")
            if window.evaluate_js("!!review.qc.max_retained_block_peak"):
                wait("!byId('peak-list').hidden && byId('peak-list').options.length > 1")
        window.evaluate_js("byId('difference').click(); true")
        wait("meterSeries.at(-1).delta && Number.isFinite(meterSeries.at(-1).read(review.original * .6))")
        window.evaluate_js("byId('difference').click(); true")
        window.evaluate_js("""
            window.silent = false;
            command("volume", {volume: 0}).then(() => { window.silent = true; });
            true
        """)
        wait("window.silent", 5)
        for index in reversed(range(count)):
            window.evaluate_js(f"document.querySelectorAll('.lane')[{index}].click(); true")
            wait(f"review === [...versions.values()][{index}]", 3)
            if count == 3 and index == 2:
                wait("review.reference && byId('edit-toggle').hidden && byId('replace-version').hidden")
            wait("""review.cuts.every(c =>
                Math.abs(toMaster(review, c.start) - c.at) < 0.001 &&
                Math.abs(toOriginal(review, c.at) - c.end) < 0.001)""", 3)
            window.evaluate_js("""
                window.playbackChecked = false;
                (async () => {
                  const at = review.original * .6;
                  await cue(at, false);
                  const seek = byId("seek");
                  seek.focus();
                  seek.dispatchEvent(new KeyboardEvent("keydown", {code: "Space", key: " ", bubbles: true}));
                  const first = await command("status");
                  await cue(at + 1);
                  const moved = await command("status");
                  await new Promise(resolve => setTimeout(resolve, 600));
                  await pausePlayback();
                  const last = await command("status");
                  window.playbackChecked = first.playing && moved.playing && !last.playing &&
                    Math.abs(last.duration - review.duration) < .1 &&
                    Math.abs(first.position - toMaster(review, at)) < .5 &&
                    Math.abs(moved.position - toMaster(review, at + 1)) < .5 &&
                    last.position > moved.position;
                })();
                true
            """)
            wait("window.playbackChecked", 10)
            window.evaluate_js("""
                if (review.cuts.length) byId('cut-list').lastElementChild.click();
                window.clipReady = false;
                window.pywebview.api.audition(review.report, toMaster(review, Number(byId('seek').value)))
                  .then(pair => {
                    if (pair.before && pair.master) {
                      byId('player').src = 'data:audio/wav;base64,' + pair.master;
                      window.clipReady = true;
                    }
                  });
                true
            """)
            wait("window.clipReady && byId('player').duration > 0 && byId('player').paused", 40)
        wait("byId('player').paused && document.body.scrollWidth <= innerWidth", 3)
        append_general_log("[check-review] OK")
        success.set()
    except Exception:
        log_exception("check-review")
    finally:
        window.destroy()
