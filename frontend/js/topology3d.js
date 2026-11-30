// topology3d.js
// Phase 9 & 12: 3D Isometric Network Topology Engine (Three.js) with Live Filtering & Thresholding

class Topology3D {
    constructor(containerId) {
        this.container = document.getElementById(containerId);
        this.canvas = this.container.querySelector('canvas');
        this.tooltip = document.getElementById('map-tooltip');
        this.pinMarker = document.getElementById('router-pin-marker');
        this._lastPinX = null;
        this._lastPinY = null;

        this.scene = null;
        this.camera = null;
        this.renderer = null;
        this.raycaster = new THREE.Raycaster();
        this.mouse = new THREE.Vector2();

        this.nodes = [];
        this.links = [];
        this.rawDevices = [];
        this.hoveredNode = null;
        this.sharedTextures = { gatewayGlow: null, clientGlow: null };
        this.sharedGeometries = {};

        // Filtering & Threshold Controls
        this.filterMode = 'live';      // 'live' (reachable only) | 'all' (reachable + unreachable + offline)
        this.maxVisibleClients = 24;   // Threshold cap to prevent 3D grid clutter
        this.viewSize = 120;           // Dynamic orthographic frustum size

        // Animation loop control
        this.animationFrameId = null;
        this.isRunning = false;

        // Tech Noir CSS Variables mapping
        this.colors = {
            bg: 0x08090C,
            pink: 0xEA7B94,
            online: 0x51A7F8,
            unreachable: 0xFFB347,
            offline: 0x91636d,
            glass: 0x191b21,
            line: 0x222430
        };

        this.init();
    }

