"""Analyse et corrige l'éclairage périodique sans filtrage temporel des images."""
import json
import math
import shutil
import subprocess
from fractions import Fraction
from pathlib import Path

import numpy as np

SIZE = (108, 192)
ROOT = Path(__file__).resolve().parent
PROFILES = {
    'source': ('', 'Identique à la source'),
    'size': ('.mp4', 'MP4 · Taille proche de la source'),
    'mp4': ('.mp4', 'MP4 · H.264 haute qualité'),
    'mov': ('.mov', 'MOV · H.264 haute qualité'),
    'prores': ('.mov', 'MOV · ProRes 422 HQ'),
    'lossless': ('.mp4', 'MP4 · H.264 sans perte'),
}


def probe(source, rendered=False):
    result = json.loads(subprocess.check_output([
        'ffprobe', '-v', 'error', '-show_streams', '-show_format', '-of', 'json', str(source)]))
    video = next((s for s in result['streams'] if s['codec_type'] == 'video' and
                  not s.get('disposition', {}).get('attached_pic')), None)
    if video is None:
        raise ValueError('Le fichier ne contient aucune vidéo.')
    fps = Fraction(video['avg_frame_rate'])
    if not fps or video['width'] % 2 or video['height'] % 2:
        raise ValueError('Il faut une cadence connue et deux dimensions paires.')
    if video.get('field_order') not in (None, 'unknown', 'progressive'):
        raise ValueError('Désentrelace le rush avant le traitement.')
    if any(item.get('rotation') for item in video.get('side_data_list', [])):
        raise ValueError('Exporte le rush avec la rotation appliquée avant le traitement.')
    if video.get('color_range') == 'pc' or video.get('color_transfer') in ('smpte2084', 'arib-std-b67'):
        raise ValueError('Ce moteur est prévu pour la vidéo SDR en plage limitée.')
    if not rendered and video['pix_fmt'] not in ('yuv420p', 'yuv420p10le'):
        raise ValueError('Ce moteur accepte les sources YUV 4:2:0 en 8 ou 10 bits.')
    return result, video, fps


def read_samples(source, video, fps, folder):
    # Scan frame timestamps during the same decode used to obtain the analysis proxy.
    proxy = folder / 'analysis.yuv'
    cmd = ['ffmpeg', '-nostdin', '-v', 'error', '-noautorotate', '-i', str(source),
           '-map', f"0:{video['index']}", '-vf', 'scale=192:108:flags=area',
           '-an', '-pix_fmt', 'yuv444p', '-fps_mode', 'passthrough',
           '-f', 'rawvideo', str(proxy)]
    subprocess.run(cmd, check=True)
    count, remainder = divmod(proxy.stat().st_size, 3 * math.prod(SIZE))
    if remainder or count < max(5, int(float(fps))):
        raise ValueError('La vidéo doit durer au moins une seconde.')
    timestamps = subprocess.check_output([
        'ffprobe', '-v', 'error', '-select_streams', str(video['index']),
        '-show_packets', '-show_entries', 'packet=pts_time', '-of', 'csv=p=0', str(source)], text=True)
    try:
        pts = np.array(sorted(float(line.split(',')[0]) for line in timestamps.splitlines() if line.strip()))
    except ValueError as error:
        raise ValueError('La cadence des images ne peut pas être vérifiée.') from error
    if len(pts) != count or np.max(abs(pts-pts[0]-np.arange(count)/float(fps))) > 0.006:
        raise ValueError('La vidéo doit être à cadence constante.')
    return np.memmap(proxy, dtype=np.uint8, mode='r', shape=(count, 3, *SIZE))


def scene_bounds(sample, fps):
    tiny = np.asarray(sample[:, 0, ::6, ::6], dtype=np.float32)
    change = np.abs(np.diff(tiny, axis=0)).mean((1, 2))
    local = np.lib.stride_tricks.sliding_window_view(np.pad(change, 5, mode='edge'), 11)
    candidates = np.flatnonzero((change > 14) & (change > 4*np.median(local, axis=1))) + 1
    cuts = [int(i) for i in candidates if min(i, len(sample)-i) >= fps and
            abs(tiny[i].mean()-tiny[i-1].mean()) > 15]
    return [0, *cuts, len(sample)], tiny.mean((1, 2))


