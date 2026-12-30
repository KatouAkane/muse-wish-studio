"""Shared score expression and cepstral source/filter singing synthesis."""
import numpy as np
from scipy import signal, fft


def phrase(sec, genre):
    tokens = sec.lyric_tokens
    chorus = "chorus" in sec.kind.lower() and sec.energy >= .65
    for i, tok in enumerate(tokens):
        end = tok.beat_start + tok.duration_beats
        last = i+1 == len(tokens) or tokens[i+1].beat_start-end >= .35
        tok.breath_before = not i or tok.beat_start-tokens[i-1].beat_start-tokens[i-1].duration_beats >= .35
        if chorus:
            tok.technique = "chest_belt" if tok.duration_beats >= .7 or tok.midi_pitch >= 69 else "natural"
            tok.vibrato_depth = .34
            tok.pitch_glide = "scoop" if tok.breath_before else "portamento"
        elif sec.kind == "Verse":
            tok.technique = "airy"
            if last:
                tok.pitch_glide = "fall_off"
        if last and "rnb" in genre.lower():
            tok.technique, tok.melisma = "falsetto", True


def contour(token, t, duration, previous=None):
    u = t / max(1e-6, duration)
    midi = np.full(len(t), float(token.midi_pitch))
    if token.pitch_glide == "scoop":
        midi -= 1.3 * np.maximum(0, 1-u/.21)**2
    elif token.pitch_glide == "fall_off":
        midi -= 1.6 * np.maximum(0, (u-.8)/.2)**2
    elif token.pitch_glide == "portamento" and previous is not None:
        midi += np.clip(previous-token.midi_pitch, -7, 7)*np.maximum(0, 1-u/.23)**2
    if token.melisma:
        midi += np.interp(u, [0,.62,.72,.83,.95,1], [0,0,2,2,0,0])
    depth = .19 if token.vibrato_depth < 0 else token.vibrato_depth
    if duration >= .28:
        midi += depth*np.clip((u-.35)/.34, 0, 1)*np.sin(2*np.pi*5.55*t)
    return 440 * np.exp2((midi-69)/12)


def color(x, tok, sr):
    if tok.technique == "airy":
        rng = np.random.default_rng(int(tok.midi_pitch))
        air = np.diff(rng.normal(size=len(x)+1))
        x = .9*x + .048*air*np.abs(x)
    elif tok.technique == "chest_belt":
        x = np.tanh(2.1*x)*.69
    elif tok.technique == "falsetto":
        x = signal.lfilter([.22], [1,-.78], x)*.86
    return x


def breathe(out, start, sr):
    n = min(int(sr*.125), len(out))
    i = max(0, start-n)
    if n:
        air = np.random.default_rng(start).normal(size=n)
        out[i:i+n] += .009*np.diff(air, prepend=0)*np.hanning(n)


