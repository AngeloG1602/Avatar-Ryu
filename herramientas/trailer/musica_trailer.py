"""Banda sonora del tráiler (60 s, 120 BPM) sintetizada con las herramientas de audio del juego.

Secciones (segundos), alineadas con los cortes de render_trailer.py:
  0-8.5 sombría · 8.5-19 tensión · 19-31 acción · 31-35.5 mina · 35.5-40 Norbu (calma)
  40-52 clímax en la arena · 52-60 título
Salida: trailer/trailer_audio.wav (estéreo 44.1 kHz)
Uso: python3 herramientas/trailer/musica_trailer.py
"""
import os
import sys
import wave
import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import audio as A

SR = A.SR
RAIZ = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
SALIDA = os.path.join(RAIZ, "trailer")
DUR = 60.0
B = 0.5          # un pulso a 120 BPM
N = int(DUR * SR)
rng = np.random.default_rng(11)
f = A.frec


# ------------------------------------------------------------------ utilidades
def poner(buf, t, x, vol=1.0):
    i = int(t * SR)
    if i >= len(buf) or i + len(x) <= 0:
        return
    a = max(0, -i)
    fin = min(len(x), len(buf) - i)
    buf[i + a:i + fin] += x[a:fin] * vol


def tono(buf, t, nota, dur, fn, vol, ataque=0.01, decaida=0.1, sost=0.7, soltar=0.05, vib=False, f_hz=None):
    n = int(dur * SR)
    if n < 8:
        return
    fr = f(nota) if f_hz is None else f_hz
    if vib:
        tt = np.arange(n) / SR
        fr = fr * (1 + 0.005 * np.sin(2 * np.pi * 5.2 * tt) * np.clip((tt - 0.2) / 0.3, 0, 1))
    s = fn(fr, n) * A.envolvente(n, ataque=ataque, decaida=decaida, sostenido=sost, soltar=min(soltar, dur / 2)) * vol
    poner(buf, t, s)


pulso5 = lambda fr, n: A.pulso(fr, n, 0.5)
pulso25 = lambda fr, n: A.pulso(fr, n, 0.25)
pulso125 = lambda fr, n: A.pulso(fr, n, 0.125)
tri = A.triangulo


def sierra(fr, n):
    return 2 * ((A.fase(fr, n)) % 1.0) - 1


def coro(fr, n):
    """Órgano/coro: tres voces ligeramente desafinadas."""
    return (A.pulso(fr, n, 0.5) + A.pulso(fr * 1.006, n, 0.5) + A.pulso(fr * 0.994, n, 0.5)) / 3 * 0.8 + tri(fr * 2, n) * 0.3


def bombo(buf, t, vol=1.0):
    poner(buf, t, A.bombo(int(0.3 * SR)), vol)


def taiko(buf, t, vol=1.0, grave=False):
    x = A.taiko(int(0.8 * SR))
    if grave:
        n = int(0.9 * SR)
        tt = np.arange(n) / SR
        x = np.sin(2 * np.pi * np.cumsum(38 + 40 * np.exp(-tt * 14)) / SR) * np.exp(-tt * 4.5)
    poner(buf, t, x, vol)


def caja(buf, t, vol=1.0):
    poner(buf, t, A.caja(int(0.2 * SR)), vol)


def hat(buf, t, vol=1.0):
    poner(buf, t, A.platillo(int(0.07 * SR)), vol)


def crash(buf, t, vol=1.0, dur=2.2):
    n = int(dur * SR)
    tt = np.arange(n) / SR
    r = rng.uniform(-1, 1, n)
    r = r - A.pasa_bajos(r, 0.12)
    poner(buf, t, r * np.exp(-tt * 2.2), vol * 0.6)


def boom(buf, t, vol=1.0, dur=2.5):
    """Golpe de impacto cinematográfico: sub grave + ruido grave + cola."""
    n = int(dur * SR)
    tt = np.arange(n) / SR
    sub = np.sin(2 * np.pi * np.cumsum(70 * np.exp(-tt * 3.5) + 28) / SR) * np.exp(-tt * 1.8)
    ruido = A.pasa_bajos(rng.uniform(-1, 1, n), 1.5) * np.exp(-tt * 3.5) * 3.0
    poner(buf, t, (sub * 1.2 + ruido) * 0.8, vol)


