/* ==========================================================================
   AURELIS - 60fps Organic Dithered Flow Path & Cursor Glow Controller
   ========================================================================== */

document.addEventListener('DOMContentLoaded', () => {
    const ditherCanvas = document.getElementById('aurelis-dither-canvas');
    const cursorGlow = document.getElementById('aurelis-cursor-glow');
    if (!ditherCanvas || !cursorGlow) return;

    const ctx = ditherCanvas.getContext('2d');

    // Offscreen mask canvas (blurred organic shape) + crisp Bayer dither pattern
    const maskCanvas = document.createElement('canvas');
    const maskCtx = maskCanvas.getContext('2d');
    let ditherPattern = null;

    let width = (ditherCanvas.width = maskCanvas.width = window.innerWidth);
    let height = (ditherCanvas.height = maskCanvas.height = window.innerHeight);

    // Pointer tracking with smooth trailing flow
    const pointer = {
        targetX: width * 0.5,
        targetY: height * 0.5,
        flowX: width * 0.5,
        flowY: height * 0.5,
        active: false
    };

    // Build crisp 4x4 Bayer ordered dither tile at ~80% white opacity
    function rebuildDitherPattern() {
        const styles = getComputedStyle(document.documentElement);
        const dotColor = styles.getPropertyValue('--dither-color').trim() || '#ffffff';
        const maxOpacity = parseFloat(styles.getPropertyValue('--dither-max-opacity')) || 0.8;

        const tileSize = 16; // 4x4 matrix scaled 2x2px per pixel for clean visibility
        const tile = document.createElement('canvas');
        tile.width = tileSize;
        tile.height = tileSize;
        const tCtx = tile.getContext('2d');

        // Classic 4x4 Bayer threshold matrix (0..15)
        const bayer4x4 = [
            [0, 8, 2, 10],
            [12, 4, 14, 6],
            [3, 11, 1, 9],
            [15, 7, 13, 5]
        ];

        tCtx.fillStyle = dotColor;
        const step = 2;
        for (let y = 0; y < tileSize; y += step) {
            for (let x = 0; x < tileSize; x += step) {
                const bx = (x / step) % 4;
                const by = (y / step) % 4;
                const threshold = bayer4x4[by][bx] / 16;

                // Keep sparse, airy tech-noir dither density while honoring ~80% dot opacity
                if (threshold < 0.48) {
                    tCtx.globalAlpha = maxOpacity * (1 - threshold * 0.35);
                    tCtx.fillRect(x, y, 1.5, 1.5);
                }
            }
        }

        ditherPattern = ctx.createPattern(tile, 'repeat');
    }

    rebuildDitherPattern();

    // Sync pattern color automatically when Dark/Light theme toggles
    const themeObserver = new MutationObserver(() => rebuildDitherPattern());
    themeObserver.observe(document.documentElement, {
        attributes: true,
        attributeFilter: ['data-theme']
    });

    window.addEventListener('resize', () => {
        width = ditherCanvas.width = maskCanvas.width = window.innerWidth;
        height = ditherCanvas.height = maskCanvas.height = window.innerHeight;
    });

    window.addEventListener('pointermove', (e) => {
        pointer.targetX = e.clientX;
        pointer.targetY = e.clientY;

        // Anchor SVG arrow tip directly to (clientX, clientY)
        cursorGlow.style.transform = `translate3d(${e.clientX}px, ${e.clientY}px, 0)`;

        // Subtle glow intensification over interactive controls
        const isInteractive = e.target && e.target.closest('button, a, select, input, .nav-item, tr[data-ip], [role="button"]');
        cursorGlow.classList.toggle('is-hovering', Boolean(isInteractive));

        if (!pointer.active) {
            pointer.active = true;
            pointer.flowX = e.clientX;
            pointer.flowY = e.clientY;
            document.documentElement.classList.add('has-custom-cursor');
            ditherCanvas.classList.add('is-active');
            cursorGlow.classList.add('is-active');
        }
    }, { passive: true });

    document.addEventListener('mouseleave', () => {
        pointer.active = false;
        document.documentElement.classList.remove('has-custom-cursor');
        ditherCanvas.classList.remove('is-active');
        cursorGlow.classList.remove('is-active', 'is-hovering');
    });

    // Organic flowing irregular mask + crisp dither composite loop
    let time = 0;
    function render() {
        time += 0.018;

        if (pointer.active) {
            // Smooth fluid lag so the dither path flows organically behind cursor movement
            pointer.flowX += (pointer.targetX - pointer.flowX) * 0.09;
            pointer.flowY += (pointer.targetY - pointer.flowY) * 0.09;

            // Radius ~35-42% of smaller viewport dimension
            const baseRadius = Math.min(width, height) * 0.38;

            // 1. Draw feathered, blurred irregular organic blob onto offscreen maskCanvas
            maskCtx.clearRect(0, 0, width, height);
            maskCtx.save();
            maskCtx.filter = 'blur(80px)'; // Layer Blur soft edges

            const grad = maskCtx.createRadialGradient(
                pointer.flowX, pointer.flowY, baseRadius * 0.08,
                pointer.flowX, pointer.flowY, baseRadius * 1.15
            );
            grad.addColorStop(0, 'rgba(255, 255, 255, 1)');
            grad.addColorStop(0.45, 'rgba(255, 255, 255, 0.72)');
            grad.addColorStop(0.78, 'rgba(255, 255, 255, 0.22)');
            grad.addColorStop(1, 'rgba(255, 255, 255, 0)');

            maskCtx.fillStyle = grad;
            maskCtx.beginPath();

            // Multi-harmonic polar wave creates an irregular, non-circular organic silhouette
            const points = 48;
            for (let i = 0; i <= points; i++) {
                const angle = (i / points) * Math.PI * 2;
                const warp =
                    1 +
                    0.22 * Math.sin(3 * angle + time) +
                    0.16 * Math.cos(5 * angle - time * 1.35) +
                    0.11 * Math.sin(2 * angle + time * 0.75);

                const r = baseRadius * warp;
                // Slight elliptical stretch for a directional flow feel
                const x = pointer.flowX + Math.cos(angle) * r * 1.12;
                const y = pointer.flowY + Math.sin(angle) * r * 0.92;

                if (i === 0) maskCtx.moveTo(x, y);
                else maskCtx.lineTo(x, y);
            }

            maskCtx.closePath();
            maskCtx.fill();
            maskCtx.restore();

            // 2. Composite crisp dither pattern inside the blurred irregular mask
            ctx.clearRect(0, 0, width, height);
            ctx.globalCompositeOperation = 'source-over';
            ctx.drawImage(maskCanvas, 0, 0);

            ctx.globalCompositeOperation = 'source-in';
            ctx.fillStyle = ditherPattern;
            ctx.fillRect(0, 0, width, height);
        }

        requestAnimationFrame(render);
    }

    requestAnimationFrame(render);
});