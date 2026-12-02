"""Tráiler de Ryu: El Último Ciclo (60 s, 1280x720, 30 fps).

Se compone cuadro a cuadro con los assets reales del juego (sprites, fondos, efectos, interfaz)
y se monta con ffmpeg junto a trailer/trailer_audio.wav (herramientas/trailer/musica_trailer.py).

Uso:
  python3 herramientas/trailer/render_trailer.py --hojas      # hojas de contacto para revisar (trailer/previews)
  python3 herramientas/trailer/render_trailer.py              # renderiza trailer/ryu_trailer.mp4
"""
import math
import os
import random
import subprocess
import sys
from functools import lru_cache

import numpy as np
from PIL import Image, ImageChops, ImageDraw, ImageEnhance, ImageFilter

HERE = os.path.dirname(os.path.abspath(__file__))
RAIZ = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, os.path.join(RAIZ, "herramientas"))
import ui as UI  # noqa: E402  (texto con la fuente del juego, siluetas y cielo de la pantalla de título)

AS = os.path.join(RAIZ, "juego", "assets")
SAL = os.path.join(RAIZ, "trailer")
W, H, FPS, DUR = 640, 360, 30, 60.0
BARRA = 30                      # letterbox arriba y abajo


# ================================================================== recursos
@lru_cache(None)
def img(rel):
    return Image.open(os.path.join(AS, rel)).convert("RGBA")


def esc(im, k):
    return im if k == 1 else im.resize((int(im.width * k), int(im.height * k)), Image.NEAREST)


def espejo(im):
    return im.transpose(Image.FLIP_LEFT_RIGHT)


NFR = {"reposo": 2, "caminar": 4, "golpe": 3, "poder": 2, "defensa": 1}
PER = {"reposo": 0.45, "caminar": 0.12, "golpe": 0.08, "poder": 0.12, "defensa": 1}


def spr(clave, accion, d="abajo", t=0.0, k=1):
    carpeta = "enemigos" if clave.startswith("soldado") else "personajes"
    flip = d == "izquierda"
    dd = "derecha" if flip else d
    if accion in ("danio", "derribado"):
        im = img(f"{carpeta}/{clave}_{accion}_abajo_0.png")
    else:
        n = NFR[accion]
        if accion in ("reposo", "caminar"):
            i = int(max(t, 0) / PER[accion]) % n
        else:
            i = min(n - 1, int(max(t, 0) / PER[accion]))
        im = img(f"{carpeta}/{clave}_{accion}_{dd}_{i}.png")
    if flip:
        im = espejo(im)
    return esc(im, k)


NFX = {"bola_fuego": 4, "llamarada": 6, "rafaga_aire": 4, "latigazo_agua": 4, "congelado": 2, "curacion": 4, "roca": 4,
       "muro_tierra": 3, "cupula_tierra": 4, "impacto": 3, "fuego_suelo": 4, "sello": 4, "aura_avatar": 6}


def fx(nombre, i, k=1, flip=False):
    n = NFX.get(nombre, 2)
    im = img(f"efectos/efecto_{nombre}_{max(0, min(n - 1, i))}.png")
    if flip:
        im = espejo(im)
    return esc(im, k)


def fxt(nombre, t, per, k=1, bucle=False, flip=False):
    n = NFX.get(nombre, 2)
    i = int(max(t, 0) / per)
    return fx(nombre, i % n if bucle else min(i, n - 1), k, flip)


def clamp(v, a, b):
    return max(a, min(b, v))


def ease(x):
    x = clamp(x, 0, 1)
    return 1 - (1 - x) ** 3


def rgb(h):
    if isinstance(h, tuple):
        return h
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


# ================================================================== primitivas de dibujo (sobre imágenes RGB)
def nuevo(color="#1A1420"):
    return Image.new("RGB", (W, H), rgb(color))


def pegar(m, im, x, y):
    """Pega un RGBA con su alfa en (x, y) (admite coordenadas fuera de la imagen)."""
    m.paste(im, (int(x), int(y)), im)