def estimate_pitch(frame, sr):
    x = frame - frame.mean()
    lo, hi = max(2, int(sr/1100)), min(len(x)//2, int(sr/68))
    if hi <= lo or np.max(abs(x)) < .0003:
        return 0.
    ac = signal.correlate(x, x, mode="full", method="fft")[len(x)-1:][:hi+1]
    ac /= np.maximum(1., len(x)-np.arange(len(ac)))
    peaks = signal.find_peaks(ac)[0]
    peaks = peaks[peaks >= lo]
    if not len(peaks):
        return 0.
    good = peaks[ac[peaks] >= max(.36*ac[0], .95*ac[peaks].max())]
    if not len(good):
        return 0.
    k = good[0]
    a,b,c = ac[k-1:k+2]
    return sr/(k+.5*(a-c)/(a-2*b+c+1e-18))


def formant_lock(samples, targets, sr, *, resonance=1.):
    """Harmonic phase accumulation with an unshifted, low-quefrency spectral envelope.

    Reconstruct only periodic frames. Overlap-add the original residual in unvoiced frames.
    """
    n = len(samples)
    size = 2**int(np.ceil(np.log2(.045*sr)))
    hop = size//8
    padded = np.pad(samples, (size//2, size))
    win = np.hanning(size)
    result = np.zeros_like(padded, dtype=float)
    weight = np.zeros_like(result)
    phase = np.cumsum(targets)*(2*np.pi/sr)
    for i in range(0, n+size//2, hop):
        src = padded[i:i+size]
        pitch = estimate_pitch(src[::2], sr/2)
        y = src
        if pitch and i < n and targets[i] > 0:
            mag = np.abs(fft.rfft(src*win))
            cep = fft.irfft(np.log(mag+1e-7))
            cut = max(2, int(sr*.46/pitch))
            cep[cut:-cut] = 0
            envelope = np.exp(fft.rfft(cep).real)
            h = np.arange(1, min(49, int(.46*sr/targets[i])+1))
            if not len(h):
                h = np.array([1])
            gains = np.interp(h*targets[i]*size/(sr*resonance), np.arange(len(envelope)), envelope)
            gains /= np.sqrt(h)
            # Retain a glottal fundamental even when a very narrow formant dominates.
            gains[0] = max(gains[0], .38*gains.max())
            # A periodic lookup table avoids a harmonics x samples allocation.
            coeff = np.zeros(513, complex)
            coeff[h] = -1j*gains
            table = fft.irfft(coeff)
            table *= np.sqrt(np.mean(src**2)/(np.mean(table**2)+1e-16))
            idx = np.clip(np.arange(i-size//2,i+size//2), 0, n-1)
            y = table[(phase[idx]*(1024/(2*np.pi))).astype(int)%1024]
        result[i:i+size] += y*win
        weight[i:i+size] += win
    sl = slice(size//2, size//2+n)
    return result[sl]/np.maximum(weight[sl], 1e-8)


def _synthesize_scored_harmony_note(take: np.ndarray, sr: int, note_midi: int) -> np.ndarray:
    """One steady voiced harmony note, aligned to a verified retained-note slice.

    The future caller selects the slice and MIDI target from the existing
    harmony score and authenticates the retained take. This helper cannot
    select tracks or take ownership, and does not touch any render path.
    """
    if (type(sr) is not int or not 16000 <= sr <= 48000
            or type(note_midi) is not int or not 40 <= note_midi <= 76
            or type(take) is not np.ndarray or take.ndim != 2 or take.shape[1] != 2
            or take.dtype not in (np.float32, np.float64)
            or not round(.35*sr) <= len(take) <= 2*sr):
        raise ValueError("Only one bounded scored harmony note is supported")
    if not np.abs(take).max() <= 1:
        raise ValueError("Invalid normalized harmony source samples")
    mono = .5*(take[:, 0].astype(np.float64) + take[:, 1])
    half, hop, stride = round(.0225*sr), round(.022*sr), max(1, sr//8000)
    centers = np.arange(max(half, len(mono)//8), min(len(mono)-half, 7*len(mono)//8)+1, hop)
    source_f0 = []
    for center in centers:
        frame = mono[center-half:center+half:stride]
        hz = estimate_pitch(frame, sr/stride)
        if not 70 <= hz <= 800 or np.mean(frame*frame) < .008**2:
            raise ValueError("The harmony source must be an audibly voiced note")
        source_f0.append(hz)
    ref = float(np.median(source_f0))
    if np.max(abs(1200*np.log2(np.asarray(source_f0)/ref))) > 45:
        raise ValueError("The harmony source pitch is not steady enough")
    target_hz = 440*2**((note_midi-69)/12)
    if not 2 <= abs(12*np.log2(target_hz/ref)) <= 7:
        raise ValueError("This harmony pilot supports shifts of two to seven semitones")
    contour_hz = np.interp(np.arange(len(mono)), centers, source_f0)*(target_hz/ref)
    voiced = formant_lock(mono, contour_hz, sr, resonance=1.)
    peak = float(np.abs(voiced).max())
    if not np.isfinite(peak) or peak <= .0003:
        raise ValueError("No finite harmony was produced")
    # Refuse an unchanged/unvoiced residual rather than claim a shifted note.
    for ordinal in (len(centers)//4, len(centers)//2, 3*len(centers)//4):
        center = centers[ordinal]
        hz = estimate_pitch(voiced[center-half:center+half:stride], sr/stride)
        if hz <= 0 or abs(1200*np.log2(hz/contour_hz[center])) > 45:
            raise ValueError("The rendered harmony did not retain the requested pitch")
    if peak > .95:
        voiced *= .95/peak
    n = round(.012*sr)
    fade = .5-.5*np.cos(np.linspace(0., np.pi, n))
    voiced[:n] *= fade
    voiced[-n:] *= fade[::-1]
    return np.repeat(voiced[:, None], 2, axis=1)


def vocal_spans(bp, sr):
    beat = 0
    scale = sr*60/bp.bpm
    for sec in bp.sections:
        for token in sec.lyric_tokens:
            a = beat + token.beat_start
            yield token, round(a*scale), round((a+token.duration_beats)*scale)
        beat += sec.bars*bp.beats_per_bar()


def shape_neural(x, bp, sr):
    target = np.zeros(len(x))
    previous = None
    spans = []
    for tok, a, b in vocal_spans(bp, sr):
        a, b = max(0,a), min(len(x),b)
        if b <= a:
            continue
        target[a:b] = contour(tok, np.arange(b-a)/sr, (b-a)/sr, previous)
        spans.append((tok,a,b))
        previous = tok.midi_pitch
    y = formant_lock(x.mean(axis=1), target, sr)
    for tok,a,b in spans:
        if tok.breath_before:
            breathe(y,a,sr)
        wet = color(y[a:b], tok, sr)
        fade = np.minimum(1, np.minimum(np.arange(b-a),np.arange(b-a)[::-1])/(.004*sr))
        y[a:b] += (wet-y[a:b])*fade
    return np.repeat(y[:,None],2,axis=1)


def shape_ensemble(source, stems, bp, sr):
    """Revoice the same syllables in scored backing parts. Keep separate ad-lib vowels."""
    from dataclasses import replace
    beat = 0
    scale = sr*60/bp.bpm
    for sec in bp.sections:
        start = round(beat*scale)
        beat += sec.bars*bp.beats_per_bar()
        stop = min(len(source), round(beat*scale))
        for name in ("vocal_double", "harmony"):
            notes = sec.track_notes.get(name, [])
            if not notes or name not in stems or not sec.lyric_tokens or start >= stop:
                continue
            double = name == "vocal_double"
            target = np.zeros(stop-start)
            mask = np.zeros_like(target)
            for note in notes:
                pos = float(note.get("beat",0))
                a = max(0,round(pos*scale))
                b = min(len(target),round((pos+note.get("duration",.5))*scale))
                if b-a < 16:
                    continue
                tok = min(sec.lyric_tokens, key=lambda t: abs(pos-t.beat_start))
                tok = replace(tok, midi_pitch=note["pitch"]+(.065 if double else 0))
                t = np.arange(b-a)/sr
                target[a:b] = contour(tok,t,(b-a)/sr)
                mask[a:b] = np.minimum(1,np.minimum(t,t[::-1])/.008)*note.get("velocity",74)/90
            if not np.any(mask):
                continue
            mono = source[start:stop].mean(axis=1)
            y = formant_lock(mono,target,sr,resonance=1.012 if double else .97)
            y *= mask
            if np.max(abs(y)) < 1e-5:
                continue
            buf = stems[name][start:stop]
            buf.fill(0)
            for channel, delay in enumerate((.022,.030) if double else (.009,0)):
                lag = round(delay*sr)
                if lag < len(y):
                    buf[lag:, channel] = y[:len(y)-lag]