def detect_frequency(sample, fps, bounds):
    # Aggregate narrow peaks per scene. Broad motion and isolated cuts tend not to repeat.
    upper = float(fps)/2
    frequencies = np.arange(1.5, upper, .05)
    if not len(frequencies):
        return None, 0.0
    spectra = []
    projections = {}
    for low, high in zip(bounds, bounds[1:]):
        window = round(5*float(fps))
        for start in range(low, high, window):
            stop = min(start+window, high)
            frames = np.asarray(sample[start:stop, :, ::6, ::6], dtype=np.float32)
            if len(frames)<max(12, 2*fps) or np.median(frames[:, 0])<24:
                continue
            values = frames.reshape(len(frames), 3, 6, 3, 8, 4).mean((3, 5)).reshape(len(frames), -1)
            length = len(frames)
            if length not in projections:
                t = np.arange(length)/float(fps)
                trend = np.column_stack((np.ones(length), t, t*t))
                angle = 2*np.pi*frequencies[:, None]*t
                taper = np.hanning(length) * (4/length)
                phase = np.vstack((np.cos(angle), np.sin(angle))) * taper
                detrended = phase - (phase @ trend) @ np.linalg.pinv(trend)
                projections[length] = detrended.astype(np.float32)
            spectrum = projections[length] @ values
            real, imaginary = np.split(spectrum, 2)
            spectra.append(np.mean(real**2 + imaginary**2, axis=1))
    if not spectra:
        return None, 0.0
    power = np.quantile(spectra, .65, axis=0)
    peaks = np.flatnonzero((power[1:-1] > power[:-2]) & (power[1:-1] >= power[2:])) + 1
    candidates = []
    for peak in peaks:
        distance = np.abs(frequencies-frequencies[peak])
        neighbors = power[(distance >= .32) & (distance <= .75)]
        if not len(neighbors):
            continue
        contrast = float(power[peak]/max(np.median(neighbors), 1e-9))
        if power[peak] >= .006 and contrast >= 2.1:
            candidates.append((float(power[peak])*math.log(contrast), int(peak), contrast))
    if not candidates:
        return None, 0.0
    _, peak, contrast = max(candidates)
    frequency = float(frequencies[peak])
    # Keep the precise 5 Hz reference when supported by the spectrum.
    if abs(frequency-5) < .12:
        frequency = 5.0
    return frequency, contrast


def fit(sample, basis, t, center, low, high, fps, span=3.1):
    radius = int(span*fps)
    start, stop = max(low, center-radius), min(high, center+radius+1)
    u = t[start:stop]-t[center]
    weight = np.clip(1-(u/span)**2, 0, 1)
    design = np.column_stack((basis[start:stop], np.ones(len(u)), u, u*u, u**3))
    coefficients = (np.linalg.pinv(design*weight[:, None])[:basis.shape[1]]*weight).astype(np.float32)
    frames = np.asarray(sample[start:stop], dtype=np.float32)
    model = (coefficients @ frames.reshape(len(u), -1)).reshape(-1, 3, *SIZE)
    for axis in (-1, -2):
        for _ in range(3):
            pads = [(0, 0)]*4
            pads[axis] = (5, 5)
            model = np.lib.stride_tricks.sliding_window_view(
                np.pad(model, pads, mode='edge'), 11, axis=axis).mean(-1)
    model[2:] *= .75
    return model.reshape(-1, 3, 27, 4, 48, 4).mean((3, 5))


