"""Exercise the packaged bridge and native transport at zero monitoring volume."""
from time import monotonic, sleep

from .runtime_logs import append_general_log, log_exception


def check_save(window, bridge, success):
    """Run only against a disposable session library."""
    try:
        window.events.loaded.wait(12)
        js = window.evaluate_js

        def wait_for(condition):
            end = monotonic() + 6
            while monotonic() < end:
                if js(condition):
                    return
                sleep(.1)
            raise RuntimeError(condition)

        wait_for("!!els.audioOutputPath.value")
        assert bridge.midi_interval("Test.logicx") == {}
        js("""activateTab('logic-project'); els.modeSelect.value='midi';
              els.modeSelect.dispatchEvent(new Event('change')); els.runSession.click(); true""")
        wait_for("byId('midi-options').offsetWidth > 0 && byId('logic-help').textContent.includes('Elige')")
        for width in (1380, 1122, 720):
            window.resize(width, 720)
            wait_for(f"innerWidth === {width} && document.body.scrollWidth <= innerWidth && "
                     "byId('save-session').getBoundingClientRect().right <= innerWidth && "
                     "byId('midi-offset').getBoundingClientRect().right <= innerWidth")
        js("""els.modeSelect.value='prepare-mix'; els.modeSelect.dispatchEvent(new Event('change'));
              activateTab('audio-folder'); true""")
        wait_for("byId('midi-options').hidden")
        js("byId('save-session').click(); true")
        wait_for("byId('sessions').open && !byId('session-title').readOnly")
        js("""byId('session-title').value = 'Test';
              byId('session-notes').value = 'Test note';
              byId('session-action').click(); true""")
        wait_for("!byId('sessions').open && currentSession?.revision === 1")
        js("byId('save-session').click(); true")
        wait_for("currentSession.revision === 2")
        js("document.dispatchEvent(new KeyboardEvent('keydown', {metaKey:true, key:'s'})); true")
        wait_for("currentSession.revision === 3 && !byId('save-session').disabled")
        latest, = bridge.list_sessions()
        assert latest["notes"] == "Test note" and latest["revision"] == 3
        js("currentSession.incomplete = true; byId('save-session').click(); true")
        wait_for("byId('sessions').open && byId('session-action').textContent === 'Guardar copia'")
        js("byId('session-action').click(); true")
        wait_for("!byId('sessions').open && currentSession.revision === 1")
        assert len(bridge.list_sessions()) == 2
        append_general_log("[check-save] OK")
        success.set()
    except Exception:
        log_exception("check-save")
    finally:
        window.destroy()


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
        if window.evaluate_js("!!referenceLane()"):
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
        window.evaluate_js("""
            byId('cut-mode').value = 'music';
            byId('cut-mode').dispatchEvent(new Event('change'));
            byId('cut-in').value = '1';
            byId('cut-out').value = '5';
            paintSelection(); true
        """)
        wait("!byId('save-cut').disabled && byId('cut-hint').textContent.includes('48 kHz')")
        window.evaluate_js("byId('cut-out').value = '2'; paintSelection(); true")
        wait("byId('save-cut').disabled")
        window.evaluate_js("""
            byId('cut-mode').value = 'sync';
            byId('cut-mode').dispatchEvent(new Event('change'));
            byId('cut-in').value = '1';
            byId('cut-out').value = '';
            paintSelection(); true
        """)
        wait("selection().end === null && !byId('save-cut').disabled && document.body.scrollWidth <= innerWidth")
        window.evaluate_js("byId('cut-mode').value = 'remove'; byId('cut-mode').dispatchEvent(new Event('change')); true")
        window.evaluate_js("byId('edit-toggle').click(); byId('zoom-reset').click(); true")
        wait("viewport.zoom === 1 && byId('pan-row').hidden && byId('edit-panel').hidden")
        wait("[...versions.values()].every(item => item.levels?.master.length > 0 && item.levels?.pcm)", 180)
        if window.evaluate_js("versions.size === 3 && [...versions.values()].some(v => v.qc.bus_trim_db < 0)"):
            window.evaluate_js("[...versions.values()].find(v => v.qc.bus_trim_db < 0).button.click(); true")
            wait("byId('review-level').textContent.includes('Ajuste de suma')")
            if window.evaluate_js("!!review.qc.max_retained_block_peak"):
                wait("!byId('peak-list').hidden && byId('peak-list').options.length > 1")
        window.evaluate_js("if (!meterSeries.at(-1).delta) byId('difference').click(); true")
        wait("""!byId('difference').hidden && meterSeries.at(-1).delta &&
            [...versions.values()].some(v => v.levels.master.some((_, i) =>
              Number.isFinite(meterSeries.at(-1).read(i * v.levels.step))))""")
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
            if window.evaluate_js("!!review.audit?.events.length"):
                window.evaluate_js("""
                    byId('source-review').open = true;
                    byId('source-events').selectedIndex = 1;
                    byId('source-events').dispatchEvent(new Event('change'));
                    true
                """)
                wait("""byId('source-detail').textContent.includes('dBFS') &&
                     Math.abs(toMaster(review, Number(byId('seek').value)) -
                     Math.max(0, Math.min(...[...(review.qc.source_peaks || []), ...review.audit.events]
                     .map(e => e.seconds)) - 2)) < .05""", 5)
                wait("document.body.scrollWidth <= innerWidth", 3)
            if window.evaluate_js("!!referenceLane()") and index == count - 1:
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
