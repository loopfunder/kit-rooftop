#!/usr/bin/env python3
"""
Deterministic procedural PBR texture generator for kit-rooftop.
Generates 12 cohesive weathered architectural rooftop PBR materials (512x512 seamless JPEGs:
albedo, packed metallic-roughness [R=AO, G=Roughness, B=Metallic], and OpenGL normal maps)
and writes kit/materials/manifest.json with exact SHA-256 hashes of all 36 texture files.
"""

import hashlib
import json
from pathlib import Path
import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
MAT_DIR = ROOT / "kit" / "materials"
SIZE = 512


def tileable_noise(size: int, freq: int, seed: int) -> np.ndarray:
    """Smooth periodic value noise on [0, 1] with exact wrap-around tiling."""
    rng = np.random.default_rng(seed)
    grid = rng.random((freq, freq), dtype=np.float64)
    y = np.linspace(0, freq, size, endpoint=False)
    x = np.linspace(0, freq, size, endpoint=False)
    yi = np.floor(y).astype(int)
    xi = np.floor(x).astype(int)
    yf = y - yi
    xf = x - xi
    # Quintic smoothstep
    u = xf * xf * xf * (xf * (xf * 6 - 15) + 10)
    v = yf * yf * yf * (yf * (yf * 6 - 15) + 10)

    x0 = xi % freq
    x1 = (xi + 1) % freq
    y0 = yi % freq
    y1 = (yi + 1) % freq

    g00 = grid[np.ix_(y0, x0)]
    g10 = grid[np.ix_(y0, x1)]
    g01 = grid[np.ix_(y1, x0)]
    g11 = grid[np.ix_(y1, x1)]

    nx0 = g00 * (1.0 - u[None, :]) + g10 * u[None, :]
    nx1 = g01 * (1.0 - u[None, :]) + g11 * u[None, :]
    return nx0 * (1.0 - v[:, None]) + nx1 * v[:, None]