def local_frequency(sample, fps, start, stop, reference):
    frames = np.asarray(sample[start:stop, :, ::6, ::6], dtype=np.float32)
    if len(frames) < max(12, 1.4*fps) or np.median(frames[:, 0]) < 24:
        return None
    values = frames.reshape(len(frames), 3, 6, 3, 8, 4).mean((3, 5)).reshape(len(frames), -1)
    time = np.arange(len(frames))/fps
    trend = np.column_stack((np.ones(len(time)), time, time*time, time**3))
    values -= trend @ (np.linalg.pinv(trend) @ values)
    frequencies = np.arange(1.5, fps/2, .02)
    angle = 2*np.pi*frequencies[:, None]*time
    taper = np.hanning(len(time)) * (4/len(time))
    projection = (np.vstack((np.cos(angle), np.sin(angle))) * taper).astype(np.float32)
    real, imaginary = np.split(projection @ values, 2)
    power = np.mean(real**2 + imaginary**2, axis=1)
    peaks = np.flatnonzero((power[1:-1] > power[:-2]) & (power[1:-1] >= power[2:])) + 1
    candidates = []
    resolution = fps/len(frames)
    for peak in peaks:
        frequency = frequencies[peak]
        delta = abs(frequencies-frequency)
        neighbors = power[(delta >= 1.6*resolution) & (delta <= 3.6*resolution)]
        if not len(neighbors):
            continue
        contrast = float(power[peak]/max(np.median(neighbors), 1e-9))
        # Short windows can mistake subject or camera motion for a new frequency.
        if reference is not None and abs(reference-frequency) > max(.25, resolution):
            continue
        nearby = reference is not None
        if power[peak] >= .006 and contrast >= (1.9 if nearby else 3.2):
            score = float(power[peak])*math.log(contrast)*(1.45 if nearby else 1)
            candidates.append((score, float(frequency)))
    return max(candidates)[1] if candidates else None


