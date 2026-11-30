/* ==========================================================================
   AURELIS - Stationary Checkerboard Canvas + Offscreen-Cached Blob Mask
   ========================================================================== */

document.addEventListener('DOMContentLoaded', () => {
    const ENABLE_CUSTOM_CURSOR = false;
    const ditherCanvas = document.getElementById('aurelis-dither-layer');
    const cursorGlow = ENABLE_CUSTOM_CURSOR ? document.getElementById('aurelis-cursor-glow') : null;
    if (!ditherCanvas && !cursorGlow) return;

    const INTERACTIVE_SELECTOR = 'button, a, select, input, .nav-item, tr[data-ip], .ip-dropdown-item, [role="button"]';
    const ctx = ditherCanvas && ditherCanvas.getContext ? ditherCanvas.getContext('2d') : null;

    const state = {
        targetX: window.innerWidth * 0.45,
        targetY: window.innerHeight * 0.35,
        flowX: window.innerWidth * 0.45,
        flowY: window.innerHeight * 0.35,
        active: false,
        rafId: null,
        time: 0,
        prevDirty: null
    };

    // 1. Pre-bake the blurred organic water-blob stamp once into an offscreen canvas
    const BLOB_W = 450;
    const BLOB_H = 300;
    const blobCanvas = document.createElement('canvas');
    blobCanvas.width = BLOB_W;
    blobCanvas.height = BLOB_H;
    const blobCtx = blobCanvas.getContext('2d');

    if (blobCtx) {
        blobCtx.save();
        blobCtx.scale(0.5, 0.5);
        if ('filter' in blobCtx) {
            blobCtx.filter = 'blur(34px)';
        }
        blobCtx.fillStyle = '#FFFFFF';
        const blobPath = new Path2D(
            'M235,175 C305,135 375,185 455,165 C535,145 625,130 685,175 ' +
            'C745,220 755,345 705,385 C655,425 615,325 545,335 C475,345 ' +
            '445,405 355,405 C265,405 185,365 175,285 C165,225 185,205 235,175 Z'
        );
        blobCtx.fill(blobPath);
        blobCtx.restore();
    }

    // 2. Pre-bake the stationary 12x12 hairline '+' checkerboard pattern
    const TILE_SIZE = 10; // Increase to 14 or 16 for wider spacing
    const LINE_WEIGHT = 0.38; // Lower (e.g. 0.5) for finer hairlines, raise (e.g. 1.0) for thicker
    const tileCanvas = document.createElement('canvas');
    tileCanvas.width = TILE_SIZE;
    tileCanvas.height = TILE_SIZE;
    const tileCtx = tileCanvas.getContext('2d');
    let ditherPattern = null;

    function buildDitherPattern() {
        if (!ctx || !tileCtx) return;
        const isLight = document.documentElement.getAttribute('data-theme') === 'light';
        const rgb = isLight ? '116, 44, 61' : '255, 255, 255';
        const dimAlpha = isLight ? 0.24 : 0.28;
        const brightAlpha = isLight ? 0.58 : 0.68;
        const halfWeight = LINE_WEIGHT * 0.5;

        tileCtx.clearRect(0, 0, TILE_SIZE, TILE_SIZE);

        const drawSmallCross = (cx, cy) => {
            tileCtx.fillStyle = `rgba(${rgb}, ${dimAlpha})`;
            tileCtx.fillRect(cx - 1.5, cy - halfWeight, 3, LINE_WEIGHT);
            tileCtx.fillRect(cx - halfWeight, cy - 1.5, LINE_WEIGHT, 3);
        };

        const drawLargeCross = (cx, cy) => {
            tileCtx.fillStyle = `rgba(${rgb}, ${brightAlpha})`;
            tileCtx.fillRect(cx - 2.5, cy - halfWeight, 5, LINE_WEIGHT);
            tileCtx.fillRect(cx - halfWeight, cy - 2.5, LINE_WEIGHT, 5);
        };

        const q1 = TILE_SIZE * 0.25;
        const q3 = TILE_SIZE * 0.75;

        // Alternating small dim '+' and large bright '+' on a hairline checkerboard
        drawSmallCross(q1, q1);
        drawLargeCross(q3, q1);
        drawLargeCross(q1, q3);
        drawSmallCross(q3, q3);

        ditherPattern = ctx.createPattern(tileCanvas, 'repeat');
    }

    function resizeDitherCanvas() {
        if (!ditherCanvas || !ctx) return;
        // Low-DPR (dpr = 1) backing store keeps per-frame composite lightweight
        ditherCanvas.width = window.innerWidth;
        ditherCanvas.height = window.innerHeight;
        state.prevDirty = null;
        buildDitherPattern();
    }

    resizeDitherCanvas();

    function isDitherEnabled() {
        const mode = document.documentElement.getAttribute('data-fx') || 'full';
        return Boolean(ditherCanvas && ctx) && mode === 'full' && !document.hidden;
    }

    function clearCanvas() {
        if (!ctx || !ditherCanvas) return;
        if (state.prevDirty) {
            ctx.clearRect(state.prevDirty.x, state.prevDirty.y, state.prevDirty.w, state.prevDirty.h);
            state.prevDirty = null;
        } else {
            ctx.clearRect(0, 0, ditherCanvas.width, ditherCanvas.height);
        }
    }

    function drawFrame(dx, dy) {
        if (!ctx || !ditherPattern) return;

        // Clear only the previous dirty region instead of wiping the full viewport
        if (state.prevDirty) {
            ctx.globalCompositeOperation = 'source-over';
            ctx.clearRect(state.prevDirty.x, state.prevDirty.y, state.prevDirty.w, state.prevDirty.h);
        }

        const baseW = Math.max(460, window.innerWidth * 0.44);
        const baseH = Math.max(320, window.innerHeight * 0.38);

        const waveW = Math.sin(state.time) * 58 + Math.cos(state.time * 1.45) * 32;
        const waveH = Math.cos(state.time * 0.9) * 44 - Math.sin(state.time * 1.3) * 26;
        const velStretchX = Math.min(110, Math.abs(dx) * 0.32);
        const velStretchY = Math.min(85, Math.abs(dy) * 0.32);

        const blobW = baseW + waveW + velStretchX;
        const blobH = baseH + waveH + velStretchY;

        const sloshX = Math.sin(state.time * 0.8) * 18;
        const sloshY = Math.cos(state.time * 0.75) * 14;

        const maskX = state.flowX + sloshX - blobW * 0.5;
        const maskY = state.flowY + sloshY - blobH * 0.5;

        const dirtyX = Math.max(0, Math.floor(maskX) - 2);
        const dirtyY = Math.max(0, Math.floor(maskY) - 2);
        const dirtyMaxX = Math.min(ditherCanvas.width, Math.ceil(maskX + blobW) + 2);
        const dirtyMaxY = Math.min(ditherCanvas.height, Math.ceil(maskY + blobH) + 2);
        const dirtyW = Math.max(0, dirtyMaxX - dirtyX);
        const dirtyH = Math.max(0, dirtyMaxY - dirtyY);

        if (dirtyW > 0 && dirtyH > 0) {
            ctx.globalCompositeOperation = 'source-over';
            ctx.drawImage(blobCanvas, maskX, maskY, blobW, blobH);

            // Mask stationary viewport-aligned crosshatch pattern inside the organic blob
            ctx.globalCompositeOperation = 'source-in';
            ctx.fillStyle = ditherPattern;
            ctx.fillRect(dirtyX, dirtyY, dirtyW, dirtyH);
            ctx.globalCompositeOperation = 'source-over';

            state.prevDirty = { x: dirtyX, y: dirtyY, w: dirtyW, h: dirtyH };
        } else {
            state.prevDirty = null;
        }
    }

    function animateBlobMask() {
        state.rafId = null;
        if (!state.active || !isDitherEnabled()) return;

        state.time += 0.022;

        const dx = state.targetX - state.flowX;
        const dy = state.targetY - state.flowY;

        if (Math.abs(dx) < 0.2 && Math.abs(dy) < 0.2) {
            state.flowX = state.targetX;
            state.flowY = state.targetY;
            drawFrame(0, 0);
            // Stop rAF once cursor settles and dx/dy converge; wakes on next pointermove
            return;
        }

        state.flowX += dx * 0.09;
        state.flowY += dy * 0.09;

        drawFrame(dx, dy);
        state.rafId = requestAnimationFrame(animateBlobMask);
    }

    function startLoop() {
        if (!state.rafId && state.active && isDitherEnabled()) {
            state.rafId = requestAnimationFrame(animateBlobMask);
        }
    }

    window.addEventListener('pointermove', (e) => {
        state.targetX = e.clientX;
        state.targetY = e.clientY;

        if (cursorGlow) {
            cursorGlow.style.transform = `translate3d(${e.clientX}px, ${e.clientY}px, 0)`;
        }

        if (!state.active) {
            state.active = true;
            state.flowX = e.clientX;
            state.flowY = e.clientY;
            if (cursorGlow) {
                document.documentElement.classList.add('has-custom-cursor');
                cursorGlow.classList.add('is-active');
            }
            if (ditherCanvas && isDitherEnabled()) {
                ditherCanvas.classList.add('is-active');
                drawFrame(0, 0);
            }
        }

        startLoop();
    }, { passive: true });

    if (cursorGlow) {
        document.addEventListener('mouseover', (e) => {
            if (!state.active) return;
            const isInteractive = e.target && e.target.closest(INTERACTIVE_SELECTOR);
            cursorGlow.classList.toggle('is-hovering', Boolean(isInteractive));
        }, { passive: true });
    }

    document.addEventListener('mouseleave', () => {
        state.active = false;
        if (state.rafId) {
            cancelAnimationFrame(state.rafId);
            state.rafId = null;
        }
        if (cursorGlow) {
            document.documentElement.classList.remove('has-custom-cursor');
            cursorGlow.classList.remove('is-active', 'is-hovering');
        }
        if (ditherCanvas) ditherCanvas.classList.remove('is-active');
    });

    document.addEventListener('visibilitychange', () => {
        if (document.hidden && state.rafId) {
            cancelAnimationFrame(state.rafId);
            state.rafId = null;
        } else if (!document.hidden && state.active) {
            startLoop();
        }
    });

    window.addEventListener('resize', () => {
        resizeDitherCanvas();
        if (state.active && isDitherEnabled()) {
            drawFrame(0, 0);
        }
    }, { passive: true });

    // Rebuild dither pattern when Light/Dark theme or FX mode toggles
    const themeObserver = new MutationObserver(() => {
        buildDitherPattern();
        if (isDitherEnabled() && state.active) {
            ditherCanvas.classList.add('is-active');
            drawFrame(0, 0);
        } else if (!isDitherEnabled()) {
            clearCanvas();
            if (ditherCanvas) ditherCanvas.classList.remove('is-active');
        }
    });
    themeObserver.observe(document.documentElement, {
        attributes: true,
        attributeFilter: ['data-theme', 'data-fx']
    });
});