def fbm_tileable(size: int, base_freq: int, octaves: int, seed: int, persistence: float = 0.5) -> np.ndarray:
    total = np.zeros((size, size), dtype=np.float64)
    amp = 1.0
    norm = 0.0
    freq = base_freq
    for i in range(octaves):
        total += amp * tileable_noise(size, min(freq, size // 2), seed + i * 97)
        norm += amp
        amp *= persistence
        freq *= 2
    return total / norm


def anisotropic_fbm(size: int, fx: int, fy: int, octaves: int, seed: int) -> np.ndarray:
    """Tileable stretched noise for wood grain, brushed metal, and rain streaks."""
    total = np.zeros((size, size), dtype=np.float64)
    amp = 1.0
    norm = 0.0
    for i in range(octaves):
        rng = np.random.default_rng(seed + i * 131)
        gx = max(2, min(fx * (2 ** i), size // 2))
        gy = max(2, min(fy * (2 ** i), size // 2))
        grid = rng.random((gy, gx), dtype=np.float64)
        y = np.linspace(0, gy, size, endpoint=False)
        x = np.linspace(0, gx, size, endpoint=False)
        yi = np.floor(y).astype(int)
        xi = np.floor(x).astype(int)
        yf = y - yi
        xf = x - xi
        u = xf * xf * (3 - 2 * xf)
        v = yf * yf * (3 - 2 * yf)
        g00 = grid[np.ix_(yi % gy, xi % gx)]
        g10 = grid[np.ix_(yi % gy, (xi + 1) % gx)]
        g01 = grid[np.ix_((yi + 1) % gy, xi % gx)]
        g11 = grid[np.ix_((yi + 1) % gy, (xi + 1) % gx)]
        nx0 = g00 * (1.0 - u[None, :]) + g10 * u[None, :]
        nx1 = g01 * (1.0 - u[None, :]) + g11 * u[None, :]
        total += amp * (nx0 * (1.0 - v[:, None]) + nx1 * v[:, None])
        norm += amp
        amp *= 0.55
    return total / norm


def tileable_voronoi(size: int, cells: int, seed: int):
    """Periodic Voronoi returning (cell_id_value [0..1], edge_dist)."""
    rng = np.random.default_rng(seed)
    pts_x = (np.arange(cells)[None, :] + rng.uniform(0.15, 0.85, (cells, cells))) / cells
    pts_y = (np.arange(cells)[:, None] + rng.uniform(0.15, 0.85, (cells, cells))) / cells
    vals = rng.random((cells, cells))

    yy, xx = np.mgrid[0:size, 0:size] / float(size)
    cy = np.floor(yy * cells).astype(int)
    cx = np.floor(xx * cells).astype(int)

    d1 = np.full((size, size), 1e9, dtype=np.float64)
    d2 = np.full((size, size), 1e9, dtype=np.float64)
    best_val = np.zeros((size, size), dtype=np.float64)

    for dy in (-1, 0, 1):
        for dx in (-1, 0, 1):
            ny = (cy + dy) % cells
            nx = (cx + dx) % cells
            px = pts_x[ny, nx]
            py = pts_y[ny, nx]
            ddx = xx - px
            ddx -= np.round(ddx)
            ddy = yy - py
            ddy -= np.round(ddy)
            dist = np.sqrt(ddx * ddx + ddy * ddy) * cells
            closer = dist < d1
            second = (~closer) & (dist < d2)
            d2 = np.where(closer, d1, np.where(second, dist, d2))
            d1 = np.where(closer, dist, d1)
            best_val = np.where(closer, vals[ny, nx], best_val)

    return best_val, np.clip(d2 - d1, 0.0, 1.0)


def height_to_normal(height: np.ndarray, strength: float = 2.5) -> np.ndarray:
    """Compute tileable tangent-space OpenGL normal map (RGB uint8) from height [0..1]."""
    h = height.astype(np.float64)
    # Periodic Sobel derivatives
    dx = (
        np.roll(np.roll(h, -1, axis=1), -1, axis=0)
        + 2.0 * np.roll(h, -1, axis=1)
        + np.roll(np.roll(h, -1, axis=1), 1, axis=0)
        - np.roll(np.roll(h, 1, axis=1), -1, axis=0)
        - 2.0 * np.roll(h, 1, axis=1)
        - np.roll(np.roll(h, 1, axis=1), 1, axis=0)
    ) * (strength * 0.25)
    dy = (
        np.roll(np.roll(h, -1, axis=0), -1, axis=1)
        + 2.0 * np.roll(h, -1, axis=0)
        + np.roll(np.roll(h, -1, axis=0), 1, axis=1)
        - np.roll(np.roll(h, 1, axis=0), -1, axis=1)
        - 2.0 * np.roll(h, 1, axis=0)
        - np.roll(np.roll(h, 1, axis=0), 1, axis=1)
    ) * (strength * 0.25)

    nx = -dx
    ny = dy  # OpenGL +Y up in image coords (row 0 is top)
    nz = np.ones_like(h)
    inv_len = 1.0 / np.sqrt(nx * nx + ny * ny + nz * nz)
    nx *= inv_len
    ny *= inv_len
    nz *= inv_len

    rgb = np.stack([(nx * 0.5 + 0.5), (ny * 0.5 + 0.5), (nz * 0.5 + 0.5)], axis=-1)
    return np.clip(np.round(rgb * 255.0), 0, 255).astype(np.uint8)


def pack_mr(ao: np.ndarray, rough: np.ndarray, metal: np.ndarray) -> np.ndarray:
    """Pack glTF ORM texture: R=AO, G=Roughness, B=Metallic."""
    rgb = np.stack([np.clip(ao, 0.0, 1.0), np.clip(rough, 0.0, 1.0), np.clip(metal, 0.0, 1.0)], axis=-1)
    return np.clip(np.round(rgb * 255.0), 0, 255).astype(np.uint8)


def to_rgb_u8(arr: np.ndarray) -> np.ndarray:
    return np.clip(np.round(arr * 255.0), 0, 255).astype(np.uint8)


def lerp_color(t: np.ndarray, c0, c1) -> np.ndarray:
    t3 = np.clip(t, 0.0, 1.0)[..., None]
    return np.array(c0, dtype=np.float64) * (1.0 - t3) + np.array(c1, dtype=np.float64) * t3


# ---------------------------------------------------------------------------
# 12 Cohesive Weathered Architectural Rooftop Materials
# ---------------------------------------------------------------------------

def gen_weathered_cedar():
    yy, xx = np.mgrid[0:SIZE, 0:SIZE] / float(SIZE)
    planks = 6
    plank_idx = np.floor(yy * planks).astype(int)
    plank_v = (yy * planks) % 1.0

    # Per-plank offset & tone
    rng = np.random.default_rng(101)
    p_tone = rng.uniform(-0.08, 0.08, planks)[plank_idx]
    p_shift = rng.uniform(0.0, 1.0, planks)[plank_idx]

    # Wood grain + subtle rings
    grain = anisotropic_fbm(SIZE, 4, 36, 5, seed=102)
    warp = fbm_tileable(SIZE, 4, 3, seed=103) * 0.14
    rings = 0.5 + 0.5 * np.sin((yy * 28.0 + warp * 12.0 + p_shift * 6.283) * np.pi)
    fine = anisotropic_fbm(SIZE, 8, 96, 3, seed=104)

    # Plank seams (chamfered dark joints)
    seam_dist = np.minimum(plank_v, 1.0 - plank_v)
    seam_mask = np.clip(seam_dist / 0.045, 0.0, 1.0)
    seam_smooth = seam_mask * seam_mask * (3.0 - 2.0 * seam_mask)

    # Weathering silver-grey flecks along grain
    weather = np.clip((fbm_tileable(SIZE, 6, 4, seed=105) - 0.58) * 2.4, 0.0, 0.35)

    wood_val = np.clip(0.50 * grain + 0.25 * rings + 0.25 * fine + p_tone, 0.0, 1.0)
    base = lerp_color(wood_val, (0.28, 0.15, 0.08), (0.54, 0.32, 0.17))
    # Subtle weathered silver drift
    silver = np.array([0.42, 0.39, 0.36])
    albedo = base * (1.0 - weather[..., None]) + silver * weather[..., None]
    # Darken plank grooves
    albedo *= (0.35 + 0.65 * seam_smooth[..., None])

    height = seam_smooth * (0.65 + 0.22 * grain + 0.13 * fine)
    rough = np.clip(0.58 + 0.20 * (1.0 - grain) + 0.12 * (1.0 - seam_smooth), 0.48, 0.88)
    metal = np.zeros((SIZE, SIZE))
    ao = 0.55 + 0.45 * seam_smooth

    return to_rgb_u8(albedo), pack_mr(ao, rough, metal), height_to_normal(height, strength=3.4), {}


def gen_galvanized_steel():
    # Spangled crystalline zinc flakes via multi-scale Voronoi + subtle rain streaks
    v1, e1 = tileable_voronoi(SIZE, 18, seed=201)
    v2, e2 = tileable_voronoi(SIZE, 36, seed=202)
    spangle = 0.65 * v1 + 0.35 * v2
    streaks = anisotropic_fbm(SIZE, 14, 3, 4, seed=203)
    grime = fbm_tileable(SIZE, 6, 4, seed=204)

    # Realistic spangled zinc steel (not too bright, realistic grey-steel)
    val = np.clip(0.42 + 0.24 * spangle + 0.10 * (streaks - 0.5) - 0.10 * np.clip(grime - 0.55, 0, 1), 0.28, 0.72)
    albedo = np.stack([val * 0.96, val * 0.99, val * 1.03], axis=-1)
    # Slight dull oxidation patches
    ox = np.clip((grime - 0.62) * 2.2, 0.0, 0.45)
    albedo = albedo * (1.0 - ox[..., None]) + np.array([0.38, 0.39, 0.37]) * ox[..., None]

    rough = np.clip(0.30 + 0.20 * (1.0 - spangle) + 0.22 * ox, 0.24, 0.68)
    metal = np.clip(0.90 - 0.30 * ox, 0.55, 0.94)
    height = 0.50 + 0.20 * spangle + 0.15 * np.clip(e1 * 3.0, 0, 1) + 0.15 * streaks
    ao = 0.85 + 0.15 * np.clip(e1 * 2.5, 0, 1)

    return to_rgb_u8(albedo), pack_mr(ao, rough, metal), height_to_normal(height, strength=1.8), {}


def gen_aged_red_brick():
    yy, xx = np.mgrid[0:SIZE, 0:SIZE] / float(SIZE)
    rows = 8
    cols = 4
    row_i = np.floor(yy * rows).astype(int)
    row_f = (yy * rows) % 1.0
    x_shift = (xx * cols + 0.5 * (row_i % 2)) % cols
    col_i = np.floor(x_shift).astype(int)
    col_f = x_shift % 1.0

    # Mortar joint thickness
    m_y = 0.095
    m_x = 0.048
    # Slightly irregular brick edges via noise
    edge_n = (fbm_tileable(SIZE, 16, 3, seed=301) - 0.5) * 0.025
    by = np.minimum(row_f, 1.0 - row_f) + edge_n
    bx = np.minimum(col_f, 1.0 - col_f) + edge_n * 0.6
    mask_y = np.clip((by - m_y * 0.5) / 0.035, 0.0, 1.0)
    mask_x = np.clip((bx - m_x * 0.5) / 0.022, 0.0, 1.0)
    brick_mask = mask_y * mask_x

    rng = np.random.default_rng(302)
    b_hue = rng.random((rows, cols))[row_i % rows, col_i % cols]
    b_dark = rng.uniform(0.68, 1.05, (rows, cols))[row_i % rows, col_i % cols]

    grain = fbm_tileable(SIZE, 12, 5, seed=303)
    soot = np.clip((fbm_tileable(SIZE, 4, 4, seed=304) - 0.52) * 1.8, 0.0, 0.55)

    # Rich urban kiln-fired red/brown/clinker brick palette
    c_brick = lerp_color(b_hue, (0.36, 0.14, 0.10), (0.56, 0.23, 0.15))
    c_brick *= (0.78 + 0.35 * grain[..., None]) * b_dark[..., None]
    # Dark soot / urban weathering
    c_brick = c_brick * (1.0 - soot[..., None] * 0.55) + np.array([0.16, 0.14, 0.13]) * (soot[..., None] * 0.55)

    # Recessed lime-ash mortar
    c_mortar = lerp_color(grain, (0.36, 0.34, 0.31), (0.50, 0.47, 0.43))
    albedo = c_mortar * (1.0 - brick_mask[..., None]) + c_brick * brick_mask[..., None]

    height = 0.15 * grain + 0.72 * brick_mask + 0.13 * brick_mask * grain
    rough = np.clip(0.74 + 0.16 * (1.0 - brick_mask) + 0.08 * (1.0 - grain), 0.68, 0.94)
    metal = np.zeros((SIZE, SIZE))
    ao = 0.50 + 0.50 * brick_mask

    return to_rgb_u8(albedo), pack_mr(ao, rough, metal), height_to_normal(height, strength=5.0), {}


def gen_cast_iron_dark():
    pit = fbm_tileable(SIZE, 24, 5, seed=401)
    macro = fbm_tileable(SIZE, 5, 4, seed=402)
    fine = fbm_tileable(SIZE, 64, 3, seed=403)

    # Matte charcoal wrought/cast iron with faint graphite highlights & micro-rust in pits
    val = 0.11 + 0.09 * macro + 0.05 * pit
    albedo = np.stack([val * 0.98, val * 1.00, val * 1.06], axis=-1)
    rust = np.clip((0.36 - pit) * 3.2 * macro, 0.0, 0.35)
    albedo = albedo * (1.0 - rust[..., None]) + np.array([0.28, 0.14, 0.08]) * rust[..., None]

    rough = np.clip(0.46 + 0.18 * (1.0 - macro) + 0.22 * rust, 0.40, 0.80)
    metal = np.clip(0.88 - 0.45 * rust, 0.45, 0.92)
    height = 0.45 * macro + 0.35 * pit + 0.20 * fine
    ao = 0.78 + 0.22 * pit

    return to_rgb_u8(albedo), pack_mr(ao, rough, metal), height_to_normal(height, strength=2.6), {}


def gen_limestone_coping():
    sed = anisotropic_fbm(SIZE, 4, 16, 4, seed=501)
    grain = fbm_tileable(SIZE, 16, 5, seed=502)
    speck = fbm_tileable(SIZE, 64, 3, seed=503)
    stain = np.clip((fbm_tileable(SIZE, 3, 4, seed=504) - 0.55) * 1.6, 0.0, 0.35)

    t = np.clip(0.45 * sed + 0.35 * grain + 0.20 * speck, 0.0, 1.0)
    albedo = lerp_color(t, (0.50, 0.48, 0.43), (0.72, 0.69, 0.62))
    # Subtle weathered rain darkening
    albedo = albedo * (1.0 - stain[..., None] * 0.35) + np.array([0.36, 0.35, 0.32]) * (stain[..., None] * 0.35)

    rough = np.clip(0.64 + 0.18 * (1.0 - sed) + 0.08 * stain, 0.56, 0.88)
    metal = np.zeros((SIZE, SIZE))
    height = 0.45 * sed + 0.35 * grain + 0.20 * speck
    ao = 0.82 + 0.18 * grain

    return to_rgb_u8(albedo), pack_mr(ao, rough, metal), height_to_normal(height, strength=2.4), {}


def gen_oxidized_copper():
    # Standing-seam oxidized architectural copper with authentic verdigris patina runs
    yy, xx = np.mgrid[0:SIZE, 0:SIZE] / float(SIZE)
    streaks = anisotropic_fbm(SIZE, 14, 3, 5, seed=601)
    blotch = fbm_tileable(SIZE, 5, 5, seed=602)
    fine = fbm_tileable(SIZE, 32, 3, seed=603)

    # Subtle vertical standing-seam ribs every 1/4 tile
    seam_x = (xx * 4.0) % 1.0
    rib = np.exp(-((np.minimum(seam_x, 1.0 - seam_x) / 0.028) ** 2))

    # Verdigris mask strongest along streaks and ribs
    patina = np.clip((0.55 * streaks + 0.45 * blotch + 0.22 * rib - 0.46) * 2.6, 0.0, 1.0)

    c_bronze = lerp_color(0.6 * fine + 0.4 * blotch, (0.24, 0.15, 0.10), (0.44, 0.28, 0.18))
    c_verdigris = lerp_color(0.5 * streaks + 0.5 * fine, (0.22, 0.42, 0.36), (0.38, 0.59, 0.51))
    albedo = c_bronze * (1.0 - patina[..., None]) + c_verdigris * patina[..., None]

    # Dual-phase physically based metallic/roughness
    metal = np.clip(0.86 * (1.0 - patina) + 0.14 * patina, 0.12, 0.90)
    rough = np.clip(0.34 * (1.0 - patina) + 0.76 * patina + 0.06 * fine, 0.28, 0.86)
    height = 0.50 + 0.26 * rib + 0.14 * patina + 0.10 * fine
    ao = 0.80 + 0.20 * (1.0 - rib * 0.4)

    return to_rgb_u8(albedo), pack_mr(ao, rough, metal), height_to_normal(height, strength=3.0), {}


def gen_roof_membrane_slate():
    yy, xx = np.mgrid[0:SIZE, 0:SIZE] / float(SIZE)
    granule = fbm_tileable(SIZE, 48, 4, seed=701)
    macro = fbm_tileable(SIZE, 4, 4, seed=702)
    fine = fbm_tileable(SIZE, 128, 2, seed=703)

    # Architectural bitumen lap seam across tile
    lap = np.clip(1.0 - np.abs(yy - 0.5) / 0.015, 0.0, 1.0)
    step = (yy > 0.5).astype(np.float64) * 0.12

    val = 0.14 + 0.08 * macro + 0.06 * granule + 0.04 * fine - 0.03 * lap
    albedo = np.stack([val * 0.96, val * 0.99, val * 1.06], axis=-1)

    rough = np.clip(0.74 + 0.14 * (1.0 - fine) - 0.08 * lap, 0.64, 0.92)
    metal = np.full((SIZE, SIZE), 0.04)
    height = 0.40 * granule + 0.35 * fine + 0.15 * macro + step
    ao = 0.82 + 0.18 * (1.0 - lap * 0.5)

    return to_rgb_u8(albedo), pack_mr(ao, rough, metal), height_to_normal(height, strength=3.2), {}


def gen_brushed_aluminum():
    brush = anisotropic_fbm(SIZE, 3, 64, 4, seed=801)
    fine = anisotropic_fbm(SIZE, 6, 128, 3, seed=802)
    macro = fbm_tileable(SIZE, 4, 3, seed=803)

    val = np.clip(0.60 + 0.14 * brush + 0.06 * fine + 0.05 * (macro - 0.5), 0.48, 0.82)
    albedo = np.stack([val * 0.97, val * 0.99, val * 1.03], axis=-1)

    rough = np.clip(0.24 + 0.14 * (1.0 - brush) + 0.04 * (1.0 - fine), 0.20, 0.42)
    metal = np.full((SIZE, SIZE), 0.93)
    height = 0.55 * brush + 0.35 * fine + 0.10 * macro
    ao = np.full((SIZE, SIZE), 0.95)

    return to_rgb_u8(albedo), pack_mr(ao, rough, metal), height_to_normal(height, strength=1.4), {}


def gen_terracotta_clay():
    yy, xx = np.mgrid[0:SIZE, 0:SIZE] / float(SIZE)
    striations = anisotropic_fbm(SIZE, 4, 48, 4, seed=901)
    mottle = fbm_tileable(SIZE, 8, 5, seed=902)
    fine = fbm_tileable(SIZE, 48, 3, seed=903)
    efflor = np.clip((fbm_tileable(SIZE, 14, 4, seed=904) - 0.64) * 2.2, 0.0, 0.22) * striations

    t = np.clip(0.50 * mottle + 0.30 * striations + 0.20 * fine, 0.0, 1.0)
    albedo = lerp_color(t, (0.46, 0.20, 0.12), (0.68, 0.34, 0.20))
    # Subtle feathery mineral salt efflorescence
    albedo = albedo * (1.0 - efflor[..., None]) + np.array([0.74, 0.68, 0.61]) * efflor[..., None]

    rough = np.clip(0.68 + 0.16 * (1.0 - mottle) + 0.08 * efflor, 0.60, 0.88)
    metal = np.zeros((SIZE, SIZE))
    height = 0.40 * striations + 0.35 * mottle + 0.25 * fine
    ao = 0.82 + 0.18 * mottle

    return to_rgb_u8(albedo), pack_mr(ao, rough, metal), height_to_normal(height, strength=2.6), {}


def gen_dark_soil_foliage():
    # Layered organic botanical evergreen foliage (no polygonal Voronoi grid lines)
    macro = fbm_tileable(SIZE, 5, 4, seed=1001)
    mid = fbm_tileable(SIZE, 18, 4, seed=1002)
    fine = fbm_tileable(SIZE, 48, 3, seed=1003)
    vein1 = anisotropic_fbm(SIZE, 28, 12, 4, seed=1004)
    vein2 = anisotropic_fbm(SIZE, 12, 28, 4, seed=1005)

    canopy = np.clip(0.32 * macro + 0.28 * mid + 0.20 * vein1 + 0.20 * vein2, 0.0, 1.0)
    leaf_h = np.clip(0.45 * canopy + 0.35 * fine + 0.20 * np.maximum(vein1, vein2), 0.0, 1.0)

    c_shadow = (0.07, 0.12, 0.06)
    c_mid = (0.14, 0.24, 0.11)
    c_tip = (0.24, 0.35, 0.16)
    albedo = np.where(
        canopy[..., None] < 0.52,
        lerp_color(canopy / 0.52, c_shadow, c_mid),
        lerp_color((canopy - 0.52) / 0.48, c_mid, c_tip),
    )
    # Subtle warm cedar-humus flecks in deepest crevices
    humus = np.clip((0.30 - macro) * 2.5, 0.0, 0.35)
    albedo = albedo * (1.0 - humus[..., None]) + np.array([0.14, 0.10, 0.07]) * humus[..., None]

    rough = np.clip(0.58 + 0.24 * (1.0 - leaf_h), 0.48, 0.86)
    metal = np.zeros((SIZE, SIZE))
    ao = 0.48 + 0.52 * canopy

    return to_rgb_u8(albedo), pack_mr(ao, rough, metal), height_to_normal(leaf_h, strength=3.6), {}


def gen_frosted_skylight_glass():
    yy, xx = np.mgrid[0:SIZE, 0:SIZE] / float(SIZE)
    frost = fbm_tileable(SIZE, 32, 4, seed=1101)
    dust = fbm_tileable(SIZE, 5, 4, seed=1102)

    # Subtle architectural wire-glass diamond mesh embedded inside frosted glass
    u = ((xx + yy) * 10.0) % 1.0
    v = ((xx - yy) * 10.0) % 1.0
    wire = np.maximum(
        np.exp(-((np.minimum(u, 1.0 - u) / 0.025) ** 2)),
        np.exp(-((np.minimum(v, 1.0 - v) / 0.025) ** 2)),
    ) * 0.45

    base = lerp_color(0.55 * frost + 0.45 * dust, (0.34, 0.42, 0.47), (0.48, 0.57, 0.62))
    albedo = base * (1.0 - wire[..., None] * 0.45) + np.array([0.16, 0.18, 0.20]) * (wire[..., None] * 0.45)

    rough = np.clip(0.18 + 0.14 * frost + 0.10 * dust, 0.14, 0.38)
    metal = np.clip(0.06 + 0.25 * wire, 0.05, 0.35)
    height = 0.50 + 0.30 * frost + 0.20 * wire
    ao = np.full((SIZE, SIZE), 0.95)

    extra = {
        "clearcoat": 1.0,
        "clearcoat_roughness": 0.08,
    }
    return to_rgb_u8(albedo), pack_mr(ao, rough, metal), height_to_normal(height, strength=1.5), extra


def gen_warm_lantern_glow():
    yy, xx = np.mgrid[0:SIZE, 0:SIZE] / float(SIZE)
    # Ribbed architectural Fresnel lantern glass
    flute = 0.5 + 0.5 * np.cos(xx * 24.0 * 2.0 * np.pi)
    warmth = fbm_tileable(SIZE, 8, 3, seed=1201)

    t = np.clip(0.55 * flute + 0.45 * warmth, 0.0, 1.0)
    albedo = lerp_color(t, (0.85, 0.55, 0.22), (1.00, 0.84, 0.52))

    rough = np.clip(0.18 + 0.12 * (1.0 - flute), 0.14, 0.34)
    metal = np.zeros((SIZE, SIZE))
    height = 0.65 * flute + 0.35 * warmth
    ao = np.full((SIZE, SIZE), 1.0)

    extra = {
        "emissive_color": [1.0, 0.72, 0.34],
        "emissive_strength": 3.2,
    }
    return to_rgb_u8(albedo), pack_mr(ao, rough, metal), height_to_normal(height, strength=2.4), extra


GENERATORS = [
    ("weathered_cedar", "Weathered Oiled Cedar Planks", gen_weathered_cedar),
    ("galvanized_steel", "Spangled Galvanized HVAC Steel", gen_galvanized_steel),
    ("aged_red_brick", "Aged Urban Rooftop Red Brick", gen_aged_red_brick),
    ("cast_iron_dark", "Matte Charcoal Cast Iron", gen_cast_iron_dark),
    ("limestone_coping", "Honed Architectural Limestone Coping", gen_limestone_coping),
    ("oxidized_copper", "Aged Verdigris-Patina Copper Flashing", gen_oxidized_copper),
    ("roof_membrane_slate", "Dark Bitumen Slate Roof Membrane", gen_roof_membrane_slate),
    ("brushed_aluminum", "Satin Brushed Architectural Aluminum", gen_brushed_aluminum),
    ("terracotta_clay", "Kiln-Fired Terracotta Planter Ceramic", gen_terracotta_clay),
    ("dark_soil_foliage", "Rich Botanical Evergreen Foliage & Humus", gen_dark_soil_foliage),
    ("frosted_skylight_glass", "Frosted Architectural Wire-Mesh Skylight Glass", gen_frosted_skylight_glass),
    ("warm_lantern_glow", "Warm Tungsten Ribbed Lantern Glass", gen_warm_lantern_glow),
]


def save_jpeg_and_hash(arr: np.ndarray, path: Path, quality: int = 86, subsampling: int = 0):
    img = Image.fromarray(arr, mode="RGB")
    img.save(path, format="JPEG", quality=quality, subsampling=subsampling, optimize=True)
    raw = path.read_bytes()
    return {
        "file": path.name,
        "mime": "image/jpeg",
        "width": SIZE,
        "height": SIZE,
        "bytes": len(raw),
        "sha256": hashlib.sha256(raw).hexdigest(),
    }


def main():
    MAT_DIR.mkdir(parents=True, exist_ok=True)
    materials_out = {}
    allowed_hashes = {}

    for mat_id, title, fn in GENERATORS:
        albedo, mr, normal, extra = fn()
        rec_alb = save_jpeg_and_hash(albedo, MAT_DIR / f"{mat_id}_albedo.jpg", quality=86, subsampling=0)
        rec_mr = save_jpeg_and_hash(mr, MAT_DIR / f"{mat_id}_mr.jpg", quality=86, subsampling=0)
        rec_nrm = save_jpeg_and_hash(normal, MAT_DIR / f"{mat_id}_normal.jpg", quality=86, subsampling=0)

        materials_out[mat_id] = {
            "id": mat_id,
            "title": title,
            "textures": {
                "albedo": rec_alb,
                "metallic_roughness": rec_mr,
                "normal": rec_nrm,
            },
            "properties": extra,
        }
        for role, rec in [("albedo", rec_alb), ("metallic_roughness", rec_mr), ("normal", rec_nrm)]:
            allowed_hashes[rec["sha256"]] = {
                "material": mat_id,
                "role": role,
                "file": rec["file"],
                "bytes": rec["bytes"],
            }

    manifest = {
        "kit": "kit-rooftop",
        "version": 1,
        "licence": "CC0-1.0",
        "material_count": len(materials_out),
        "texture_count": len(allowed_hashes),
        "materials": materials_out,
        "allowed_sha256": allowed_hashes,
    }
    manifest_path = MAT_DIR / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    total_kb = sum(v["bytes"] for v in allowed_hashes.values()) / 1024.0
    print(f"Generated {len(materials_out)} materials ({len(allowed_hashes)} JPEGs, {total_kb:.1f} KiB total) -> {manifest_path}")


if __name__ == "__main__":
    main()