def riser(buf, t, dur, vol=1.0, alto=True):
    """Subida de tensión: ruido que crece (y sube de tono con un barrido)."""
    n = int(dur * SR)
    tt = np.arange(n) / SR
    r = rng.uniform(-1, 1, n)
    r = r - A.pasa_bajos(r, 0.5 if alto else 3.0)
    env = (tt / dur) ** 2.2
    barrido = A.pulso(np.linspace(180, 1400, n), n, 0.5) * 0.12
    poner(buf, t, (r * 0.7 + barrido) * env, vol * 0.7)


def inverso(buf, t, dur, vol=1.0):
    """Platillo inverso que termina justo en t+dur."""
    n = int(dur * SR)
    tt = np.arange(n) / SR
    r = rng.uniform(-1, 1, n)
    r = r - A.pasa_bajos(r, 0.2)
    poner(buf, t, r * (tt / dur) ** 3, vol * 0.7)


def redoble(buf, t0, t1, n_golpes, vol=1.0):
    """Redoble de caja que acelera de t0 a t1."""
    ts = t0 + (t1 - t0) * (np.linspace(0, 1, n_golpes) ** 0.6)
    for k, t in enumerate(ts):
        caja(buf, float(t), vol * (0.4 + 0.6 * k / n_golpes))


def reverb(x, dur=2.2, mezcla=0.28):
    n = int(dur * SR)
    tt = np.arange(n) / SR
    imp = rng.uniform(-1, 1, n) * np.exp(-tt * 2.6)
    imp = A.pasa_bajos(imp, 0.25)
    imp /= np.sqrt(np.sum(imp ** 2)) + 1e-9
    tam = len(x) + n
    fx = np.fft.rfft(x, tam) * np.fft.rfft(imp, tam)
    return x * (1 - mezcla) + np.fft.irfft(fx, tam)[:len(x)] * mezcla * 2.2