def pie(m, im, cx, by):
    pegar(m, im, cx - im.width // 2, by - im.height)


@lru_cache(None)
def _mascara_elipse(rx, ry):
    mk = Image.new("L", (rx * 2 + 1, ry * 2 + 1), 0)
    ImageDraw.Draw(mk).ellipse([0, 0, rx * 2, ry * 2], fill=95)
    return mk


def sombra(m, cx, y, rx=9, ry=3):
    m.paste((20, 14, 26), (int(cx - rx), int(y - ry)), _mascara_elipse(rx, ry))


@lru_cache(None)
def _radial(r):
    n = int(r * 2 + 1)
    yy, xx = np.mgrid[0:n, 0:n]
    d = np.hypot(xx - r, yy - r) / r
    return np.clip(1 - d, 0, 1) ** 2


def luz(m, cx, cy, r, color, k=1.0):
    """Resplandor aditivo."""
    r = int(r)
    mk = _radial(r)
    x0, y0 = int(cx - r), int(cy - r)
    bx0, by0, bx1, by1 = max(0, x0), max(0, y0), min(W, x0 + 2 * r + 1), min(H, y0 + 2 * r + 1)
    if bx0 >= bx1 or by0 >= by1:
        return
    sub = np.asarray(m.crop((bx0, by0, bx1, by1))).astype(np.float32)
    mm = mk[by0 - y0:by1 - y0, bx0 - x0:bx1 - x0, None] * k
    sub += mm * np.array(rgb(color), np.float32)
    m.paste(Image.fromarray(np.clip(sub, 0, 255).astype(np.uint8)), (bx0, by0))


def destello(m, color, a):
    if a <= 0.003:
        return m
    return Image.blend(m, Image.new("RGB", (W, H), rgb(color)), clamp(a, 0, 1))


def multiplicar(m, color, a=1.0):
    t = ImageChops.multiply(m, Image.new("RGB", (W, H), rgb(color)))
    return Image.blend(m, t, a)


def oscurecer(m, a):
    return Image.blend(m, Image.new("RGB", (W, H), (8, 6, 12)), clamp(a, 0, 1))


@lru_cache(None)
def _texto(s, color, k, contorno, sombra_c):
    return UI.texto(s, color, escala=k, contorno=contorno, sombra=sombra_c)


def texto(m, s, x, y, color="#F4F1E8", k=1, centro=True, contorno="#1A1420", sombra_c=None, tem=0, t=0.0, interlineado=None):
    """Texto con la fuente del juego. '\\n' separa líneas. tem = intensidad de temblor."""
    inter = interlineado or (k * 12)
    for i, linea in enumerate(s.split("\n")):
        if not linea:
            continue
        im = _texto(linea, color, k, contorno, sombra_c)
        ox = oy = 0
        if tem:
            ox = int(math.sin(t * 90 + i * 2) * tem); oy = int(math.cos(t * 83 + i) * tem)
        pegar(m, im, (x - im.width // 2 if centro else x) + ox, y + i * inter + oy)


def maquina(s, t, t0, vel=32):
    """Texto que se va escribiendo (typewriter)."""
    n = int(max(0, t - t0) * vel)
    return s[:n]


def envolver(s, ancho):
    out, cur = [], ""
    for w in s.split(" "):
        if len(cur) + len(w) + (1 if cur else 0) > ancho:
            out.append(cur); cur = w
        else:
            cur = (cur + " " + w) if cur else w
    out.append(cur)
    return "\n".join(out)


# ================================================================== efectos de cámara y ambiente
def cam(world, cx, cy, z=1, sh=(0, 0)):
    w, h = W // z, H // z
    x0 = int(clamp(cx - w / 2, 0, max(0, world.width - w))) + int(sh[0])
    y0 = int(clamp(cy - h / 2, 0, max(0, world.height - h))) + int(sh[1])
    x0 = int(clamp(x0, 0, max(0, world.width - w))); y0 = int(clamp(y0, 0, max(0, world.height - h)))
    out = world.crop((x0, y0, x0 + w, y0 + h))
    return out if z == 1 else out.resize((W, H), Image.NEAREST)


def temblor(t, t0, dur, fuerza):
    if t < t0 or t > t0 + dur:
        return (0, 0)
    d = 1 - (t - t0) / dur
    return (math.sin(t * 130) * fuerza * d, math.cos(t * 117 + 1) * fuerza * d)


_RND = random.Random(5)
PART = [(_RND.uniform(0, W), _RND.uniform(0, H + 40), _RND.uniform(14, 48), _RND.uniform(-10, 10), _RND.choice([1, 1, 2]),
         _RND.choice(["#F28C28", "#E8D27A", "#D9481E", "#F4F1E8"]), _RND.uniform(0, 6.28)) for _ in range(90)]


def particulas(m, t, tipo="brasas", n=70):
    d = ImageDraw.Draw(m)
    for (x0, y0, v, dr, s, c, ph) in PART[:n]:
        if tipo == "brasas":
            x = (x0 + dr * t + math.sin(t * 1.5 + ph) * 8) % W
            y = (y0 - v * t) % (H + 30) - 15
            col = rgb(c)
        elif tipo == "viento":
            x = (x0 + v * 9 * t) % (W + 60) - 30
            y = (y0 + math.sin(t * 2 + ph) * 6) % H
            col = (230, 240, 250)
            d.line([(x, y), (x - 6 - s * 3, y)], fill=col, width=1)
            continue
        else:  # polvo
            x = (x0 + dr * t * 2) % W
            y = (y0 - v * 0.3 * t) % H
            col = (200, 180, 150)
        x, y = int(x), int(y)
        d.rectangle([x, y, x + s, y + s], fill=col)


@lru_cache(None)
def _vineta():
    yy, xx = np.mgrid[0:H, 0:W]
    d = np.hypot((xx - W / 2) / (W / 2), (yy - H / 2) / (H / 2))
    return np.clip((d - 0.55) / 0.85, 0, 1)[:, :, None] ** 1.4 * 0.78


def vineta(m):
    a = np.asarray(m).astype(np.float32)
    a *= (1 - _vineta())
    return Image.fromarray(a.astype(np.uint8))


def grado(m, color=(205, 182, 205), a=0.88, contraste=1.12):
    """Gradación dramática: tono frío/violeta, más contraste (las luces aditivas destacan)."""
    m = multiplicar(m, color, a)
    return ImageEnhance.Contrast(m).enhance(contraste)


def camg(world, cx, cy, z=1, sh=(0, 0), color=(228, 214, 235), a=0.8):
    return grado(cam(world, cx, cy, z, sh), color, a)


def onda(m, cx, cy, r, color, ancho=3, a=1.0):
    if r <= 0 or a <= 0:
        return
    capa = Image.new("RGB", (W, H), (0, 0, 0))
    ImageDraw.Draw(capa).ellipse([cx - r, cy - r * 0.6, cx + r, cy + r * 0.6], outline=rgb(color), width=ancho)
    k = np.asarray(capa).astype(np.float32) * a
    base = np.asarray(m).astype(np.float32)
    m.paste(Image.fromarray(np.clip(base + k, 0, 255).astype(np.uint8)))


def brillo(m, k=0.28):
    bl = m.filter(ImageFilter.GaussianBlur(3))
    return Image.blend(m, ImageChops.screen(m, bl), k)


def barras(m):
    d = ImageDraw.Draw(m)
    d.rectangle([0, 0, W, BARRA - 1], fill=(6, 4, 9)); d.rectangle([0, H - BARRA, W, H], fill=(6, 4, 9))
    return m


# ================================================================== interfaz del juego
@lru_cache(None)
def _caja(w, hh):
    c = img("ui/ui_caja_dialogo.png")
    M = 12
    out = Image.new("RGBA", (w, hh), (0, 0, 0, 0))
    out.paste(c.crop((0, 0, M, M)), (0, 0)); out.paste(c.crop((48 - M, 0, 48, M)), (w - M, 0))
    out.paste(c.crop((0, 48 - M, M, 48)), (0, hh - M)); out.paste(c.crop((48 - M, 48 - M, 48, 48)), (w - M, hh - M))
    out.paste(c.crop((M, 0, 48 - M, M)).resize((w - 2 * M, M), Image.NEAREST), (M, 0))
    out.paste(c.crop((M, 48 - M, 48 - M, 48)).resize((w - 2 * M, M), Image.NEAREST), (M, hh - M))
    out.paste(c.crop((0, M, M, 48 - M)).resize((M, hh - 2 * M), Image.NEAREST), (0, M))
    out.paste(c.crop((48 - M, M, 48, 48 - M)).resize((M, hh - 2 * M), Image.NEAREST), (w - M, M))
    out.paste(c.crop((M, M, 48 - M, 48 - M)).resize((w - 2 * M, hh - 2 * M), Image.NEAREST), (M, M))
    return out


@lru_cache(None)
def _placa(w):
    p = img("ui/ui_placa_nombre.png")
    M = 6
    out = Image.new("RGBA", (w, 16), (0, 0, 0, 0))
    out.paste(p.crop((0, 0, M, 16)), (0, 0)); out.paste(p.crop((24 - M, 0, 24, 16)), (w - M, 0))
    out.paste(p.crop((M, 0, 24 - M, 16)).resize((w - 2 * M, 16), Image.NEAREST), (M, 0))
    return out


NOMBRES = {"ryu": "Ryu", "gao": "Gao", "nerea": "Nerea", "tsering": "Tsering", "norbu": "Norbu", "soldado": "Soldado"}


def dialogo(m, quien, linea, t, t0, vel=38, y=238):
    """Caja de diálogo del juego con retrato, placa de nombre y texto que se escribe."""
    if t < t0:
        return
    a = ease((t - t0) / 0.18)
    con_retrato = quien in ("ryu", "gao", "nerea", "tsering", "norbu")
    x = 84 if con_retrato else 12
    wcaja = 540 if con_retrato else 616
    yy = y + int((1 - a) * 18)
    pegar(m, _caja(wcaja, 76), x, yy)
    if con_retrato:
        pegar(m, img("ui/ui_marco_retrato.png"), 8, yy + 2)
        pegar(m, img(f"ui/retrato_{quien}.png"), 12, yy + 6)
    nombre = NOMBRES[quien]
    pegar(m, _placa(len(nombre) * 8 + 16), x + 6, yy - 10)
    texto(m, nombre, x + 14, yy - 7, "#F4F1E8", 1, centro=False, contorno=None)
    s = maquina(envolver(linea, 62 if con_retrato else 74), t, t0 + 0.12, vel)
    texto(m, s, x + 14, yy + 14, "#F4F1E8", 1, centro=False, contorno=None, interlineado=14)


def hud(m, vida, energia, y=296):
    """Panel de los tres jugadores como en el juego (vida/energía por jugador)."""
    x = 6
    for i, n in enumerate(("ryu", "gao", "nerea")):
        panel = img(f"ui/ui_hud_{n}.png")
        pegar(m, panel, x, y)
        bv = img("ui/ui_barra_vida_baja.png" if vida[i] < 0.3 else "ui/ui_barra_vida.png")
        be = img("ui/ui_barra_energia.png")
        wv, we = max(1, int(76 * vida[i])), max(1, int(76 * energia[i]))
        pegar(m, bv.crop((0, 0, wv, bv.height)), x + 32, y + 16)
        pegar(m, be.crop((0, 0, we, be.height)), x + 32, y + 24)
        if n == "ryu":
            pegar(m, img("ui/ui_icono_fuego.png"), x + 113, y + 8)
        x += panel.width + 8


def banner(m, s, color, icono, t, t0, dur=1.9):
    """Cartel de elemento que entra deslizándose desde la derecha."""
    if t < t0:
        return
    a = ease((t - t0) / 0.28)
    sal = ease((t - (t0 + dur - 0.25)) / 0.25)
    x = int(W - a * 300 + sal * 320)
    bw = 300
    ov = Image.new("RGB", (bw, 34), (14, 10, 18))
    m.paste(ov, (x - 8, 40))
    ImageDraw.Draw(m).rectangle([x - 8, 40, x - 5, 73], fill=rgb(color))
    if icono:
        pegar(m, esc(img(f"ui/ui_icono_{icono}.png"), 2), x + 2, 41)
    texto(m, s, x + (40 if icono else 8), 48, color, 2, centro=False, contorno="#1A1420")


# ================================================================== elementos de escena
def ent(m, clave, accion, d, x, y, t=0.0, k=1, sombra_r=9, op=1.0):
    im = spr(clave, accion, d, t, k)
    sombra(m, x, y, sombra_r * k, 3 * k)
    pie(m, im, x, y + 2 * k)


def soldado(m, el, accion, d, x, y, t=0.0, k=1):
    ent(m, f"soldado_{el}", accion, d, x, y, t, k)


@lru_cache(None)
def mapa_ciudad():
    m = img("mapas/mapa_ciudad.png").convert("RGB")
    f = img("tilesets/obj_fuente_0.png")
    m.paste(f, (19 * 32, 16 * 32 - 8), f)
    return m


def fondo(nombre):
    return img(f"tilesets/{nombre}.png").convert("RGB")


def fondo_noche(nombre, color=(105, 88, 150), a=0.93):
    """Fondo oscurecido y frío para que personajes y efectos brillen más."""
    m = multiplicar(fondo(nombre), color, a)
    return ImageEnhance.Contrast(m).enhance(1.1)


@lru_cache(None)
def cielo_titulo():
    base = Image.new("RGBA", (W, H), (0, 0, 0, 255))
    base = UI.cielo_atardecer(base, 0, 300)
    from tiles_ciudad import Lienzo
    L = Lienzo.de(base)
    L.circulo(320, 215, 70, "#F28C28"); L.circulo(320, 215, 60, "#E8D27A")
    base = UI.silueta_ciudad(L.img, 300)
    L = Lienzo.de(base)
    L.rect(0, 300, 639, 359, "#24222B")
    return L.img.convert("RGB")


# ================================================================== PLANOS
# Cada plano recibe t (segundos desde su inicio) y devuelve la imagen RGB de 640x360.
def plano_01(t):
    m = nuevo("#0B0810")
    luz(m, 320, 190, 220, "#2A1A3A", 0.5)
    particulas(m, t + 20, "brasas", 40)
    a1 = maquina("Hace diecisiete años...", t, 0.5, 14)
    a2 = maquina("murió el último Avatar.", t, 2.9, 16)
    desv = 1 - clamp((t - 4.2) / 0.7, 0, 1)
    c1 = "#F4F1E8" if desv > 0.5 else "#6A6070"
    texto(m, a1, 320, 150, c1, 2)
    if a2:
        texto(m, a2, 320, 186, "#E8D27A", 2)
    return oscurecer(m, 1 - desv) if desv < 1 else m


def plano_02(t):
    m = nuevo("#0B0810")
    luz(m, 180, 190, 200, "#4A3B1A", 0.55)
    a = ease(t / 0.7)
    x0 = int(-20 + a * 20)
    pegar(m, esc(img("ui/ui_marco_retrato.png"), 4), 36 + x0, 40)
    pegar(m, esc(img("ui/retrato_daichi.png"), 4), 52 + x0, 56)
    m = oscurecer(m, 1 - a) if a < 1 else m
    if t > 0.5:
        texto(m, "DAICHI", 350, 70, "#E8D27A", 3, centro=False)
        texto(m, maquina("El Avatar de la Tierra", t, 0.9, 30), 350, 106, "#9AA3A8", 1, centro=False)
    if t > 1.2:
        texto(m, maquina("Nadie sabe\nquién es el\nnuevo Avatar.", t, 1.1, 34), 350, 150, "#F4F1E8", 2, centro=False, interlineado=28)
    return m


def simbolo_ciclo(m, cx, cy, r, t, pulso=0.0):
    d = ImageDraw.Draw(m)
    rr = r * (1 + 0.10 * pulso)
    luz(m, cx, cy, rr * 1.8, "#8E1B1B", 0.55 + 0.4 * pulso)
    d.ellipse([cx - rr, cy - rr, cx + rr, cy + rr], outline=rgb("#E8D27A"), width=5)
    d.ellipse([cx - rr + 9, cy - rr + 9, cx + rr - 9, cy + rr - 9], outline=rgb("#5A5566"), width=1)
    for ang, el in ((-90, "fuego"), (0, "agua"), (90, "tierra"), (180, "aire")):
        a = math.radians(ang + t * 12)
        ic = esc(img(f"ui/ui_icono_{el}.png"), 2)
        pegar(m, ic, cx + math.cos(a) * rr - 16, cy + math.sin(a) * rr - 16)
    L = rr + 14
    d.line([(cx - L * 0.72, cy + L * 0.72), (cx + L * 0.72, cy - L * 0.72)], fill=rgb("#D9481E"), width=7)
    d.line([(cx - L * 0.72, cy + L * 0.72), (cx + L * 0.72, cy - L * 0.72)], fill=rgb("#F28C28"), width=2)


def plano_03(t):
    m = nuevo("#120A16")
    luz(m, 320, 150, 300, "#3A0F18", 0.8)
    pulso = max(0, 1 - t / 0.5) + 0.12 * math.sin(t * 5)
    simbolo_ciclo(m, 320, 152, 54, t, pulso)
    particulas(m, t + 3, "brasas", 60)
    els = ["fuego", "agua", "tierra", "aire", "fuego", "aire"]
    for i, el in enumerate(els):
        xf = 70 + i * 100
        xi = (-60 if i < 3 else 700)
        a = ease((t - 0.2 - i * 0.12) / 0.8)
        x = xi + (xf - xi) * a
        soldado(m, el, "caminar" if a < 1 else "reposo", "derecha" if i < 3 else "izquierda", x, 322, t, 3)
    if t > 0.6:
        texto(m, "EL CICLO ROTO", 320, 38, "#D9481E", 3, sombra_c="#2B2230", tem=1.5 if t < 1.0 else 0, t=t)
    if t > 1.9:
        texto(m, maquina("Quieren acabar con el ciclo.", t, 1.8, 26), 320, 74, "#F4F1E8", 1)
    return m


def plano_04(t):
    """Ciudad al atardecer: el ataque."""
    w = mapa_ciudad()
    px = 640 + t * 6
    m = Image.new("RGB", (W, H))
    base = w.copy()
    # ciudadanos huyendo y héroes en la plaza
    ent_x = 640
    for i, (k, x0, y0, v) in enumerate((("a", 540, 560, 22), ("b", 760, 600, -20), ("c", 700, 540, 16))):
        x = x0 + v * t * (1 + 0.0)
        im = img(f"personajes/ciudadano_{k}_caminar_abajo_{int(t / 0.14) % 4}.png")
        pegar(base, im, x - 16, y0 - 30)
    ryu_t = max(0, t - 0.1)
    ent(base, "ryu", "reposo", "derecha", 640, 602, t)
    ent(base, "gao", "reposo", "derecha", 604, 614, t)
    ent(base, "nerea", "reposo", "izquierda", 678, 616, t)
    # soldados bajando desde el norte
    for i, (el, sx) in enumerate((("fuego", 520), ("aire", 566), ("fuego", 760), ("aire", 806))):
        y = 480 + clamp((t - 0.2 - i * 0.15) * 110, 0, 118)
        soldado(base, el, "caminar" if y < 598 else "reposo", "abajo", sx, y, t)
    m = cam(base, px, 580, 2, temblor(t, 2.4, 0.5, 3))
    m = multiplicar(m, (255, 170, 125), 0.85)
    m = ImageEnhance.Contrast(m).enhance(1.15)
    luz(m, 540, 100, 300, "#F28C28", 0.45)
    particulas(m, t + 8, "polvo", 30)
    if t < 2.45:
        dialogo(m, "soldado", "¡Revisen a todos los maestros! El Avatar está en esta ciudad.", t, 0.1, 46)
    else:
        dialogo(m, "ryu", "¿El Avatar? ¿Aquí? Bueno, nadie toca mi barrio.", t, 2.5, 46)
    return m


def plano_05(t):
    m = nuevo("#1A0608")
    luz(m, 320, 190, 280, "#8E1B1B", 0.7 + 0.3 * math.sin(t * 14))
    pegar(m, esc(img("ui/ui_marco_retrato.png"), 3), 212, 40)
    pegar(m, esc(img("ui/retrato_ryu.png"), 3), 224, 52)
    if int(t * 12) % 2 == 0:
        m = destello(m, "#D9481E", 0.12)
    texto(m, "¡PREPÁRENSE!", 320, 288, "#E8D27A", 3, sombra_c="#8E1B1B", tem=1.8, t=t)
    return m


# ---------------------------------------------------------------- montaje de combate (6 cortes de 2 s sobre la plaza)
def _pj(base, clave, accion, d, x, y, t):
    ent(base, clave, accion, d, x, y, t)


def corte_fuego(t):
    base = fondo_noche("fondo_pelea_plaza")
    th = 0.5 + (372 - 236) / 300.0
    _pj(base, "ryu", "poder" if 0.35 <= t < 0.75 else "reposo", "derecha", 210, 262, t - 0.35)
    _pj(base, "gao", "reposo", "derecha", 170, 292, t)
    _pj(base, "nerea", "reposo", "derecha", 215, 312, t)
    caido = t >= th
    soldado(base, "fuego", "derribado" if caido else "reposo", "izquierda", 372 + (min(t - th, 0.6) * 90 if caido else 0), 268, t)
    soldado(base, "aire", "caminar", "izquierda", 470 - 40 * t, 290, t)
    soldado(base, "tierra", "reposo", "izquierda", 520, 246, t)
    if 0.5 <= t < th:
        pegar(base, esc(fx("bola_fuego", int(t / 0.07) % 4), 1), 236 + 300 * (t - 0.5) - 16, 246 - 16)
        luz(base, 236 + 300 * (t - 0.5), 246, 40, "#F28C28", 0.7)
    if t >= th:
        pegar(base, esc(fxt("impacto", t - th, 0.07, 2), 1), 372 - 32, 258 - 52)
        luz(base, 372, 250, 70, "#F28C28", max(0, 1 - (t - th) * 3))
    m = camg(base, 330, 255, 2, temblor(t, th, 0.35, 5))
    m = destello(m, "#F28C28", max(0, 0.45 - (t - th) * 2.5) if t >= th else 0)
    hud(m, (0.92, 0.9, 0.95), (max(0.3, 1 - 0.15 * t), 0.9, 0.8))
    banner(m, "FUEGO", "#F28C28", "fuego", t, 0.15)
    particulas(m, t, "brasas", 40)
    return m


def corte_llamarada(t):
    base = fondo_noche("fondo_pelea_plaza")
    _pj(base, "ryu", "poder" if 0.4 <= t < 0.85 else "reposo", "derecha", 190, 270, t - 0.4)
    _pj(base, "gao", "reposo", "derecha", 150, 296, t)
    _pj(base, "nerea", "reposo", "derecha", 196, 314, t)
    quemado = t >= 0.95
    for i, (x, y, el) in enumerate(((300, 258, "aire"), (336, 282, "fuego"), (372, 306, "tierra"))):
        soldado(base, el, "derribado" if quemado else "caminar", "izquierda", x + (min(t - 0.95, 0.5) * 70 if quemado else 0), y, t)
        if quemado:
            pegar(base, fxt("fuego_suelo", t - 0.95, 0.12, 1, True), x - 16 + 10, y - 26)
    if t >= 0.45:
        e = fxt("llamarada", t - 0.45, 0.09, 2)
        pegar(base, e, 204, 262 - e.height // 2)
        luz(base, 270, 262, 120, "#F28C28", 0.55)
    m = camg(base, 300, 262, 2, temblor(t, 0.45, 0.9, 6))
    m = destello(m, "#E8D27A", max(0, 0.5 - (t - 0.45) * 3) if t >= 0.45 else 0)
    hud(m, (0.92, 0.9, 0.95), (max(0.2, 0.8 - 0.35 * clamp((t - 0.4) * 4, 0, 1)), 0.9, 0.8))
    banner(m, "¡LLAMARADA!", "#D9481E", "fuego", t, 0.1)
    particulas(m, t + 2, "brasas", 55)
    return m


def corte_tierra(t):
    base = fondo_noche("fondo_pelea_plaza")
    _pj(base, "ryu", "reposo", "derecha", 150, 262, t)
    _pj(base, "gao", "poder" if 0.3 <= t < 0.7 or 0.95 <= t < 1.3 else "reposo", "derecha", 200, 276, t - 0.3 if t < 0.9 else t - 0.95)
    _pj(base, "nerea", "reposo", "derecha", 170, 312, t)
    if t >= 0.3:
        base_m = fxt("muro_tierra", t - 0.35, 0.1)
        if t < 1.9:
            pegar(base, base_m, 236, 280 - base_m.height)
    ex = 430
    tiro = 420 - 230 * (t - 0.4)
    if 0.4 <= t < 0.78:
        pegar(base, img(f"efectos/efecto_proyectil_soldado_fuego_{int(t / 0.1) % 2}.png"), tiro - 8, 262)
    if 0.78 <= t < 0.98:
        pegar(base, fxt("impacto", t - 0.78, 0.07), 336 - 8, 258)
    hit = 1.0 + (430 - 222) / 380.0
    soldado(base, "tierra", "derribado" if t >= hit else "reposo", "izquierda", ex + (min(t - hit, 0.5) * 80 if t >= hit else 0), 276, t)
    soldado(base, "agua", "reposo", "izquierda", 480, 300, t)
    if 1.0 <= t < hit:
        pegar(base, fx("roca", 0), 222 + 380 * (t - 1.0) - 16, 258)
    if t >= hit:
        pegar(base, esc(fx("roca", 1 + min(2, int((t - hit) / 0.07))), 2), ex - 32, 250 - 32)
    m = camg(base, 315, 268, 2, temblor(t, hit, 0.3, 5) if t >= hit else temblor(t, 0.78, 0.25, 3))
    hud(m, (0.92, 0.9, 0.95), (0.8, max(0.3, 0.9 - 0.2 * t), 0.8))
    banner(m, "TIERRA", "#C29A5B", "tierra", t, 0.1)
    return m


def corte_agua(t):
    base = fondo_noche("fondo_pelea_plaza")
    _pj(base, "ryu", "reposo", "derecha", 170, 262, t)
    _pj(base, "gao", "reposo", "derecha", 130, 292, t)
    _pj(base, "nerea", "poder" if 0.3 <= t < 0.7 else "reposo", "derecha", 200, 290, t - 0.3)
    if 0.3 <= t < 1.1:
        e = fxt("latigazo_agua", t - 0.3, 0.07, 2)
        pegar(base, e, 212, 290 - 34 - e.height // 2 + 8)
    helado = t >= 0.7
    soldado(base, "fuego", "reposo", "izquierda", 330, 288, t)
    soldado(base, "aire", "reposo", "izquierda", 390, 270, t)
    if helado:
        pegar(base, fxt("congelado", t - 0.7, 0.3, 1, True), 330 - 16, 288 - 30)
        pegar(base, fxt("congelado", t - 0.7, 0.3, 1, True), 390 - 16, 270 - 30)
        luz(base, 330, 276, 40, "#8FD3F0", 0.5); luz(base, 390, 258, 40, "#8FD3F0", 0.5)
    if t >= 1.2:
        cur = fxt("curacion", t - 1.2, 0.1, 2)
        pegar(base, cur, 200 - cur.width // 2, 288 - cur.height + 8)
        luz(base, 200, 276, 70, "#8FD3F0", 0.45)
    m = camg(base, 265, 275, 2, temblor(t, 0.7, 0.25, 3))
    hud(m, (0.6 if t < 1.2 else 0.62 + min(0.3, (t - 1.2) * 0.5), 0.9, 0.95), (0.8, 0.9, max(0.25, 0.9 - 0.25 * clamp((t - 0.3) * 2, 0, 1))))
    banner(m, "AGUA", "#8FD3F0", "agua", t, 0.1)
    return m


def corte_aire(t):
    base = fondo_noche("fondo_pelea_plaza")
    _pj(base, "ryu", "poder" if 0.3 <= t < 0.7 else "reposo", "derecha", 200, 262, t - 0.3)
    _pj(base, "gao", "reposo", "derecha", 160, 292, t)
    _pj(base, "nerea", "reposo", "derecha", 206, 312, t)
    xr = 226 + 380 * max(0, t - 0.4)
    for i, (x, y, el) in enumerate(((310, 250, "fuego"), (350, 274, "aire"), (390, 298, "tierra"))):
        golpeado = xr > x + 6 and t > 0.4
        if golpeado:
            dt = (xr - x) / 380.0
            soldado(base, el, "danio", "izquierda", x + dt * 380 * 0.9, y - 14 * math.sin(clamp(dt * 5, 0, 3)), t)
        else:
            soldado(base, el, "caminar", "izquierda", x, y, t)
    if t >= 0.4:
        rr = fxt("rafaga_aire", t - 0.4, 0.06, 2, True)
        pegar(base, rr, xr - rr.width // 2, 262 - rr.height // 2)
        luz(base, xr, 262, 60, "#F4F1E8", 0.5)
    m = camg(base, 290 + 90 * clamp(t - 0.3, 0, 1.5), 268, 2, temblor(t, 0.5, 0.5, 2))
    m = destello(m, "#F4F1E8", max(0, 0.3 - (t - 0.4) * 1.6) if 0.4 <= t < 0.6 else 0)
    hud(m, (0.92, 0.9, 0.95), (0.7, 0.9, 0.9))
    banner(m, "AIRE", "#F4F1E8", "aire", t, 0.1)
    particulas(m, t, "viento", 60)
    return m


def corte_juntos(t):
    base = fondo_noche("fondo_pelea_plaza")
    poder = 0.25 <= t < 0.65
    _pj(base, "ryu", "poder" if poder else "reposo", "derecha", 180, 250, t - 0.25)
    _pj(base, "gao", "poder" if poder else "reposo", "derecha", 150, 282, t - 0.25)
    _pj(base, "nerea", "poder" if poder else "reposo", "derecha", 190, 314, t - 0.25)
    caidos = t >= 0.7
    pos = ((330, 244, "fuego"), (380, 268, "aire"), (430, 292, "tierra"), (350, 310, "agua"), (470, 250, "aire"))
    for i, (x, y, el) in enumerate(pos):
        soldado(base, el, "derribado" if caidos else "caminar", "izquierda", x + (min(t - 0.7, 0.4) * 110 if caidos else 0), y, t)
    if t >= 0.3:
        e = fxt("llamarada", t - 0.3, 0.07, 2)
        pegar(base, e, 194, 250 - e.height // 2)
        pegar(base, fxt("latigazo_agua", t - 0.3, 0.08, 2), 204, 314 - 64)
        pegar(base, fx("roca", 0), 190 + 400 * (t - 0.3) - 16, 276 - 16)
        luz(base, 280, 262, 150, "#F28C28", 0.5); luz(base, 300, 300, 100, "#8FD3F0", 0.4)
    if t >= 0.7:
        for (x, y, el) in pos:
            pegar(base, fxt("impacto", t - 0.7, 0.07, 2), x - 32, y - 56)
    z = 1 if t < 1.15 else 2
    m = camg(base, 320 if z == 1 else 250, 260, z, temblor(t, 0.7, 0.5, 7))
    m = destello(m, "#F4F1E8", max(0, 0.9 - (t - 0.7) * 3) if t >= 0.7 else 0)
    hud(m, (0.92, 0.9, 0.95), (0.6, 0.55, 0.5))
    if t >= 0.5:
        texto(m, "¡TRES COMO UNO!", 320, 96, "#E8D27A", 3, sombra_c="#8E1B1B", tem=1.5 if t < 1.0 else 0, t=t)
    particulas(m, t, "brasas", 50)
    return m


def plano_06(t):
    i = int(t // 2.0)
    fn = (corte_fuego, corte_llamarada, corte_tierra, corte_agua, corte_aire, corte_juntos)[min(i, 5)]
    return fn(t - i * 2.0)


# ---------------------------------------------------------------- la mina
def plano_07(t):
    if t < 2.6:  # camino del cañón
        base = fondo("fondo_pelea_canon")
        x0 = 50 + t * 42
        for i, (c, dx) in enumerate((("tsering", 150), ("ryu", 100), ("gao", 62), ("nerea", 30))):
            ent(base, c, "caminar", "derecha", x0 + dx, 262 + (i % 2) * 12, t)
        m = camg(base, x0 + 70, 240, 2)
        m = multiplicar(m, (255, 205, 160), 0.6)
        particulas(m, t, "polvo", 40)
        dialogo(m, "tsering", "Por las minas de la montaña. Allí pasó Daichi sus últimos días.", t, 0.1, 55)
        return m
    tt = t - 2.6
    base = fondo("fondo_pelea_mina")
    base.paste(Image.new("RGB", (W, H), (0, 0, 0)), (0, 0), Image.new("L", (W, H), 90))
    p = img("tilesets/obj_puerta_elemental_cerrada_tierra_agua.png")
    if tt >= 0.9:
        k = int((tt - 0.9) / 0.15)
        p = img(f"tilesets/obj_puerta_elemental_abriendo_{k}.png") if k < 3 else img("tilesets/obj_puerta_elemental_abierta.png")
    pegar(base, esc(p, 2), 256, 96)
    if tt >= 0.9:
        luz(base, 320, 190, 110, "#E8D27A", 0.8 * (1 - clamp((tt - 0.9) * 0.5, 0, 0.5)))
    poder = 0.2 <= tt < 0.6
    ent(base, "gao", "poder" if poder else "reposo", "arriba", 244, 300, tt - 0.2)
    ent(base, "nerea", "poder" if poder else "reposo", "arriba", 396, 300, tt - 0.2)
    ent(base, "ryu", "reposo", "arriba", 320, 322, tt)
    if 0.5 <= tt < 0.9:
        pegar(base, fx("roca", 0), 250, 286 - int((tt - 0.5) * 340)); pegar(base, fx("roca", 0), 366, 286 - int((tt - 0.5) * 340))
    m = camg(base, 320, 220, 1, temblor(tt, 0.9, 0.6, 5))
    m = destello(m, "#E8D27A", max(0, 0.7 - (tt - 0.9) * 2.4) if tt >= 0.9 else 0)
    particulas(m, t, "polvo", 50)
    banner(m, "LA MINA", "#C29A5B", "tierra", tt, 0.1, 1.8)
    return m


def plano_08(t):
    """Norbu."""
    base = fondo("fondo_arena_final")
    m = multiplicar(base, (95, 105, 150), 0.95)
    m = oscurecer(m, 0.5)
    luz(m, 480, 190, 200, "#E8D27A", 0.12)
    a = ease(t / 0.8)
    pegar(m, esc(img("ui/ui_marco_retrato.png"), 4), 340 + int((1 - a) * 40), 40)
    pegar(m, esc(img("ui/retrato_norbu.png"), 4), 356 + int((1 - a) * 40), 56)
    luz(m, 410 + int((1 - a) * 40), 130, 30, "#E8D27A", 0.5 * (0.6 + 0.4 * math.sin(t * 6)) if t > 1.5 else 0.0)
    particulas(m, t, "viento", 90)
    if t > 0.6:
        texto(m, "NORBU", 40, 56, "#E8D27A", 3, centro=False)
    texto(m, maquina("«Soltar no es perder,\nes liberar.»", t, 0.9, 22), 40, 120, "#F4F1E8", 2, centro=False, interlineado=26)
    if t > 3.0:
        texto(m, maquina("Te espero en las alturas, Avatar.", t, 3.0, 26), 40, 214, "#9AA3A8", 1, centro=False)
    return m


# ---------------------------------------------------------------- arena final
PIL = [(150, 110), (470, 110), (404, 226)]


def arena_base(t, sello=False, pilares=0, rotos=0, heroes="arriba", aura=False):
    base = fondo("fondo_arena_final")
    for i, x in enumerate((5 * 32, 8 * 32, 11 * 32, 14 * 32)):
        pegar(base, img(f"tilesets/obj_bandera_{int(t / 0.2 + i) % 3}.png"), x, 0)
    return base


def plano_09(t):
    if t < 2.0:                                   # 40-42  plano general
        base = arena_base(t)
        by = 108 + math.sin(t * 3) * 4
        pie(base, spr("norbu", "reposo", "abajo", t, 1), 320, by + 30)
        luz(base, 320, by - 8, 70, "#E8D27A", 0.35)
        for c, x, y in (("gao", 276, 276), ("ryu", 320, 262), ("nerea", 364, 276)):
            ent(base, c, "reposo", "arriba", x, y, t)
        m = camg(base, 320, 180, 1, color=(150, 140, 185), a=0.92)
        texto(m, "TRES HÉROES.", 320, 72, "#F4F1E8", 3, sombra_c="#3B3846", tem=1 if t < 0.5 else 0, t=t) if t > 0.3 else None
        if t > 1.1:
            texto(m, "UN SOLO CICLO.", 320, 112, "#E8D27A", 3, sombra_c="#7A5230")
        particulas(m, t, "viento", 50)
        return m
    if t < 4.0:                                   # 42-44  el sello
        tt = t - 2.0
        base = arena_base(t)
        by = 108 + math.sin(t * 3) * 4
        pie(base, spr("norbu", "poder", "abajo", tt, 1), 320, by + 30)
        luz(base, 320, 110, 90, "#E8D27A", 0.5)
        sell = fxt("sello", tt, 0.15, 1, True)
        pegar(base, sell, 320 - 48, 254 - 48 + 20)
        luz(base, 320, 262, 90, "#D9481E", 0.5 * ease(tt / 0.4))
        for i, (x, y) in enumerate(PIL):
            a = ease((tt - 0.4 - i * 0.18) / 0.3)
            if a > 0:
                pegar(base, img("tilesets/obj_pilar_entero.png"), x, int(y - (1 - a) * 80))
        for c, x, y in (("gao", 276, 288), ("nerea", 364, 288)):
            ent(base, c, "reposo", "arriba", x, y, t)
        ent(base, "ryu", "defensa", "arriba", 320, 270, t)
        m = camg(base, 320, 220, 2, temblor(tt, 0.85, 0.5, 5), color=(135, 125, 175), a=0.95)
        m = destello(m, "#F4F1E8", max(0, 0.5 - (tt - 0.02) * 2) if tt < 0.3 else 0)
        texto(m, "ROMPE EL SELLO", 320, 70, "#E8D27A", 3, sombra_c="#8E1B1B", tem=1.2 if tt < 0.5 else 0, t=t)
        return m
    if t < 6.0:                                   # 44-46  tres pilares, tres golpes
        tt = t - 4.0
        idx = min(2, int(tt / 0.667))
        lt = tt - idx * 0.667
        pil = ((150, 110, "gao", 126, 150), (470, 110, "nerea", 496, 150), (404, 226, "ryu", 384, 266))[idx]
        x, y, c, hx, hy = pil
        base = arena_base(t)
        roto = lt >= 0.28
        pegar(base, img("tilesets/obj_pilar_roto.png" if roto else "tilesets/obj_pilar_entero.png"), x, y)
        anterior = PIL[:idx]
        for (px, py) in anterior:
            pegar(base, img("tilesets/obj_pilar_roto.png"), px, py)
        for j, (px, py) in enumerate(PIL):
            if j > idx:
                pegar(base, img("tilesets/obj_pilar_entero.png"), px, py)
        ent(base, c, "golpe", "derecha" if c != "nerea" else "izquierda", hx - (6 if c == "nerea" else 0), hy + 40 if idx < 2 else hy, lt)
        if roto:
            pegar(base, esc(fxt("impacto", lt - 0.28, 0.06, 2), 1), x - 16, y + 18)
            luz(base, x + 16, y + 40, 70, "#E8D27A", max(0, 1 - (lt - 0.28) * 3))
        m = camg(base, x + 16, y + 50, 2, temblor(lt, 0.28, 0.35, 7), color=(135, 125, 175), a=0.95)
        m = destello(m, "#E8D27A", max(0, 0.6 - (lt - 0.28) * 3) if roto else 0)
        texto(m, ("GAO", "NEREA", "RYU")[idx], 320, 60, ("#C29A5B", "#8FD3F0", "#F28C28")[idx], 3, sombra_c="#1A1420")
        return m
    if t < 9.0:                                   # 46-49  estado Avatar
        tt = t - 6.0
        base = multiplicar(arena_base(t), (48, 44, 80), 1.0)
        luz(base, 320, 200, 230, "#E8D27A", 0.75 + 0.25 * math.sin(tt * 8))
        for k in range(-3, 4):        # rayos de luz verticales
            for yy in range(0, 340, 26):
                luz(base, 320 + k * 46, yy, 22, "#E8D27A", 0.22 * (1 - abs(k) / 4))
        by = 118 + math.sin(t * 5) * 3
        pie(base, spr("norbu", "reposo", "abajo", t, 1), 320, by + 30)
        luz(base, 320, by, 50, "#8E1B1B", 0.6)
        for c, x, y in (("gao", 250, 284), ("nerea", 390, 284)):
            ent(base, c, "poder", "arriba", x, y, t)
        elev = 16 * ease(tt / 1.0)
        aura = fxt("aura_avatar", tt, 0.08, 3, True)
        pegar(base, aura, 320 - aura.width // 2, 250 - aura.height // 2 - int(elev))
        luz(base, 320, 236 - elev, 110, "#F4F1E8", 0.8)
        pie(base, spr("ryu", "poder", "arriba", tt, 1), 320, 276 - elev)
        for k in range(4):
            a = tt * 3 + k * math.pi / 2
            bx, by2 = 320 + math.cos(a) * 58, 236 + math.sin(a) * 30 - elev
            luz(base, bx, by2, 30, ("#F28C28", "#3A86C8", "#6B8E3D", "#F4F1E8")[k], 1.0)
        zz = 1 if tt < 0.5 else 2
        m = cam(base, 320, 200 if zz == 1 else 205, zz, temblor(tt, 0, 0.6, 6))
        m = ImageEnhance.Contrast(m).enhance(1.12)
        for k in range(3):
            rr = (tt * 420 + k * 70) % 360
            onda(m, 320, 236, rr, "#E8D27A", 3, max(0.0, 1 - rr / 360) * (1 if tt < 2.5 else 0.3))
        m = destello(m, "#F4F1E8", max(0, 1.0 - tt * 3.3))
        if tt > 0.4:
            texto(m, "ESTADO AVATAR", 320, 56, "#E8D27A", 4, sombra_c="#8E1B1B", tem=1.6 if tt < 1.2 else 0, t=t)
        particulas(m, t, "brasas", 80)
        return m
    tt = t - 9.0                                  # 49-52  primer plano y destello
    m = nuevo("#100816")
    luz(m, 320, 180, 260, "#E8D27A", 0.55 + 0.25 * math.sin(tt * 9))
    luz(m, 320, 180, 160, "#F4F1E8", 0.7)
    pegar(m, esc(img("ui/ui_marco_retrato.png"), 4), 176 + int(temblor(tt, 0, 3, 3)[0]), 40)
    pegar(m, esc(img("ui/retrato_ryu.png"), 4), 192 + int(temblor(tt, 0, 3, 3)[0]), 56)
    luz(m, 278, 118, 22, "#F4F1E8", 0.9); luz(m, 354, 118, 22, "#F4F1E8", 0.9)
    r = random.Random(int(tt * 14))
    d = ImageDraw.Draw(m)
    for _ in range(3):
        x, y = r.randrange(40, 600), 30
        pts = [(x, y)]
        while y < 330:
            x += r.randrange(-18, 18); y += r.randrange(18, 38); pts.append((x, y))
        d.line(pts, fill=(244, 241, 232), width=1)
    particulas(m, t, "brasas", 80)
    texto(m, maquina("Nadie lleva el ciclo solo.", tt, 0.2, 22), 320, 296 - 8, "#F4F1E8", 2, sombra_c="#7A5230")
    a = clamp((tt - 2.2) / 0.8, 0, 1)
    return destello(m, "#F4F1E8", a * a)


# ---------------------------------------------------------------- título
def plano_10(t):
    fondo_t = cielo_titulo()
    z = 1.0
    m = fondo_t.copy()
    m = multiplicar(m, (255, 255, 255), 1.0)
    luz(m, 320, 120, 260, "#F28C28", 0.35 + 0.1 * math.sin(t * 3))
    x = 320
    # los héroes
    a = ease((t - 0.5) / 0.9)
    for c, px in (("gao", 120), ("nerea", 220), ("ryu", 320), ("tsering", 420), ("norbu", 520)):
        k = 3
        sombra(m, px, 324, 22, 5)
        pie(m, spr(c, "reposo", "abajo", t, k), px, int(326 + (1 - a) * 70))
    # título
    if t > 0.3:
        sh = temblor(t, 0.3, 0.6, 5)
        texto(m, "RYU", 320 + sh[0], 12 + sh[1], "#F28C28", 10, contorno="#1A1420", sombra_c="#8E1B1B")
        luz(m, 320, 74, 150, "#D9481E", 0.5)
    if t > 1.5:
        texto(m, "EL ÚLTIMO CICLO", 320, 124, "#F4F1E8", 3, contorno="#1A1420", sombra_c="#3B3846")
    if t > 2.8:
        texto(m, maquina("AVENTURA COOPERATIVA PARA 3 JUGADORES", t, 2.8, 36), 320, 160, "#E8D27A", 1)
        texto(m, maquina("TECLADO Y MANDO", t, 3.8, 30), 320, 174, "#C8C8C0", 1)
    if t > 5.2:
        texto(m, "Un juego de Ángelo y Nicoll", 320, 193, "#F4F1E8", 1)
    if t > 6.0:
        texto(m, "Proyecto académico inspirado en Avatar", 320, 207, "#9AA3A8", 1)
    m = destello(m, "#F4F1E8", max(0, 1 - t / 0.45))
    return m


PLANOS = [(0.0, 5.0, plano_01), (5.0, 8.5, plano_02), (8.5, 12.5, plano_03), (12.5, 17.0, plano_04), (17.0, 19.0, plano_05),
          (19.0, 31.0, plano_06), (31.0, 35.5, plano_07), (35.5, 40.0, plano_08), (40.0, 52.0, plano_09), (52.0, 60.0, plano_10)]


def cuadro(T):
    """Imagen final (1280x720) del instante T."""
    for (a, b, fn) in PLANOS:
        if a <= T < b or (T >= DUR and fn is PLANOS[-1][2]):
            t = T - a
            m = fn(t)
            break
    m = brillo(m, 0.3)
    m = vineta(m)
    m = barras(m)
    # cortes con golpe de luz en las transiciones
    for (a, b, fn) in PLANOS[1:]:
        if 0 <= T - a < 0.12:
            m = destello(m, "#F4F1E8", 0.35 * (1 - (T - a) / 0.12))
    # fundido inicial y final
    if T < 0.8:
        m = oscurecer(m, 1 - T / 0.8)
    if T > DUR - 1.8:
        m = oscurecer(m, (T - (DUR - 1.8)) / 1.8)
    return m.resize((W * 2, H * 2), Image.NEAREST)


# ================================================================== salida
def hojas():
    os.makedirs(os.path.join(SAL, "previews"), exist_ok=True)
    tiempos = [x + 0.5 for x in range(60)]
    por_hoja, cols = 15, 3
    tw, th = 427, 240
    for h in range(0, 60, por_hoja):
        ts = tiempos[h:h + por_hoja]
        filas = (len(ts) + cols - 1) // cols
        hoja = Image.new("RGB", (cols * tw, filas * th), (20, 20, 24))
        d = ImageDraw.Draw(hoja)
        for i, T in enumerate(ts):
            fr = cuadro(T).resize((tw - 4, th - 4), Image.LANCZOS)
            hoja.paste(fr, ((i % cols) * tw + 2, (i // cols) * th + 2))
            d.rectangle([(i % cols) * tw + 6, (i // cols) * th + 6, (i % cols) * tw + 52, (i // cols) * th + 22], fill=(0, 0, 0))
            d.text(((i % cols) * tw + 10, (i // cols) * th + 9), f"{T:.1f}s", fill=(255, 255, 0))
        ruta = os.path.join(SAL, "previews", f"hoja_{h // por_hoja + 1}.png")
        hoja.save(ruta)
        print(ruta)


def renderizar(salida, desde=0.0, hasta=DUR):
    audio = os.path.join(SAL, "trailer_audio.wav")
    cmd = ["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W * 2}x{H * 2}", "-r", str(FPS),
           "-i", "-", "-i", audio, "-c:v", "libx264", "-preset", "medium", "-crf", "17", "-pix_fmt", "yuv420p",
           "-c:a", "aac", "-b:a", "192k", "-shortest", "-movflags", "+faststart", salida]
    p = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    n = int(DUR * FPS)
    for i in range(n):
        p.stdin.write(cuadro(i / FPS).tobytes())
        if i % 150 == 0:
            print(f"  {i / FPS:5.1f} s", flush=True)
    p.stdin.close()
    p.wait()
    print("listo:", salida)


if __name__ == "__main__":
    os.makedirs(SAL, exist_ok=True)
    if "--hojas" in sys.argv:
        hojas()
    else:
        renderizar(os.path.join(SAL, "ryu_trailer.mp4"))