    init() {
        // 1. Scene Setup
        this.scene = new THREE.Scene();
        this.scene.background = null;

        // 2. Camera Setup (Orthographic for Isometric Look)
        const aspect = (this.container.clientWidth || 1) / (this.container.clientHeight || 1);
        const d = this.viewSize;
        this.camera = new THREE.OrthographicCamera(-d * aspect, d * aspect, d, -d, 1, 1000);
        this.camera.position.set(100, 100, 100);
        this.camera.lookAt(0, -40, 0);

        // 3. Renderer Setup
        this.renderer = new THREE.WebGLRenderer({
            canvas: this.canvas,
            antialias: true,
            alpha: true
        });
        this.renderer.setSize(this.container.clientWidth, this.container.clientHeight);
        this.renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));

        // 4. Lighting
        const ambientLight = new THREE.AmbientLight(0xffffff, 0.4);
        this.scene.add(ambientLight);

        const dirLight = new THREE.DirectionalLight(0xffffff, 0.8);
        dirLight.position.set(50, 100, 50);
        this.scene.add(dirLight);

        const blueLight = new THREE.PointLight(this.colors.online, 1.5, 200);
        blueLight.position.set(-50, -20, -50);
        this.scene.add(blueLight);

        // 5. Event Listeners
        window.addEventListener('resize', this.onWindowResize.bind(this));
        this.container.addEventListener('mousemove', this.onMouseMove.bind(this));
        this.container.addEventListener('mouseleave', this.onMouseLeave.bind(this));
        this.bindNodeClickEvents();
        this.bindHudFilterControls();
    }

    bindHudFilterControls() {
        const filterBtns = document.querySelectorAll('[data-map-filter]');
        filterBtns.forEach(btn => {
            btn.addEventListener('click', () => {
                const mode = btn.getAttribute('data-map-filter') || 'live';
                this.setFilterMode(mode);
            });
        });
    }

    setFilterMode(mode) {
        this.filterMode = mode === 'all' ? 'all' : 'live';
        document.querySelectorAll('[data-map-filter]').forEach(btn => {
            btn.classList.toggle('active', btn.getAttribute('data-map-filter') === this.filterMode);
        });
        if (typeof window.closeTopologyInspector === 'function') {
            window.closeTopologyInspector();
        }
        this.buildGraph(this.rawDevices);
    }

    setThreshold(maxClients) {
        const parsed = parseInt(maxClients, 10);
        if (!isNaN(parsed) && parsed > 0) {
            this.maxVisibleClients = parsed;
            this.buildGraph(this.rawDevices);
        }
    }

    // --- Shared Resource Caches & Geometries ---

    getSharedGlowTexture(kind) {
        if (this.sharedTextures[kind]) return this.sharedTextures[kind];

        const glowCanvas = document.createElement('canvas');
        glowCanvas.width = 128;
        glowCanvas.height = 128;
        const ctx = glowCanvas.getContext('2d');
        const gradient = ctx.createRadialGradient(64, 64, 0, 64, 64, 64);

        if (kind === 'gatewayGlow') {
            gradient.addColorStop(0, 'rgba(255, 255, 255, 0.90)');
            gradient.addColorStop(0.1, 'rgba(255, 255, 255, 0.35)');
            gradient.addColorStop(0.8, 'rgba(255, 255, 255, 0.05)');
            gradient.addColorStop(1, 'rgba(255,255,255,0)');
        } else {
            gradient.addColorStop(0, 'rgba(255, 255, 255, 0.60)');
            gradient.addColorStop(0.2, 'rgba(255, 255, 255, 0.25)');
            gradient.addColorStop(0.7, 'rgba(255, 255, 255, 0.05)');
            gradient.addColorStop(1, 'rgba(255,255,255,0)');
        }

        ctx.fillStyle = gradient;
        ctx.fillRect(0, 0, 128, 128);
        const tex = new THREE.CanvasTexture(glowCanvas);
        this.sharedTextures[kind] = tex;
        return tex;
    }

    getSharedGeometry(kind) {
        if (this.sharedGeometries[kind]) return this.sharedGeometries[kind];

        let geo;
        if (kind === 'gateway') {
            geo = new THREE.CylinderGeometry(14, 14, 6, 32);
        } else if (kind === 'gatewayEdges') {
            geo = new THREE.EdgesGeometry(this.getSharedGeometry('gateway'));
        } else if (kind === 'pyramid') {
            geo = new THREE.ConeGeometry(7.5, 11, 4);
            geo.rotateY(Math.PI / 4);
        } else if (kind === 'pyramidEdges') {
            geo = new THREE.EdgesGeometry(this.getSharedGeometry('pyramid'));
        } else if (kind === 'cube') {
            geo = new THREE.BoxGeometry(10, 10, 10);
        } else if (kind === 'cubeEdges') {
            geo = new THREE.EdgesGeometry(this.getSharedGeometry('cube'));
        }

        this.sharedGeometries[kind] = geo;
        return geo;
    }

    createGatewayNode() {
        const group = new THREE.Group();
        const geometry = this.getSharedGeometry('gateway');

        const material = new THREE.MeshPhongMaterial({
            color: 0xEA7B95,
            emissive: 0xCE3E5E,
            emissiveIntensity: 0.4,
            shininess: 100
        });
        const mesh = new THREE.Mesh(geometry, material);
        mesh.userData.sharedGeometry = true;

        const edges = this.getSharedGeometry('gatewayEdges');
        const lineMat = new THREE.LineBasicMaterial({ color: 0xffffff, transparent: true, opacity: 0.8 });
        const outline = new THREE.LineSegments(edges, lineMat);
        outline.userData.sharedGeometry = true;

        const glowTex = this.getSharedGlowTexture('gatewayGlow');
        const glowMat = new THREE.SpriteMaterial({ map: glowTex, transparent: true, blending: THREE.AdditiveBlending });
        glowMat.userData.sharedMap = true;
        const glow = new THREE.Sprite(glowMat);
        glow.scale.set(45, 45, 1);

        group.add(mesh);
        group.add(outline);
        group.add(glow);
        return group;
    }

    createClientNode(status, deviceType = 'mobile') {
        const group = new THREE.Group();
        const state = (status || 'reachable').toLowerCase();
        const isReachable = (state === 'reachable' || state === 'online');
        const isUnreachable = (state === 'unreachable');
        const isRandomized = (deviceType === 'randomized');

        const geometry = this.getSharedGeometry(isRandomized ? 'pyramid' : 'cube');

        const vertexShader = `
            varying vec2 vUv;
            void main() {
                vUv = uv;
                gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
            }
        `;

        const fragmentShader = `
            varying vec2 vUv;
            uniform vec3 colorCenter;
            uniform vec3 colorCenterAlt;
            uniform vec3 colorEdge;
            uniform int mode;

            void main() {
                if (mode == 2) {
                    float sideEdge = abs(fract(vUv.x * 4.0) - 0.5) * 2.0;
                    float bottomEdge = 1.0 - smoothstep(0.0, 0.22, vUv.y);
                    float topApex = smoothstep(0.76, 1.0, vUv.y);
                    float edgeFactor = clamp(max(smoothstep(0.62, 0.98, sideEdge), max(bottomEdge, topApex)), 0.0, 1.0);
                    vec3 bodyGrad = mix(colorCenter, colorCenterAlt, clamp(vUv.y * 0.75 + sideEdge * 0.25, 0.0, 1.0));
                    gl_FragColor = vec4(mix(bodyGrad, colorEdge, edgeFactor), 1.0);
                } else if (mode == 1) {
                    float diag = clamp((vUv.x + vUv.y) * 0.5, 0.0, 1.0);
                    vec3 rainbowCore = mix(colorCenter, colorCenterAlt, diag);
                    float dist = distance(vUv, vec2(0.5));
                    gl_FragColor = vec4(mix(rainbowCore, colorEdge, smoothstep(0.18, 0.72, dist)), 1.0);
                } else {
                    float dist = distance(vUv, vec2(0.5));
                    vec3 finalColor = mix(colorCenter, colorEdge, smoothstep(0.0, 0.8, dist));
                    gl_FragColor = vec4(finalColor, 1.0);
                }
            }
        `;

        let cCenter = new THREE.Color(0x51A7F8);
        let cCenterAlt = new THREE.Color(0x51A7F8);
        let cEdge = new THREE.Color(0xC3E2FF);
        let mode = 0;

        if (!isReachable) {
            if (isUnreachable) {
                // State 2: Unreachable (Amber-Gold degraded node)
                cCenter = new THREE.Color(0xFFB347);
                cCenterAlt = new THREE.Color(0xFFB347);
                cEdge = new THREE.Color(0x7A4912);
            } else {
                // State 3: Offline (Muted rose-slate historical node)
                cCenter = new THREE.Color(0x91636d);
                cCenterAlt = new THREE.Color(0x91636d);
                cEdge = new THREE.Color(0x4a3237);
            }
        } else if (deviceType === 'laptop') {
            cCenter = new THREE.Color(0xF27115);
            cEdge = new THREE.Color(0xFFB37E);
        } else if (deviceType === 'iot') {
            cCenter = new THREE.Color(0xA203E6);
            cEdge = new THREE.Color(0xDF9EFF);
        } else if (deviceType === 'other') {
            cCenter = new THREE.Color(0xF8E751);
            cCenterAlt = new THREE.Color(0xE60393);
            cEdge = new THREE.Color(0xC3E2FF);
            mode = 1;
        } else if (isRandomized) {
            cCenter = new THREE.Color(0xADD247);
            cCenterAlt = new THREE.Color(0x22E69B);
            cEdge = new THREE.Color(0xFFFFFF);
            mode = 2;
        }

        const material = new THREE.ShaderMaterial({
            uniforms: {
                colorCenter: { value: cCenter },
                colorCenterAlt: { value: cCenterAlt },
                colorEdge: { value: cEdge },
                mode: { value: mode }
            },
            vertexShader: vertexShader,
            fragmentShader: fragmentShader
        });

        const mesh = new THREE.Mesh(geometry, material);
        mesh.userData.sharedGeometry = true;

        const edges = this.getSharedGeometry(isRandomized ? 'pyramidEdges' : 'cubeEdges');
        const lineMat = new THREE.LineBasicMaterial({
            color: 0xffffff,
            transparent: true,
            opacity: !isReachable ? 0.45 : (isRandomized ? 0.95 : 0.8)
        });
        const outline = new THREE.LineSegments(edges, lineMat);
        outline.userData.sharedGeometry = true;

        const glowTex = this.getSharedGlowTexture('clientGlow');
        const glowMat = new THREE.SpriteMaterial({
            map: glowTex,
            transparent: true,
            opacity: !isReachable ? 0.4 : 1.0,
            blending: THREE.AdditiveBlending
        });
        glowMat.userData.sharedMap = true;
        const glow = new THREE.Sprite(glowMat);
        glow.scale.set(35, 35, 1);

        group.add(mesh);
        group.add(outline);
        group.add(glow);
        return group;
    }

    disposeSceneObjects() {
        this.nodes.forEach(n => {
            n.mesh.traverse(child => {
                if (child.geometry && !child.userData?.sharedGeometry) {
                    child.geometry.dispose();
                }
                if (child.material) {
                    const mats = Array.isArray(child.material) ? child.material : [child.material];
                    mats.forEach(m => {
                        if (m.map && !m.userData?.sharedMap) {
                            m.map.dispose();
                        }
                        m.dispose();
                    });
                }
            });
            this.scene.remove(n.mesh);
        });
        this.links.forEach(l => {
            if (l.geometry) l.geometry.dispose();
            if (l.material) l.material.dispose();
            this.scene.remove(l);
        });
        this.nodes = [];
        this.links = [];
        this._lastPinX = null;
        this._lastPinY = null;
    }

    buildGraph(devices) {
        this.rawDevices = Array.isArray(devices) ? [...devices] : [];
        this.disposeSceneObjects();

        const liveCountEl = document.getElementById('map-count-live');
        const allCountEl = document.getElementById('map-count-all');
        const thresholdBadge = document.getElementById('map-threshold-badge');
        const scanOverlay = document.getElementById('map-scan-overlay');
        const mapScanTitle = document.getElementById('map-scan-title');
        const mapScanSub = document.getElementById('map-scan-sub');

        const statePriority = (s) => {
            const st = (s || 'offline').toLowerCase();
            if (st === 'reachable' || st === 'online') return 0;
            if (st === 'unreachable') return 1;
            return 2;
        };

        const isDisconnected = window.aurelisNetworkConnected === false;

        // Pick gateway strictly from reachable devices in Live mode (never attach virtual NICs to an offline cached router)
        const reachableDevices = isDisconnected
            ? []
            : this.rawDevices.filter(d => statePriority(d.status) === 0);

        let gatewayData = null;
        if (this.filterMode === 'live') {
            if (!isDisconnected && reachableDevices.length > 0) {
                gatewayData = window.findGatewayDevice
                    ? window.findGatewayDevice(reachableDevices)
                    : reachableDevices.find(d => d.ip_address.endsWith('.1'));
            }
        } else {
            gatewayData = window.findGatewayDevice
                ? window.findGatewayDevice(this.rawDevices)
                : this.rawDevices.find(d => d.ip_address.endsWith('.1'));
        }

        let allClients = gatewayData
            ? this.rawDevices.filter(d => d.mac_address !== gatewayData.mac_address)
            : [...this.rawDevices];

        allClients.sort((a, b) => {
            const rankDiff = statePriority(a.status) - statePriority(b.status);
            if (rankDiff !== 0) return rankDiff;
            return (b.firstSeen || 0) - (a.firstSeen || 0);
        });

        const liveClients = isDisconnected
            ? []
            : allClients.filter(d => statePriority(d.status) === 0);

        if (liveCountEl) liveCountEl.textContent = String(liveClients.length);
        if (allCountEl) allCountEl.textContent = String(allClients.length);

        // Guard: When disconnected or when Live mode has zero active gateway/nodes, show clean empty state
        if (this.rawDevices.length === 0 || (this.filterMode === 'live' && (isDisconnected || (!gatewayData && liveClients.length === 0)))) {
            if (thresholdBadge) thresholdBadge.style.display = 'none';
            if (this.pinMarker) this.pinMarker.style.display = 'none';

            const routerNameEl = document.getElementById('map-router-name');
            const routerIpEl = document.getElementById('map-router-ip');
            if (routerNameEl) routerNameEl.textContent = isDisconnected ? 'Disconnected' : 'No Active Gateway';
            if (routerIpEl) routerIpEl.textContent = '';

            if (scanOverlay) {
                scanOverlay.style.display = 'flex';
                if (mapScanTitle) {
                    mapScanTitle.textContent = isDisconnected ? 'Wi-Fi / LAN Disconnected' : 'No Live Topology Detected';
                }
                if (mapScanSub) {
                    mapScanSub.textContent = isDisconnected
                        ? 'Reconnect to a network to map live devices, or switch to "All" to inspect cached history.'
                        : 'Click "Scan Network" on Overview to discover active hosts.';
                }
            }
            return;
        }

        if (!gatewayData) {
            gatewayData = {
                ip_address: window.aurelisGatewayIp || 'Gateway',
                hostname: 'Router',
                status: isDisconnected ? 'offline' : 'reachable',
                mac_address: 'N/A'
            };
        }

        if (scanOverlay) scanOverlay.style.display = 'none';

        // Apply Live vs. All filter
        const filteredClients = this.filterMode === 'live' ? liveClients : allClients;

        // Apply Thresholding Cap
        const isCapped = filteredClients.length > this.maxVisibleClients;
        const visibleClients = isCapped
            ? filteredClients.slice(0, this.maxVisibleClients)
            : filteredClients;

        if (thresholdBadge) {
            if (isCapped) {
                thresholdBadge.textContent = `CAP: ${visibleClients.length}/${filteredClients.length}`;
                thresholdBadge.title = `Showing top ${visibleClients.length} priority nodes out of ${filteredClients.length}`;
                thresholdBadge.style.display = 'inline-flex';
            } else if (this.filterMode === 'live' && liveClients.length === 0 && allClients.length > 0) {
                thresholdBadge.textContent = `0 LIVE • ${allClients.length} HISTORICAL`;
                thresholdBadge.display = 'inline-flex';
            } else {
                thresholdBadge.style.display = 'none';
            }
        }

        const layoutConfig = {
            gatewayHeight: 70,
            clientHeight: -40,
            baseSpacing: 40,
            compactSpacing: 30,
            lineAnchorOffset: -5
        };

        // 1. Position Gateway (Top Level)
        const gatewayMesh = this.createGatewayNode();
        gatewayMesh.position.set(0, layoutConfig.gatewayHeight, 0);
        this.scene.add(gatewayMesh);

        this.gatewayBaseY = layoutConfig.gatewayHeight;
        this.gatewayData = gatewayData;

        // Update Top-Left HUD Banner & Pinned Router Label
        const routerNameEl = document.getElementById('map-router-name');
        const routerIpEl = document.getElementById('map-router-ip');
        const pinTitleEl = document.getElementById('router-pin-title');

        const isGwOffline = statePriority(gatewayData.status) !== 0;
        const routerLabel = (gatewayData.hostname && gatewayData.hostname !== 'Unknown')
            ? gatewayData.hostname
            : `Gateway (${gatewayData.ip_address})`;

        if (routerNameEl) routerNameEl.textContent = isGwOffline ? `${routerLabel} (Offline)` : routerLabel;
        if (routerIpEl) routerIpEl.textContent = `[${gatewayData.ip_address}]`;
        if (pinTitleEl) pinTitleEl.textContent = `${routerLabel} • ${gatewayData.ip_address}`;
        if (this.pinMarker) this.pinMarker.style.display = 'flex';

        this.nodes.push({
            mesh: gatewayMesh,
            data: gatewayData,
            isGateway: true
        });

        // 2. Position Visible Client Nodes (Centered Diamond Grid)
        const clientCount = visibleClients.length;
        const spacing = clientCount <= 10 ? layoutConfig.baseSpacing : layoutConfig.compactSpacing;
        const gridSize = Math.max(1, Math.ceil(Math.sqrt(clientCount)));

        // Auto-fit orthographic frustum so wider grids stay comfortably framed
        this.viewSize = Math.max(120, Math.min(195, 102 + gridSize * 14));
        this.onWindowResize();

        const offset = ((gridSize - 1) * spacing) / 2;
        let currentIndex = 0;

        for (let row = 0; row < gridSize; row++) {
            for (let col = 0; col < gridSize; col++) {
                if (currentIndex >= clientCount) break;

                const client = visibleClients[currentIndex];
                const x = (col * spacing) - offset;
                const z = (row * spacing) - offset;
                const y = layoutConfig.clientHeight;

                const clientGroup = this.createClientNode(client.status, client.device_type);
                clientGroup.position.set(x, -60, z);

                new TWEEN.Tween(clientGroup.position)
                    .to({ y: y }, 900 + (currentIndex * 40))
                    .easing(TWEEN.Easing.Cubic.Out)
                    .start();

                this.scene.add(clientGroup);
                this.nodes.push({
                    mesh: clientGroup,
                    data: client,
                    isGateway: false
                });

                // 3. Draw Dashed Connection Lines
                const points = [
                    new THREE.Vector3(0, layoutConfig.gatewayHeight + layoutConfig.lineAnchorOffset, 0),
                    new THREE.Vector3(x, y + 5, z)
                ];

                const isReachable = (client.status || '').toLowerCase() === 'reachable';
                const lineGeo = new THREE.BufferGeometry().setFromPoints(points);
                const lineMat = new THREE.LineDashedMaterial({
                    color: isReachable ? 0xffffff : 0x91636d,
                    linewidth: 1,
                    scale: 1,
                    dashSize: 4,
                    gapSize: 2,
                    transparent: true,
                    opacity: isReachable ? 0.4 : 0.22
                });
                const line = new THREE.Line(lineGeo, lineMat);
                line.computeLineDistances();

                this.scene.add(line);
                this.links.push(line);

                currentIndex++;
            }
        }
    }

    // --- Interaction & Lifecycle ---

    onMouseMove(event) {
        if (!this.isRunning) return;

        const rect = this.canvas.getBoundingClientRect();
        this.mouse.x = ((event.clientX - rect.left) / rect.width) * 2 - 1;
        this.mouse.y = -((event.clientY - rect.top) / rect.height) * 2 + 1;

        this.raycaster.setFromCamera(this.mouse, this.camera);

        const hitTargets = this.nodes.map(n => n.mesh.children[0]);
        const intersects = this.raycaster.intersectObjects(hitTargets, false);

        if (intersects.length > 0) {
            const hitMesh = intersects[0].object;
            const node = this.nodes.find(n => n.mesh.children[0] === hitMesh);

            if (node && node.isGateway) {
                this.container.style.cursor = 'pointer';
                this.hideTooltip();
                if (this.hoveredNode) {
                    this.resetNodeScale(this.hoveredNode);
                    this.hoveredNode = null;
                }
                return;
            }

            this.container.style.cursor = 'pointer';

            if (node && node !== this.hoveredNode) {
                if (this.hoveredNode) this.resetNodeScale(this.hoveredNode);

                this.hoveredNode = node;
                this.showTooltip(event, node, rect);

                new TWEEN.Tween(node.mesh.scale)
                    .to({ x: 1.15, y: 1.15, z: 1.15 }, 200)
                    .easing(TWEEN.Easing.Quadratic.Out)
                    .start();
            } else if (node) {
                this.updateTooltipPosition(event, rect);
            }
        } else {
            this.container.style.cursor = 'default';
            this.hideTooltip();

            if (this.hoveredNode) {
                this.resetNodeScale(this.hoveredNode);
                this.hoveredNode = null;
            }
        }
    }

    bindNodeClickEvents() {
        let pointerDown = { x: 0, y: 0 };

        this.canvas.addEventListener('pointerdown', (e) => {
            pointerDown = { x: e.clientX, y: e.clientY };
        });

        this.canvas.addEventListener('pointerup', (e) => {
            if (!this.isRunning) return;

            const dx = Math.abs(e.clientX - pointerDown.x);
            const dy = Math.abs(e.clientY - pointerDown.y);
            if (dx > 6 || dy > 6) return;

            const rect = this.canvas.getBoundingClientRect();
            this.mouse.x = ((e.clientX - rect.left) / rect.width) * 2 - 1;
            this.mouse.y = -((e.clientY - rect.top) / rect.height) * 2 + 1;

            this.raycaster.setFromCamera(this.mouse, this.camera);

            const hitTargets = this.nodes.map(n => n.mesh.children[0]);
            const intersects = this.raycaster.intersectObjects(hitTargets, false);

            if (intersects.length > 0) {
                const hitMesh = intersects[0].object;
                const node = this.nodes.find(n => n.mesh.children[0] === hitMesh);
                if (node && typeof window.openTopologyInspector === 'function') {
                    window.openTopologyInspector(node.data);
                }
            } else if (typeof window.closeTopologyInspector === 'function') {
                window.closeTopologyInspector();
            }
        });
    }

    resetNodeScale(node) {
        new TWEEN.Tween(node.mesh.scale)
            .to({ x: 1, y: 1, z: 1 }, 200)
            .easing(TWEEN.Easing.Quadratic.Out)
            .start();
    }

    onMouseLeave() {
        this.hideTooltip();
        if (this.hoveredNode) {
            this.resetNodeScale(this.hoveredNode);
            this.hoveredNode = null;
        }
    }

    showTooltip(event, node, cachedRect = null) {
        const typeLabels = {
            mobile: 'PHONE / TABLET',
            laptop: 'LAPTOP / PC',
            iot: 'IOT / SMART',
            other: 'OTHER DEVICE',
            randomized: 'RANDOMIZED MAC'
        };
        const typeText = typeLabels[node.data.device_type] || 'CLIENT NODE';
        const state = (node.data.status || 'offline').toUpperCase();
        const stateColor = state === 'REACHABLE' ? '#51A7F8' : state === 'UNREACHABLE' ? '#FFB347' : '#91636d';

        this.tooltip.innerHTML = `
            <div class="tooltip-header glow-blue">${node.data.hostname}</div>
            <div style="margin-top: 8px; opacity: 0.9; line-height: 1.6;">
                Type: ${typeText}<br>
                IP: ${node.data.ip_address}<br>
                MAC: ${node.data.mac_address || 'N/A'}<br>
                Status: <strong style="color: ${stateColor};">${state}</strong>
            </div>
        `;
        this.tooltip.style.display = 'block';
        this.updateTooltipPosition(event, cachedRect);
    }

    updateTooltipPosition(event, cachedRect = null) {
        const rect = cachedRect || this.canvas.getBoundingClientRect();
        const mouseX = event.clientX - rect.left;
        const mouseY = event.clientY - rect.top;

        this.tooltip.style.display = 'block';

        const TOOLTIP_HEIGHT = 250;
        const TOOLTIP_WIDTH = 250;
        const EDGE_PADDING = 20;

        let finalX = mouseX + 15;
        let finalY = mouseY + 15;

        if (mouseY > rect.height - 150) {
            finalY = mouseY - TOOLTIP_HEIGHT - 10;
        }

        finalX = Math.max(EDGE_PADDING, Math.min(finalX, rect.width - TOOLTIP_WIDTH - EDGE_PADDING));
        finalY = Math.max(EDGE_PADDING, Math.min(finalY, rect.height - TOOLTIP_HEIGHT - EDGE_PADDING));

        this.tooltip.style.bottom = 'auto';
        this.tooltip.style.right = 'auto';
        this.tooltip.style.left = finalX + 'px';
        this.tooltip.style.top = finalY + 'px';
    }

    hideTooltip() {
        this.tooltip.style.display = 'none';
    }

    onWindowResize() {
        if (!this.container || !this.camera || !this.renderer) return;

        const width = this.container.clientWidth;
        const height = this.container.clientHeight;
        if (width <= 0 || height <= 0) return;

        const aspect = width / height;
        const d = this.viewSize;

        this.camera.left = -d * aspect;
        this.camera.right = d * aspect;
        this.camera.top = d;
        this.camera.bottom = -d;
        this.camera.updateProjectionMatrix();

        this.renderer.setSize(width, height);
    }

    resume() {
        if (!this.isRunning) {
            this.isRunning = true;
            this.animate();
        }
    }

    pause() {
        this.isRunning = false;
        if (this.animationFrameId) {
            cancelAnimationFrame(this.animationFrameId);
            this.animationFrameId = null;
        }
    }

    animate() {
        if (!this.isRunning) return;

        this.animationFrameId = requestAnimationFrame(this.animate.bind(this));
        TWEEN.update();

        if (this.nodes.length > 0 && this.nodes[0].isGateway && this.gatewayBaseY) {
            const time = Date.now() * 0.001;
            this.nodes[0].mesh.position.y = this.gatewayBaseY + Math.sin(time * 2) * 2;

            if (this.pinMarker && this.canvas.clientWidth > 0) {
                const anchor = new THREE.Vector3(0, this.nodes[0].mesh.position.y + 7, 0);
                anchor.project(this.camera);
                const screenX = Math.round(((anchor.x * 0.5 + 0.5) * this.canvas.clientWidth) * 10) / 10;
                const screenY = Math.round(((-anchor.y * 0.5 + 0.5) * this.canvas.clientHeight) * 10) / 10;
                if (screenX !== this._lastPinX || screenY !== this._lastPinY) {
                    this._lastPinX = screenX;
                    this._lastPinY = screenY;
                    this.pinMarker.style.transform = `translate3d(${screenX}px, ${screenY}px, 0) translate(-50%, -100%)`;
                }
            }
        }

        this.renderer.render(this.scene, this.camera);
    }
}

window.networkTopology3D = null;

document.addEventListener('DOMContentLoaded', () => {
    const mapContainer = document.getElementById('map');
    if (mapContainer) {
        window.networkTopology3D = new Topology3D('map');
    }
});