def build_maps(sample, bounds, luminance, fps, frequency, path, adaptive_seconds=None):
    count = len(sample)
    t = np.arange(count)/fps
    blocks = 0
    detected = []
    step = round((adaptive_seconds or 5)*fps)
    span = 1.55 if adaptive_seconds == 2 else 3.1
    with path.open('wb') as output:
        for low, high in zip(bounds, bounds[1:]):
            centers = list(range(min(low+step//2, (low+high)//2), high, step))
            if high-centers[-1] > .7*step:
                centers.append(high-max(1, int(.3*step))-1)
            blocks += len(centers)
            if high-low < fps:
                output.seek((high-low)*3*27*48*4, 1)
                continue
            if adaptive_seconds:
                samples = [local_frequency(sample, fps, max(low, center-step//2),
                                           min(high, center+(step+1)//2), frequency)
                           for center in centers]
                reliable = [(c, f) for c, f in zip(centers, samples) if f is not None]
                if reliable:
                    positions, rates = zip(*reliable)
                    track = np.interp(np.arange(low, high), positions, rates)
                    detected.extend(rates)
                elif frequency is not None:
                    track = np.full(high-low, frequency)
                    detected.append(frequency)
                else:
                    output.seek((high-low)*3*27*48*4, 1)
                    continue
            elif frequency is not None:
                track = None
            else:
                output.seek((high-low)*3*27*48*4, 1)
                continue
            if track is None:
                phase = 2*np.pi*frequency*t[low:high]
                maximum_frequency = frequency
            else:
                # Integrate frequency to keep phase continuous across adjacent blocks.
                phase = np.zeros(high-low)
                phase[1:] = np.cumsum((track[:-1]+track[1:]) * np.pi/fps)
                maximum_frequency = np.max(track)
            terms = [np.sin(phase), np.cos(phase)]
            if 2*maximum_frequency < fps/2:
                terms.extend((np.sin(2*phase), np.cos(2*phase)))
            basis = np.column_stack(terms)
            shot = sample[low:high]
            shot_time = t[low:high]
            models = [fit(shot, basis, shot_time, center-low, 0, high-low, fps, span)
                      for center in centers]
            for i in range(low, high):
                j = np.searchsorted(centers, i, side='right')
                if j == 0:
                    model = models[0]
                elif j == len(centers):
                    model = models[-1]
                else:
                    f = (i-centers[j-1])/(centers[j]-centers[j-1])
                    f = f*f*(3-2*f)
                    model = (1-f)*models[j-1]+f*models[j]
                correction = np.einsum('k,kcyx->cyx', (basis[i-low]*4).astype(np.float32), model)
                (correction*np.clip((luminance[i]-20)/8, 0, 1)).tofile(output)
        output.truncate(count*3*27*48*4)
    return blocks, ([min(detected), max(detected)] if detected else None)


def source_bitrate(metadata, video):
    bitrate = int(video.get('bit_rate') or 0)
    if not bitrate:
        bitrate = int(int(metadata['format']['size'])*8/float(metadata['format']['duration']))
        bitrate -= sum(int(stream.get('bit_rate') or 0) for stream in metadata['streams']
                       if stream['codec_type'] != 'video')
    return max(bitrate, 10000)


def match_source_options(metadata, video):
    codec, profile = video['codec_name'], video.get('profile')
    if codec not in ('h264', 'hevc'):
        raise ValueError('Le mode identique accepte les sources H.264 et HEVC.')
    options = ['-c:v', 'libx264' if codec == 'h264' else 'libx265', '-preset', 'veryfast',
               '-pix_fmt', video['pix_fmt'], '-b:v', str(source_bitrate(metadata, video))]
    if codec == 'h264':
        profiles = {'Constrained Baseline': 'baseline', 'Main': 'main',
                    'High': 'high', 'High 10': 'high10'}
        if profile in profiles:
            options += ['-profile:v', profiles[profile]]
    elif profile in ('Main', 'Main 10'):
        options += ['-profile:v', 'main10' if profile == 'Main 10' else 'main']
    return options


def encode(source, destination, profile, metadata, video, fps, count, maps, update):
    folder = maps.parent
    binary = folder / 'apply-maps'
    compiler = shutil.which('cc')
    if not compiler:
        raise ValueError('Compilateur C introuvable. Sur macOS, installe les outils Xcode.')
    subprocess.run([compiler, '-O3', '-ffast-math', str(ROOT/'apply_maps.c'), '-o', str(binary)],
                   check=True, capture_output=True)
    width, height = video['width'], video['height']
    decode = ['ffmpeg', '-v', 'error', '-nostdin', '-threads', '5', '-noautorotate',
              '-i', str(source), '-map', f"0:{video['index']}", '-an',
              '-pix_fmt', 'yuv420p10le', '-fps_mode', 'passthrough', '-f', 'rawvideo', '-']
    encoder = ['ffmpeg', '-v', 'error', '-nostdin', '-n', '-stats_period', '1', '-progress', 'pipe:1',
               '-f', 'rawvideo', '-pix_fmt', 'yuv420p10le', '-s', f'{width}x{height}',
               '-r', str(fps), '-i', '-', '-i', str(source), '-map', '0:v:0', '-map', '1:a?',
               '-map_metadata', '1', '-c:a', 'copy']
    if profile == 'source':
        encoder += match_source_options(metadata, video)
        tag = video.get('codec_tag_string')
        if destination.suffix in ('.mp4', '.m4v', '.mov') and tag in ('avc1', 'avc3', 'hev1', 'hvc1'):
            encoder += ['-tag:v', tag]
    elif profile == 'prores':
        encoder += ['-c:v', 'prores_ks', '-profile:v', '3', '-pix_fmt', 'yuv422p10le']
    else:
        encoder += ['-c:v', 'libx264', '-threads', '10', '-pix_fmt', 'yuv420p10le']
        if profile == 'lossless':
            encoder += ['-preset', 'ultrafast', '-qp', '0']
        elif profile == 'size':
            encoder += ['-preset', 'veryfast', '-b:v', str(source_bitrate(metadata, video))]
        else:
            encoder += ['-preset', 'veryfast', '-crf', '17', '-maxrate', '130M', '-bufsize', '260M']
    for key, option in [('color_space', 'colorspace'), ('color_transfer', 'color_trc'),
                        ('color_primaries', 'color_primaries'), ('color_range', 'color_range')]:
        if video.get(key) not in (None, 'unknown', 'unspecified'):
            encoder += [f'-{option}', video[key]]
    sar = video.get('sample_aspect_ratio')
    if sar not in (None, 'N/A', '1:1', '0:1'):
        encoder += ['-vf', f"setsar={sar.replace(':', '/')}"]
    timecode = next((s.get('tags', {}).get('timecode') for s in metadata['streams']
                     if s.get('tags', {}).get('timecode')), None)
    if timecode:
        encoder += ['-timecode', timecode]
    if destination.suffix in ('.mp4', '.m4v', '.mov'):
        encoder += ['-movflags', '+faststart']
    if destination.suffix == '.m4v':
        encoder += ['-f', 'mp4']
    encoder.append(str(destination))
    with (folder/'render.log').open('w+') as log:
        processes = []
        try:
            reader = subprocess.Popen(decode, stdout=subprocess.PIPE, stderr=log)
            processes.append(reader)
            correction = subprocess.Popen([str(binary), str(maps), str(width), str(height), str(count)],
                                          stdin=reader.stdout, stdout=subprocess.PIPE, stderr=log)
            processes.append(correction)
            reader.stdout.close()
            writer = subprocess.Popen(encoder, stdin=correction.stdout, stdout=subprocess.PIPE,
                                      stderr=log, text=True)
            processes.append(writer)
            correction.stdout.close()
            for line in writer.stdout:
                key, _, value = line.strip().partition('=')
                if key == 'frame' and value.isdigit():
                    update('Encodage', min(99, 25+74*int(value)//count))
            status = [p.wait() for p in reversed(processes)]
            if any(status):
                log.seek(0)
                details = log.read().strip()
                raise RuntimeError(details[-1500:] or 'Le calcul des images a été interrompu.')
        finally:
            for process in reversed(processes):
                if process.poll() is None:
                    process.kill()
                    process.wait()


def process(source, destination, profile, mode, folder, update):
    update('Lecture du rush', 3)
    metadata, video, fps = probe(source)
    if profile == 'source':
        match_source_options(metadata, video)
    update('Analyse des images', 8)
    sample = read_samples(source, video, fps, folder)
    bounds, luminance = scene_bounds(sample, float(fps))
    adaptive_seconds = {'adaptive5': 5, 'adaptive2': 2}.get(mode)
    if mode == 'auto' or adaptive_seconds:
        frequency, confidence = detect_frequency(sample, fps, bounds)
    else:
        frequency, confidence = float(mode), None
        if not 0 < frequency < float(fps)/2:
            raise ValueError('La fréquence doit être positive et inférieure à la moitié de la cadence.')
    update('Correction par blocs de 2 s' if adaptive_seconds == 2 else 'Correction par blocs de 5 s', 19)
    maps = folder/'maps.bin'
    count = len(sample)
    blocks, frequency_range = build_maps(sample, bounds, luminance, float(fps), frequency, maps, adaptive_seconds)
    del sample
    (folder/'analysis.yuv').unlink()
    update('Encodage', 25)
    encode(source, destination, profile, metadata, video, fps, count, maps, update)
    result, rendered, rendered_fps = probe(destination, rendered=True)
    frames = rendered.get('nb_frames')
    if not frames:
        frames = subprocess.check_output([
            'ffprobe', '-v', 'error', '-select_streams', 'v:0', '-count_packets',
            '-show_entries', 'stream=nb_read_packets', '-of', 'csv=p=0', str(destination)], text=True).strip()
    if profile == 'source' and (rendered['codec_name'], rendered['pix_fmt']) != (video['codec_name'], video['pix_fmt']):
        raise RuntimeError('Les caractéristiques du rendu diffèrent du rush.')
    if (rendered['width'], rendered['height'], rendered_fps, int(frames)) != (
            video['width'], video['height'], fps, count):
        raise RuntimeError('Les caractéristiques du rendu diffèrent du rush.')
    return dict(frequency=frequency, frequency_range=frequency_range, confidence=confidence, blocks=blocks, scenes=len(bounds)-1,
                frames=count, width=video['width'], height=video['height'], fps=str(fps),
                source_bytes=int(metadata['format']['size']), output_bytes=int(result['format']['size']))


if __name__ == '__main__':
    import sys

    source, destination, profile, mode, folder = sys.argv[1:]
    result = process(Path(source), Path(destination), profile, mode, Path(folder),
                     lambda phase, progress: print(json.dumps(dict(phase=phase, progress=progress))))
    print(json.dumps(dict(result=result)))