# ------------------------------------------------------------------ pistas
def construir():
    mus = np.zeros(N)     # música
    perc = np.zeros(N)    # percusión (sin reverb larga)
    fx = np.zeros(N)      # efectos de impacto

    # ---------------- A (0 - 8.5) sombría
    for t, n in ((0, "D2"), (4, "A1"), (8, "D2")):
        tono(mus, t, n, 4.5, tri, 0.55, ataque=1.2, decaida=1.0, sost=0.8, soltar=1.5)
    tono(mus, 0, "D3", 8.6, sierra, 0.05, ataque=3.0, sost=0.9, soltar=1.5)
    tono(mus, 0, "A3", 8.6, sierra, 0.04, ataque=4.0, sost=0.9, soltar=1.5)
    # campanas lejanas
    for t, n in ((1.0, "D5"), (2.5, "A4"), (4.5, "F5"), (6.0, "E5"), (7.0, "D5")):
        tono(mus, t, n, 1.4, tri, 0.16, ataque=0.005, decaida=0.9, sost=0.1, soltar=0.6)
    taiko(perc, 0.0, 0.9, True); taiko(perc, 4.0, 0.7, True); taiko(perc, 6.5, 0.6, True); taiko(perc, 7.0, 0.7, True); taiko(perc, 7.5, 0.8, True)
    inverso(fx, 5.6, 2.9, 0.9)
    boom(fx, 8.5, 1.15)
    crash(fx, 8.5, 0.7)

    # ---------------- B (8.5 - 19) tensión
    notas_b = ["D2", "D2", "D3", "D2", "F2", "F2", "A2", "G2"]
    t = 8.5
    while t < 19.0:
        for k, n in enumerate(notas_b):
            tono(mus, t + k * B / 2, n, B / 2, tri, 0.5, ataque=0.005, decaida=0.08, sost=0.6, soltar=0.03)
        t += len(notas_b) * B / 2
    # melodía oriental en pentatónica, flauta
    mel = [(9.0, "A4", 1.0), (10.0, "D5", 0.5), (10.5, "F5", 0.5), (11.0, "E5", 1.5), (13.0, "A4", 0.5), (13.5, "C5", 0.5),
           (14.0, "D5", 1.0), (15.0, "F5", 1.0), (16.0, "G5", 1.5), (17.5, "A5", 1.0)]
    for t0, n, d in mel:
        tono(mus, t0, n, d, tri, 0.34, ataque=0.03, decaida=0.2, sost=0.7, soltar=0.15, vib=True)
        tono(mus, t0, n, d, pulso125, 0.05, ataque=0.03)
    for k in range(int((19 - 12.5) / B)):
        taiko(perc, 12.5 + k * B, 0.55 + 0.02 * k)
    for t in np.arange(9.0, 12.5, 1.0):
        bombo(perc, float(t), 0.7)
    riser(fx, 15.5, 3.5, 0.9)
    redoble(perc, 17.0, 19.0, 22, 0.8)
    boom(fx, 12.5, 0.45)
    crash(fx, 17.0, 0.4)

    # ---------------- C (19 - 31) acción
    acordes_c = [["D3", "F3", "A3"], ["Bb2", "D3", "F3"], ["C3", "E3", "G3"], ["A2", "C#3", "E3"]]
    raices = ["D2", "Bb1", "C2", "A1"]
    melodia_c = [
        [("A4", 1.0), ("D5", 0.5), ("F5", 0.5), ("E5", 1.0), ("D5", 1.0)],
        [("D5", 1.0), ("Bb4", 0.5), ("D5", 0.5), ("F5", 2.0)],
        [("G5", 1.0), ("E5", 0.5), ("C5", 0.5), ("E5", 1.0), ("G5", 1.0)],
        [("A5", 1.5), ("G5", 0.5), ("F5", 1.0), ("E5", 1.0)],
    ]
    for compas in range(6):          # 6 compases de 2 s = 12 s
        t0 = 19.0 + compas * 2.0
        i = compas % 4
        for k in range(8):           # bajo en corcheas
            tono(mus, t0 + k * 0.25, raices[i], 0.24, pulso5, 0.19, ataque=0.003, decaida=0.05, sost=0.7, soltar=0.02)
        for k in range(16):          # arpegio
            nota = acordes_c[i][[0, 1, 2, 1][k % 4]]
            nota = nota[:-1] + str(int(nota[-1]) + 2)
            tono(mus, t0 + k * 0.125, nota, 0.11, pulso125, 0.06, ataque=0.002, decaida=0.04, sost=0.5, soltar=0.02)
        tt = t0
        for n, d in melodia_c[i]:
            tono(mus, tt, n, d * 0.95, pulso25, 0.22, ataque=0.005, decaida=0.15, sost=0.7, soltar=0.05, vib=d >= 1.0)
            tt += d
        for k in range(4):
            bombo(perc, t0 + k * 0.5, 1.0)
            if k % 2:
                caja(perc, t0 + k * 0.5, 0.85)
        for k in range(16):
            hat(perc, t0 + k * 0.125, 0.5 if k % 2 else 0.3)
        taiko(perc, t0, 0.6, True)
        crash(fx, t0, 0.35 if compas else 0.7, 1.6)
    # los 12 s de acción terminan en 31.0
    boom(fx, 19.0, 0.8)

    # ---------------- D (31 - 35.5) mina
    for t in np.arange(31.0, 35.5, 0.5):
        taiko(perc, float(t), 0.5 if int(t * 2) % 2 == 0 else 0.35, True)
    for t0, acorde in ((31.0, ["D3", "F3", "A3"]), (33.0, ["Bb2", "D3", "F3"])):
        for n in acorde:
            tono(mus, t0, n, 2.1, coro, 0.12, ataque=0.5, decaida=0.4, sost=0.8, soltar=0.6)
    for t0, n in ((31.5, "A4"), (32.0, "F4"), (32.5, "G4"), (33.0, "A4"), (34.0, "D5")):
        tono(mus, t0, n, 0.9, tri, 0.25, ataque=0.02, decaida=0.2, sost=0.6, soltar=0.3, vib=True)
    boom(fx, 31.0, 0.5)
    boom(fx, 34.5, 0.9)      # puerta de piedra
    riser(fx, 33.0, 1.5, 0.5)

    # ---------------- E (35.5 - 40) Norbu: calma tensa
    for n in ("D3", "A3", "F4"):
        tono(mus, 35.5, n, 4.6, coro, 0.12, ataque=1.2, decaida=0.8, sost=0.8, soltar=1.6)
    for t0, n, d in ((36.0, "A4", 0.8), (36.8, "D5", 0.8), (37.6, "F5", 1.4), (39.0, "E5", 1.0)):
        tono(mus, t0, n, d, tri, 0.27, ataque=0.05, decaida=0.2, sost=0.7, soltar=0.3, vib=True)
    taiko(perc, 36.0, 0.8, True); taiko(perc, 38.0, 0.8, True)
    taiko(perc, 39.0, 0.5, True); taiko(perc, 39.5, 0.6, True)
    boom(fx, 35.5, 0.35)
    inverso(fx, 38.2, 1.8, 0.9)

    # ---------------- F (40 - 52) clímax
    progresion = [(["D3", "F3", "A3"], "D2"), (["Bb2", "D3", "F3"], "Bb1"), (["C3", "E3", "G3"], "C2"), (["A2", "C#3", "E3"], "A1")]
    for compas in range(6):
        t0 = 40.0 + compas * 2.0
        acorde, raiz = progresion[compas % 4]
        for n in acorde:
            tono(mus, t0, n, 2.0, coro, 0.16, ataque=0.12, decaida=0.3, sost=0.85, soltar=0.15)
            oct_ = n[:-1] + str(int(n[-1]) + 1)
            tono(mus, t0, oct_, 2.0, coro, 0.09, ataque=0.12, sost=0.85, soltar=0.15)
        for k in range(16):
            tono(mus, t0 + k * 0.125, raiz, 0.12, sierra, 0.2, ataque=0.002, decaida=0.05, sost=0.6, soltar=0.02)
        for k in range(8):
            tono(mus, t0 + k * 0.25, raiz[:-1] + str(int(raiz[-1]) + 2), 0.2, pulso125, 0.06, ataque=0.002)
        melo = [[("A5", 1.0), ("D6", 0.5), ("C6", 0.5), ("A5", 1.0)], [("F5", 1.0), ("A5", 0.5), ("D6", 1.5)],
                [("E6", 1.0), ("C6", 0.5), ("G5", 0.5), ("C6", 2.0)], [("C#6", 1.0), ("E6", 1.0), ("A5", 2.0)]]
        tt = t0
        for n, d in melo[compas % 4]:
            tono(mus, tt, n, d * 0.97, pulso25, 0.2, ataque=0.004, decaida=0.12, sost=0.75, soltar=0.06, vib=d >= 1.0)
            tono(mus, tt, n[:-1] + str(int(n[-1]) - 1), d * 0.97, pulso5, 0.1, ataque=0.004, sost=0.75, soltar=0.06)
            tt += d
        for k in range(4):
            bombo(perc, t0 + k * 0.5, 1.0)
            taiko(perc, t0 + k * 0.5, 0.55, True)
        for k in (1, 3):
            caja(perc, t0 + k * 0.5, 1.0)
        for k in range(16):
            hat(perc, t0 + k * 0.125, 0.55 if k % 2 else 0.32)
        crash(fx, t0, 0.5, 1.8)
    boom(fx, 40.0, 0.9)
    boom(fx, 42.0, 0.7)       # aparece el sello
    for t in (44.0, 44.67, 45.33):
        boom(fx, t, 0.5, 1.2)  # tres pilares
    boom(fx, 46.0, 1.1)       # estado Avatar
    crash(fx, 46.0, 1.0, 3.0)
    riser(fx, 48.5, 3.5, 1.0)
    redoble(perc, 49.0, 52.0, 40, 0.9)
    # el coro se eleva en el estado Avatar
    for n in ("D4", "A4", "D5", "F5"):
        tono(mus, 46.0, n, 6.0, coro, 0.09, ataque=0.6, decaida=0.5, sost=0.9, soltar=0.5)

    # ---------------- G (52 - 60) título
    boom(fx, 52.0, 1.4, 4.0)
    crash(fx, 52.0, 1.0, 3.5)
    for n in ("D2", "D3", "A3", "D4", "F4", "A4"):
        tono(mus, 52.0, n, 6.8, coro, 0.12 if n[-1] in "234" else 0.08, ataque=0.05, decaida=1.0, sost=0.7, soltar=2.0)
    for t0, n, d in ((52.5, "A5", 0.5), (53.0, "D6", 0.5), (53.5, "F6", 1.0), (54.5, "E6", 0.5), (55.0, "D6", 2.0)):
        tono(mus, t0, n, d, pulso25, 0.13, ataque=0.01, decaida=0.2, sost=0.7, soltar=0.5, vib=True)
    for t in (52.0, 54.0, 56.0):
        taiko(perc, t, 0.9, True)
    for t in (56.0,):
        boom(fx, t, 0.9, 3.5)
    taiko(perc, 57.0, 0.5, True); taiko(perc, 58.0, 0.35, True)

    return mus, perc, fx


