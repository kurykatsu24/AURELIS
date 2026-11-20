/* ==========================================================================
   AURELIS - Cursor-Following Water-Blob Dither Mask & Vector Cursor Controller
   ========================================================================== */

document.addEventListener('DOMContentLoaded', () => {
    const ditherLayer = document.getElementById('aurelis-dither-layer');
    const cursorGlow = document.getElementById('aurelis-cursor-glow');
    if (!cursorGlow) return;

    const INTERACTIVE_SELECTOR = 'button, a, select, input, .nav-item, tr[data-ip], .ip-dropdown-item, [role="button"]';

    const state = {
        targetX: window.innerWidth * 0.45,
        targetY: window.innerHeight * 0.35,
        flowX: window.innerWidth * 0.45,
        flowY: window.innerHeight * 0.35,
        active: false,
        rafId: null,
        time: 0
    };

    function isDitherEnabled() {
        const mode = document.documentElement.getAttribute('data-fx') || 'full';
        return Boolean(ditherLayer) && mode === 'full' && !document.hidden;
    }

    function animateBlobMask() {
        state.rafId = null;
        if (!state.active || !isDitherEnabled()) return;

        state.time += 0.022;

        // Smooth fluid trailing lag behind the cursor
        const dx = state.targetX - state.flowX;
        const dy = state.targetY - state.flowY;
        state.flowX += dx * 0.09;
        state.flowY += dy * 0.09;

        // Organic water-blob stretch (undulates + elongates along movement direction)
        const baseW = Math.max(460, window.innerWidth * 0.44);
        const baseH = Math.max(320, window.innerHeight * 0.38);

        const waveW = Math.sin(state.time) * 58 + Math.cos(state.time * 1.45) * 32;
        const waveH = Math.cos(state.time * 0.9) * 44 - Math.sin(state.time * 1.3) * 26;
        const velStretchX = Math.min(110, Math.abs(dx) * 0.32);
        const velStretchY = Math.min(85, Math.abs(dy) * 0.32);

        const blobW = baseW + waveW + velStretchX;
        const blobH = baseH + waveH + velStretchY;

        // Slight organic offset so the water blob sloshes naturally around the pointer
        const sloshX = Math.sin(state.time * 0.8) * 18;
        const sloshY = Math.cos(state.time * 0.75) * 14;

        const maskX = (state.flowX + sloshX - blobW * 0.5).toFixed(1);
        const maskY = (state.flowY + sloshY - blobH * 0.5).toFixed(1);

        // Move & stretch ONLY the mask — the crosshatched background stays locked in place
        ditherLayer.style.webkitMaskSize = `${blobW.toFixed(1)}px ${blobH.toFixed(1)}px`;
        ditherLayer.style.maskSize = `${blobW.toFixed(1)}px ${blobH.toFixed(1)}px`;
        ditherLayer.style.webkitMaskPosition = `${maskX}px ${maskY}px`;
        ditherLayer.style.maskPosition = `${maskX}px ${maskY}px`;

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

        cursorGlow.style.transform = `translate3d(${e.clientX}px, ${e.clientY}px, 0)`;

        if (!state.active) {
            state.active = true;
            state.flowX = e.clientX;
            state.flowY = e.clientY;
            document.documentElement.classList.add('has-custom-cursor');
            cursorGlow.classList.add('is-active');
            if (ditherLayer && isDitherEnabled()) {
                ditherLayer.classList.add('is-active');
            }
        }

        startLoop();
    }, { passive: true });

    document.addEventListener('mouseover', (e) => {
        if (!state.active) return;
        const isInteractive = e.target && e.target.closest(INTERACTIVE_SELECTOR);
        cursorGlow.classList.toggle('is-hovering', Boolean(isInteractive));
    }, { passive: true });

    document.addEventListener('mouseleave', () => {
        state.active = false;
        document.documentElement.classList.remove('has-custom-cursor');
        cursorGlow.classList.remove('is-active', 'is-hovering');
        if (ditherLayer) ditherLayer.classList.remove('is-active');
    });

    document.addEventListener('visibilitychange', () => {
        if (!document.hidden && state.active) {
            startLoop();
        }
    });
});