def sfx_juego(buf):
    """Efectos del propio juego, colocados en el momento de cada acción del tráiler."""
    def ponerf(t, fn, vol=1.0):
        poner(buf, t, np.asarray(fn(), dtype=float), vol)
    ponerf(8.6, A.sfx_menu, 0.6)
    ponerf(17.2, A.sfx_derribo, 0.5)
    # montaje de combate: cada corte (cada 2 s desde 19.0)
    ponerf(19.45, A.sfx_fuego, 1.1)
    ponerf(19.95, A.sfx_golpe, 0.9)
    ponerf(21.3, A.sfx_fuego, 1.3)
    ponerf(21.9, A.sfx_golpe, 1.0)
    ponerf(23.2, A.sfx_tierra, 1.2)
    ponerf(23.9, A.sfx_golpe, 0.9)
    ponerf(25.2, A.sfx_agua, 1.1)
    ponerf(25.8, A.sfx_pista, 0.7)
    ponerf(27.25, A.sfx_aire, 1.3)
    ponerf(27.9, A.sfx_golpe, 0.9)
    for t in (29.15, 29.35, 29.55):
        ponerf(t, A.sfx_golpe, 1.0)
    ponerf(29.3, A.sfx_fuego, 1.1)
    ponerf(29.4, A.sfx_agua, 0.9)
    ponerf(29.5, A.sfx_tierra, 1.0)
    ponerf(34.4, A.sfx_puerta, 1.3)
    ponerf(34.9, A.sfx_desbloqueo, 0.8)
    ponerf(42.1, A.sfx_aire, 0.8)
    ponerf(44.0, A.sfx_tierra, 1.2); ponerf(44.67, A.sfx_tierra, 1.2); ponerf(45.33, A.sfx_tierra, 1.2)
    ponerf(46.0, A.sfx_desbloqueo, 1.2)
    ponerf(47.2, A.sfx_fuego, 1.0); ponerf(47.6, A.sfx_agua, 0.9); ponerf(48.0, A.sfx_aire, 0.9)
    ponerf(51.5, A.sfx_derribo, 0.8)


def mezcla():
    mus, perc, fx = construir()
    sfx = np.zeros(N)
    sfx_juego(sfx)
    # reverb a la música y a los impactos
    mus = reverb(mus, 2.4, 0.30)
    fx = reverb(fx, 2.0, 0.20)
    perc = reverb(perc, 1.2, 0.12)
    # compresión suave general (tanh) y ducking de la música bajo los impactos grandes
    total = mus * 0.9 + perc * 0.85 + fx * 0.95 + sfx * 0.9
    pico = np.max(np.abs(total))
    total = np.tanh(total / pico * 1.9) / np.tanh(1.9)
    # fundido de entrada y salida
    tt = np.arange(N) / SR
    total *= np.clip(tt / 1.0, 0, 1) * np.clip((DUR - tt) / 2.0, 0, 1)
    # estéreo: ligero ensanchado con retardo de 14 ms en un canal
    d = int(0.014 * SR)
    izq = total
    der = np.concatenate([np.zeros(d), total[:-d]]) * 0.92 + total * 0.1
    est = np.stack([izq, der], axis=1)
    est = est / np.max(np.abs(est)) * 0.92
    return est


def guardar_wav(est, ruta):
    with wave.open(ruta, "wb") as w:
        w.setnchannels(2); w.setsampwidth(2); w.setframerate(SR)
        w.writeframes((est * 32767).astype(np.int16).tobytes())


if __name__ == "__main__":
    os.makedirs(SALIDA, exist_ok=True)
    est = mezcla()
    ruta = os.path.join(SALIDA, "trailer_audio.wav")
    guardar_wav(est, ruta)
    print("audio:", est.shape[0] / SR, "s", ruta)
