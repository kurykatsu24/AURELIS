document.addEventListener('DOMContentLoaded', () => {
    // Scoped Lucide icon hydration (avoids re-scanning all 8 tabs on every update)
    function refreshIcons(root = document) {
        if (!window.lucide) return;
        lucide.createIcons(root === document ? {} : { root });
    }

    // Initial full-page Lucide hydration (runs once)
    refreshIcons();

    // Dark/Light Mode Switcher Logic
    const themeToggleBtn = document.getElementById('theme-toggle');

    function updateThemeIcon(isLight) {
        if (!themeToggleBtn) return;
        const iconName = isLight ? 'sun' : 'moon';
        themeToggleBtn.innerHTML = `<i data-lucide="${iconName}"></i>`;
        refreshIcons(themeToggleBtn);
    }

    const savedTheme = localStorage.getItem('aurelis-theme') || 'dark';
    if (savedTheme === 'light') {
        document.documentElement.setAttribute('data-theme', 'light');
        updateThemeIcon(true);
    } else {
        updateThemeIcon(false);
    }

    if (themeToggleBtn) {
        themeToggleBtn.addEventListener('click', () => {
            const isLightNow = document.documentElement.getAttribute('data-theme') === 'light';
            const themeSelect = document.getElementById('setting-theme'); // Target the settings dropdown

            if (!isLightNow) {
                document.documentElement.setAttribute('data-theme', 'light');
                localStorage.setItem('aurelis-theme', 'light');
                updateThemeIcon(true);
                if (themeSelect) themeSelect.value = 'light'; // Sync dropdown to Light
            } else {
                document.documentElement.removeAttribute('data-theme');
                localStorage.setItem('aurelis-theme', 'dark');
                updateThemeIcon(false);
                if (themeSelect) themeSelect.value = 'dark'; // Sync dropdown to Dark
            }
        });
    }

    // Sidebar Navigation Logic
    const navItems = document.querySelectorAll('.nav-item');
    const pageSections = document.querySelectorAll('.page-section');

    navItems.forEach(item => {
        item.addEventListener('click', () => {
            const currentActiveId = document.querySelector('.page-section.active')?.id;
            const targetId = item.getAttribute('data-target');

            // Dismiss any open confirmation modals when changing tabs
            if (typeof closeScopedStatsDeleteConfirm === 'function') {
                closeScopedStatsDeleteConfirm();
            }
            if (verifyModal) {
                verifyModal.style.display = 'none';
            }

            // Close floating 3D topology inspector & hover tooltip when leaving Network Map
            if (targetId !== 'map') {
                if (typeof window.closeTopologyInspector === 'function') {
                    window.closeTopologyInspector();
                }
                const mapTooltip = document.getElementById('map-tooltip');
                if (mapTooltip) mapTooltip.style.display = 'none';
            }

            // Clear Ping, Port Scan & Traceroute results when leaving or re-entering Diagnostics
            if (currentActiveId === 'diagnostics' || targetId === 'diagnostics') {
                resetDiagnosticsPanels();
            }

            // Remove active states
            navItems.forEach(nav => nav.classList.remove('active'));
            item.classList.add('active');

            pageSections.forEach(section => {
                section.classList.remove('active');
            });

            const targetSection = document.getElementById(targetId);
            if (targetSection) {
                // Snap to top INSTANTLY (0,0) before the new tab renders to prevent the harsh scroll animation
                const appContainer = document.querySelector('.app-container');
                if (appContainer) appContainer.scrollTo(0, 0);
                window.scrollTo(0, 0);

                targetSection.classList.add('active');

                // Phase 9: Manage WebGL Lifecycle to save battery
                if (window.networkTopology3D) {
                    if (targetId === 'map') {
                        window.networkTopology3D.resume();
                        // Force resize to fix 0x0 WebGL render when initialized while hidden
                        setTimeout(() => {
                            window.networkTopology3D.onWindowResize();
                            drawNetworkMap();
                        }, 50);
                    } else {
                        window.networkTopology3D.pause();
                    }
                }
            }
        });
    });

    // Wire the "View All" button to trigger the inventory tab click
    const viewAllBtn = document.querySelector('.table-panel .link-button');
    if (viewAllBtn) {
        viewAllBtn.onclick = null; // Clear inline HTML handler if any
        viewAllBtn.addEventListener('click', () => {
            const inventoryNavBtn = document.querySelector('.nav-item[data-target="inventory"]');
            if (inventoryNavBtn) inventoryNavBtn.click();
        });
    }

    // Backend API Configuration
    const API_BASE_URL = 'http://127.0.0.1:5000/api';

    // ==========================================
    // UI DESIGN MODE: Set to true to bypass Flask
    // ==========================================
    const DESIGN_MODE = false; // <-- CHANGED TO TRUE OR FALSE for testing the frontend

    if (DESIGN_MODE) {
        console.warn("DESIGN MODE ACTIVE: Intercepting API calls with mock data.");

        window.fetch = async (url, options) => {
            if (url.includes('/network/info')) {
                return {
                    json: async () => ({
                        success: true,
                        local_ip: "192.168.1.15",
                        network_cidr: "192.168.1.0/24"
                    })
                };
            }
            if (url.includes('/devices')) {
                return {
                    json: async () => ({
                        success: true,
                        is_scanning: false,
                        devices: [
                            { ip_address: "192.168.1.1", mac_address: "AA:BB:CC:00:00:01", hostname: "AURELIS-Gateway", status: "reachable" },
                            { ip_address: "192.168.1.15", mac_address: "AA:BB:CC:00:00:02", hostname: "ThinkPad-T480", status: "reachable" },
                            { ip_address: "192.168.1.22", mac_address: "AA:BB:CC:00:00:03", hostname: "Redmi-Turbo-4", status: "reachable" },
                            { ip_address: "192.168.1.42", mac_address: "AA:BB:CC:00:00:04", hostname: "Unknown", status: "offline" },
                            { ip_address: "192.168.1.55", mac_address: "AA:BB:CC:00:00:05", hostname: "Smart-TV", status: "reachable" },
                            { ip_address: "192.168.1.60", mac_address: "AA:BB:CC:00:00:06", hostname: "Unknown", status: "reachable" },
                            { ip_address: "192.168.1.61", mac_address: "AA:BB:CC:00:00:07", hostname: "Unknown", status: "reachable" },
                            { ip_address: "192.168.1.62", mac_address: "AA:BB:CC:00:00:08", hostname: "Unknown", status: "offline" },
                            { ip_address: "192.168.1.63", mac_address: "AA:BB:CC:00:00:09", hostname: "Unknown", status: "reachable" },
                            { ip_address: "192.168.1.64", mac_address: "AA:BB:CC:00:00:10", hostname: "Unknown", status: "reachable" }
                        ]
                    })
                };
            }
            // Catch-all for history, alerts, and reports to prevent console errors
            return { json: async () => ({ success: true, data: [] }) };
        };
    }

    // ==========================================
    // Appliance Model Auth & RBAC State Manager
    // ==========================================
    const AUTH_TOKEN_KEY = 'aurelis-auth-token';
    const AUTH_ROLE_KEY = 'aurelis-auth-role';
    const AUTH_USER_KEY = 'aurelis-auth-user';

    let currentAuthRole = sessionStorage.getItem(AUTH_ROLE_KEY) || 'guest';
    let currentAuthUsername = sessionStorage.getItem(AUTH_USER_KEY) || 'General User';
    let isSetupRequired = false;

    // Automatically attach Bearer token to all Flask API requests & handle 401 expiry
    const _nativeFetch = window.fetch.bind(window);
    window.fetch = async (input, init = {}) => {
        const urlStr = typeof input === 'string' ? input : (input?.url || '');
        if (!DESIGN_MODE && urlStr.startsWith(API_BASE_URL)) {
            const token = sessionStorage.getItem(AUTH_TOKEN_KEY);
            const headers = new Headers(init.headers || {});
            if (token && !headers.has('Authorization')) {
                headers.set('Authorization', `Bearer ${token}`);
            }
            const response = await _nativeFetch(input, { ...init, headers });

            if (response.status === 401 && !urlStr.includes('/auth/login')) {
                sessionStorage.removeItem(AUTH_TOKEN_KEY);
                applyRoleUIState('guest', 'General User', false);
                openAuthGate(false, 'Administrator session expired or unauthorized. Please sign in again.');
            }
            return response;
        }
        return _nativeFetch(input, init);
    };

    function showAuthError(msg) {
        const banner = document.getElementById('auth-error-banner');
        if (!banner) return;
        if (!msg) {
            banner.style.display = 'none';
            banner.textContent = '';
        } else {
            banner.textContent = msg;
            banner.style.display = 'block';
        }
    }

    function openAuthGate(allowDismiss = true, errorMsg = '') {
        const gate = document.getElementById('aurelis-auth-gate');
        const setupForm = document.getElementById('auth-setup-form');
        const loginForm = document.getElementById('auth-login-form');
        const closeBtn = document.getElementById('close-auth-gate-btn');
        if (!gate) return;

        showAuthError(errorMsg);
        if (setupForm) setupForm.style.display = isSetupRequired ? 'block' : 'none';
        if (loginForm) loginForm.style.display = isSetupRequired ? 'none' : 'block';
        if (closeBtn) closeBtn.style.display = allowDismiss ? 'inline-flex' : 'none';

        gate.style.display = 'flex';
        refreshIcons(gate);
    }

    function closeAuthGate() {
        const gate = document.getElementById('aurelis-auth-gate');
        if (gate) gate.style.display = 'none';
        showAuthError('');
    }

    function applyRoleUIState(role, username = 'General User', persistGuest = true) {
        currentAuthRole = role === 'admin' ? 'admin' : 'guest';
        currentAuthUsername = currentAuthRole === 'admin' ? username : 'General User';

        document.documentElement.setAttribute('data-role', currentAuthRole);

        if (currentAuthRole === 'admin') {
            sessionStorage.setItem(AUTH_ROLE_KEY, 'admin');
            sessionStorage.setItem(AUTH_USER_KEY, currentAuthUsername);
        } else if (persistGuest) {
            sessionStorage.setItem(AUTH_ROLE_KEY, 'guest');
            sessionStorage.removeItem(AUTH_USER_KEY);
        }

        // Update Top Navbar Badge & Action Button
        const pill = document.getElementById('auth-role-pill');
        const navBtn = document.getElementById('auth-nav-btn');
        const navBtnText = document.getElementById('auth-nav-btn-text');

        if (pill) {
            pill.className = `auth-role-pill ${currentAuthRole === 'admin' ? 'is-admin' : 'is-guest'}`;
            pill.innerHTML = currentAuthRole === 'admin'
                ? `<i data-lucide="shield-check" style="width: 12px; height: 12px;"></i><span id="auth-role-label">ADMIN &bull; ${currentAuthUsername}</span>`
                : `<i data-lucide="eye" style="width: 12px; height: 12px;"></i><span id="auth-role-label">GENERAL USER</span>`;
            refreshIcons(pill);
        }

        if (navBtn && navBtnText) {
            navBtnText.textContent = currentAuthRole === 'admin' ? 'Logout' : 'Admin Login';
        }

        // Update Settings Access Control Card
        const settingsRole = document.getElementById('settings-session-role');
        const settingsDesc = document.getElementById('settings-session-desc');
        const settingsSwitchBtn = document.getElementById('settings-auth-switch-btn');

        if (settingsRole && settingsDesc && settingsSwitchBtn) {
            if (currentAuthRole === 'admin') {
                settingsRole.textContent = `Active Tier: Administrator (${currentAuthUsername})`;
                settingsDesc.textContent = 'Full access granted: ARP host blocking, Guest QoS throttling, hardware trust verification, and database management unlocked.';
                settingsSwitchBtn.innerHTML = `<i data-lucide="log-out" style="width: 14px; height: 14px;"></i> Sign Out to General User`;
            } else {
                settingsRole.textContent = 'Active Tier: General User (Read-Only)';
                settingsDesc.textContent = 'Passive monitoring and basic diagnostics enabled. Active ARP blocking, QoS throttling, and database mutations are locked.';
                settingsSwitchBtn.innerHTML = `<i data-lucide="key-round" style="width: 14px; height: 14px;"></i> Elevate to Administrator`;
            }
            refreshIcons(settingsSwitchBtn);
        }

        // Force port scan mode back to 'common' if downgraded to General User
        const portModeSelect = document.getElementById('port-scan-mode');
        if (portModeSelect && currentAuthRole !== 'admin' && portModeSelect.value === 'extended') {
            portModeSelect.value = 'common';
        }
    }

    async function initAuthSystem() {
        if (DESIGN_MODE) {
            applyRoleUIState('admin', 'Designer');
            return;
        }
        try {
            const res = await fetch(`${API_BASE_URL}/auth/status`);
            const data = await res.json();
            if (data.success) {
                isSetupRequired = Boolean(data.setup_required);
                if (data.authenticated && data.role === 'admin') {
                    applyRoleUIState('admin', data.username);
                    closeAuthGate();
                    return;
                }
            }
        } catch (err) {
            console.warn('Auth status check offline, defaulting to General User:', err);
        }

        sessionStorage.removeItem(AUTH_TOKEN_KEY);
        const choseGuestThisSession = sessionStorage.getItem(AUTH_ROLE_KEY) === 'guest';
        applyRoleUIState('guest', 'General User', choseGuestThisSession);

        if (isSetupRequired || !choseGuestThisSession) {
            openAuthGate(choseGuestThisSession);
        }
    }

    // Auth Modal Event Listeners
    document.getElementById('close-auth-gate-btn')?.addEventListener('click', closeAuthGate);

    document.querySelectorAll('.auth-guest-continue-btn').forEach(btn => {
        btn.addEventListener('click', () => {
            sessionStorage.removeItem(AUTH_TOKEN_KEY);
            applyRoleUIState('guest', 'General User', true);
            closeAuthGate();
        });
    });

    document.getElementById('auth-nav-btn')?.addEventListener('click', () => {
        if (currentAuthRole === 'admin') {
            sessionStorage.removeItem(AUTH_TOKEN_KEY);
            applyRoleUIState('guest', 'General User', true);
            if (typeof window.closeTopologyInspector === 'function') window.closeTopologyInspector();
        } else {
            openAuthGate(true);
        }
    });

    document.getElementById('settings-auth-switch-btn')?.addEventListener('click', () => {
        document.getElementById('auth-nav-btn')?.click();
    });

    document.getElementById('auth-setup-form')?.addEventListener('submit', async (e) => {
        e.preventDefault();
        const username = document.getElementById('setup-username')?.value.trim();
        const password = document.getElementById('setup-password')?.value || '';
        const confirmPw = document.getElementById('setup-password-confirm')?.value || '';
        const submitBtn = document.getElementById('auth-setup-submit');

        if (password !== confirmPw) {
            showAuthError('Passwords do not match.');
            return;
        }

        if (submitBtn) submitBtn.disabled = true;
        showAuthError('');

        try {
            const res = await fetch(`${API_BASE_URL}/auth/setup`, {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ username, password })
            });
            const data = await res.json();
            if (!data.success) {
                showAuthError(data.error || 'Root admin setup failed.');
                return;
            }
            isSetupRequired = false;
            sessionStorage.setItem(AUTH_TOKEN_KEY, data.token);
            applyRoleUIState('admin', data.username);
            closeAuthGate();
        } catch (err) {
            showAuthError('Failed to connect to Flask backend.');
        } finally {
            if (submitBtn) submitBtn.disabled = false;
        }
    });

    document.getElementById('auth-login-form')?.addEventListener('submit', async (e) => {
        e.preventDefault();
        const username = document.getElementById('login-username')?.value.trim();
        const password = document.getElementById('login-password')?.value || '';
        const submitBtn = document.getElementById('auth-login-submit');

        if (submitBtn) submitBtn.disabled = true;
        showAuthError('');

        try {
            const res = await fetch(`${API_BASE_URL}/auth/login`, {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ username, password })
            });
            const data = await res.json();
            if (!data.success) {
                showAuthError(data.error || 'Invalid credentials.');
                return;
            }
            sessionStorage.setItem(AUTH_TOKEN_KEY, data.token);
            document.getElementById('login-password').value = '';
            applyRoleUIState('admin', data.username);
            closeAuthGate();
        } catch (err) {
            showAuthError('Failed to connect to Flask backend.');
        } finally {
            if (submitBtn) submitBtn.disabled = false;
        }
    });

    document.getElementById('admin-password-form')?.addEventListener('submit', async (e) => {
        e.preventDefault();
        const current_password = document.getElementById('current-admin-pw')?.value || '';
        const new_password = document.getElementById('new-admin-pw')?.value || '';
        const feedback = document.getElementById('admin-pw-feedback');

        try {
            const res = await fetch(`${API_BASE_URL}/auth/password`, {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ current_password, new_password })
            });
            const data = await res.json();
            if (feedback) {
                feedback.style.display = 'block';
                feedback.style.color = data.success ? 'var(--color-online)' : '#FF6B8B';
                feedback.textContent = data.success ? data.message : (data.error || 'Password update failed.');
            }
            if (data.success) e.target.reset();
        } catch (err) {
            if (feedback) {
                feedback.style.display = 'block';
                feedback.style.color = '#FF6B8B';
                feedback.textContent = 'Failed to communicate with backend.';
            }
        }
    });

    let isBackendOnline = false;
    const INVENTORY_CACHE_KEY = 'aurelis-persistent-inventory-v1';

    const KNOWN_GATEWAYS_KEY = 'aurelis-known-gateways-v1';

    function getKnownGateways() {
        try {
            const raw = localStorage.getItem(KNOWN_GATEWAYS_KEY);
            return new Set(raw ? JSON.parse(raw) : []);
        } catch {
            return new Set();
        }
    }

    function rememberGatewayIp(ip) {
        if (!ip) return;
        const set = getKnownGateways();
        if (!set.has(ip)) {
            set.add(ip);
            try {
                localStorage.setItem(KNOWN_GATEWAYS_KEY, JSON.stringify([...set]));
            } catch { }
        }
    }

    // Fetch Initial Network Info
    async function fetchNetworkInfo() {
        const ipDisplay = document.getElementById('gateway-ip-display');
        const statusText = document.querySelector('.status-text');
        const statusDot = document.querySelector('.status-dot');

        try {
            const response = await fetch(`${API_BASE_URL}/network/info`);
            const data = await response.json();

            if (data.success) {
                isBackendOnline = true;
                window.aurelisLocalIp = data.local_ip;
                window.aurelisGatewayIp = data.gateway_ip || null;
                if (window.aurelisGatewayIp) rememberGatewayIp(window.aurelisGatewayIp);
                window.aurelisSubnet = data.network_cidr || '';
                ipDisplay.textContent = `SUBNET: ${data.network_cidr} (HOST: ${data.local_ip})`;
                statusText.textContent = "Network Monitoring Active";
                statusDot.className = "status-dot online";
                syncDiagnosticsGatewayContext();
            } else {
                throw new Error(data.error);
            }
        } catch (error) {
            console.error("Failed to fetch network info:", error);
            isBackendOnline = false;
            if (ipDisplay) ipDisplay.textContent = "API DISCONNECTED";
            if (statusText) statusText.textContent = "Backend Offline";
            if (statusDot) statusDot.className = "status-dot offline";

            const lastScanEl = document.querySelector('.last-scan span');
            if (lastScanEl) lastScanEl.textContent = "Connection Lost";

            // Keep persistent inventory visible as Offline while keeping Overview Preview live-only
            deviceTracker.forEach(dev => {
                dev.status = 'offline';
                dev.missedScans = 3;
                dev.seenInCurrentSession = false;
            });
            renderDevices();
        }
    }

    window.findGatewayDevice = function (devices) {
        if (!devices || devices.length === 0) return null;
        if (window.aurelisGatewayIp) {
            const exact = devices.find(d => d.ip_address === window.aurelisGatewayIp);
            if (exact) return exact;
        }
        return devices.find(d => d.ip_address.endsWith('.1') || d.ip_address.endsWith('.254')) || null;
    };

    // Persistent State Tracker & UI Rendering Engine
    const deviceTracker = new Map(); // Tracks devices by MAC Address across multiple scans

    const scanBtn = document.getElementById('scan-network-btn');
    const metricDiscovered = document.getElementById('metric-discovered');
    const metricReachable = document.getElementById('metric-reachable');
    const deviceTableBody = document.getElementById('device-table-body');
    const fullInventoryBody = document.getElementById('full-inventory-body');


    // Overview Dashboard Variables
    let deviceStatusDonutInstance = null;
    let overviewPerformanceInstance = null;
    let lastDonutStateKey = '';
    const donutValReachable = document.getElementById('donut-val-reachable');
    const donutValUnreachable = document.getElementById('donut-val-unreachable');
    const recentActivityList = document.getElementById('recent-activity-list');

    const OFFLINE_MISSED_SCANS_THRESHOLD = 3;

    function normalizeDeviceStatus(rawStatus) {
        const st = (rawStatus || 'offline').toLowerCase();
        if (st === 'reachable' || st === 'online') return 'reachable';
        if (st === 'unreachable') return 'unreachable';
        return 'offline';
    }

    function getStatusRank(status) {
        const st = normalizeDeviceStatus(status);
        if (st === 'reachable') return 0;
        if (st === 'unreachable') return 1;
        return 2;
    }

    // Initialize empty 2-State Live Semi-Donut Chart (Reachable vs. Unreachable)
    function initDeviceStatusDonut() {
        const ctx = document.getElementById('device-status-donut');
        if (!ctx) return;

        deviceStatusDonutInstance = new Chart(ctx.getContext('2d'), {
            type: 'doughnut',
            data: {
                labels: ['Reachable', 'Unreachable'],
                datasets: [{
                    data: [0, 100],
                    backgroundColor: ['#51A7F8', '#191B21'],
                    borderWidth: 0,
                    hoverOffset: 4
                }]
            },
            options: {
                responsive: true,
                maintainAspectRatio: false,
                rotation: -90,
                circumference: 180,
                cutout: '75%',
                plugins: {
                    legend: { display: false },
                    tooltip: { enabled: false }
                }
            }
        });
    }

    initDeviceStatusDonut();

    // Phase 10: Render Network Performance Line Chart
    // Phase 10: Initial Load of Network Performance History

    // Custom Chart.js Plugin to add a white neon glow to line datasets
    const neonGlowPlugin = {
        id: 'neonGlow',
        beforeDatasetDraw(chart, args, options) {
            const ctx = chart.ctx;
            if (chart.config.type === 'line' && args.meta.type === 'line') {
                ctx.save();

                // Set the glow color strictly to white, ignoring the dataset's border color
                ctx.shadowColor = '#ee7c97b6';

                // Tip: If pure white is too intense, use an rgba value like 'rgba(255, 255, 255, 0.6)'
                ctx.shadowBlur = 20;
                ctx.shadowOffsetX = 0;
                ctx.shadowOffsetY = 0;
            }
        },
        afterDatasetDraw(chart, args, options) {
            chart.ctx.restore();
        }
    };

    function formatChartDateTime(dateObj) {
        if (!dateObj || isNaN(dateObj.getTime())) return '--';
        const datePart = dateObj.toLocaleDateString([], { month: 'short', day: '2-digit', year: 'numeric' });
        const timePart = dateObj.toLocaleTimeString([], { hour12: false });
        return `${datePart} • ${timePart}`;
    }

    async function updateNetworkPerformanceChart() {

        if (typeof DESIGN_MODE !== 'undefined' && DESIGN_MODE) return;

        const perfCtx = document.getElementById('overview-performance-chart');
        if (!perfCtx) return;

        const ctx = perfCtx.getContext('2d');

        // Define Gradient
        let perfGradient = ctx.createLinearGradient(0, 0, 0, 400);

        perfGradient.addColorStop(0, 'rgba(232, 112, 140, 0.4)');
        perfGradient.addColorStop(0.4, 'rgba(226, 99, 129, 0.2)');
        perfGradient.addColorStop(1, 'rgba(234, 123, 148, 0.0)');

        let initialLabels = [];
        let initialFullDates = [];
        let initialData = [];

        try {
            const response = await fetch(`${API_BASE_URL}/network/performance`);
            const result = await response.json();

            if (result.success && result.data.length > 0) {
                initialLabels = result.labels.map(utcStr => {
                    const dateObj = new Date(utcStr.replace(' ', 'T') + 'Z');
                    return dateObj.toLocaleTimeString([], { hour12: false });
                });
                initialFullDates = result.labels.map(utcStr => {
                    const dateObj = new Date(utcStr.replace(' ', 'T') + 'Z');
                    return formatChartDateTime(dateObj);
                });
                initialData = result.data;
            }
        } catch (error) {
            console.warn("No performance history found, starting fresh:", error);
        }

        // Destroy existing chart if recreating
        if (overviewPerformanceInstance) overviewPerformanceInstance.destroy();

        // ALWAYS build the chart shell so the live pusher has a target
        overviewPerformanceInstance = new Chart(ctx, {
            type: 'line',
            data: {
                labels: initialLabels,
                datasets: [{
                    label: 'Total Connected Devices',
                    data: initialData,
                    borderColor: '#f8beccff',
                    backgroundColor: perfGradient,
                    borderWidth: 3,
                    fill: true,
                    tension: 0.4,
                    pointBackgroundColor: '#000000ff',
                    pointBorderColor: '#f8beccff',
                    pointBorderWidth: 2,
                    pointRadius: 4,
                    pointHoverRadius: 7
                }]
            },
            options: {
                responsive: true,
                maintainAspectRatio: false,
                animation: { duration: 800, easing: 'easeOutQuart' },
                plugins: {
                    legend: { display: false },
                    tooltip: {
                        backgroundColor: 'rgba(25, 27, 33, 0.94)',
                        titleFont: { family: 'Space Mono', size: 11 },
                        bodyFont: { family: 'Unbounded', size: 14 },
                        callbacks: {
                            title: (items) => {
                                const idx = items[0]?.dataIndex ?? 0;
                                return overviewPerformanceInstance?.fullDateLabels?.[idx] || items[0]?.label || '';
                            }
                        }
                    }
                },
                scales: {
                    y: {
                        grid: { color: 'rgba(255,255,255,0.05)' },
                        ticks: { color: '#a7a9b2', stepSize: 1 },
                        beginAtZero: true
                    },
                    x: {
                        grid: { display: false },
                        ticks: {
                            color: '#a7a9b2',
                            maxTicksLimit: 5,
                            maxRotation: 0
                        }
                    }
                }
            },
            plugins: [neonGlowPlugin]
        });

        overviewPerformanceInstance.fullDateLabels = initialFullDates;
    }

    // Phase 10: Push Live Data to Chart directly from Frontend state
    function pushLiveNetworkPerformanceData(deviceCount, scanTimestampSec = null) {
        if (!overviewPerformanceInstance) return;

        const nowObj = scanTimestampSec ? new Date(scanTimestampSec * 1000) : new Date();
        const nowString = nowObj.toLocaleTimeString([], { hour12: false });
        const fullDateStr = formatChartDateTime(nowObj);

        overviewPerformanceInstance.data.labels.push(nowString);
        overviewPerformanceInstance.fullDateLabels = overviewPerformanceInstance.fullDateLabels || [];
        overviewPerformanceInstance.fullDateLabels.push(fullDateStr);
        overviewPerformanceInstance.data.datasets[0].data.push(deviceCount);

        if (overviewPerformanceInstance.data.labels.length > 10) {
            overviewPerformanceInstance.data.labels.shift();
            overviewPerformanceInstance.fullDateLabels.shift();
            overviewPerformanceInstance.data.datasets[0].data.shift();
        }

        overviewPerformanceInstance.update('none');
    }

    // Keyed Node DOM Reconciliation Helper (Fixes innerHTML thrashing)
    function getDeviceShapeClass(deviceType) {
        if (deviceType === 'randomized') return 'pyramid-randomized';
        if (deviceType === 'laptop') return 'circle-laptop';
        if (deviceType === 'iot') return 'circle-iot';
        if (deviceType === 'other') return 'circle-other';
        return 'circle-mobile';
    }

    function saveInventoryToCache() {
        try {
            const serialized = Array.from(deviceTracker.values()).map(d => ({
                ...d,
                firstSeen: d.firstSeen instanceof Date ? d.firstSeen.toISOString() : d.firstSeen
            }));
            localStorage.setItem(INVENTORY_CACHE_KEY, JSON.stringify(serialized));
        } catch (e) {
            console.warn('Unable to cache persistent inventory:', e);
        }
    }

    function parseDeviceTimestamp(rawTs) {
        if (!rawTs) return new Date();
        if (rawTs instanceof Date) return rawTs;
        const parsed = new Date(typeof rawTs === 'string' && !rawTs.includes('T') ? rawTs.replace(' ', 'T') + 'Z' : rawTs);
        return isNaN(parsed.getTime()) ? new Date() : parsed;
    }

    async function hydratePersistentInventory() {
        // 1. Instant local cache load (keeps Device Inventory populated even when Flask is stopped)
        try {
            const cachedRaw = localStorage.getItem(INVENTORY_CACHE_KEY);
            if (cachedRaw) {
                const cachedList = JSON.parse(cachedRaw);
                cachedList.forEach(dev => {
                    if (!dev.mac_address) return;
                    deviceTracker.set(dev.mac_address, {
                        ...dev,
                        status: 'offline',
                        missedScans: 3,
                        seenInCurrentSession: false,
                        firstSeen: parseDeviceTimestamp(dev.firstSeen)
                    });
                });
                renderDevices();
            }
        } catch (e) {
            console.warn('Failed to restore cached inventory:', e);
        }

        // 2. Merge authoritative SQLite persistent inventory when backend is reachable
        try {
            const res = await fetch(`${API_BASE_URL}/devices/inventory`);
            const data = await res.json();
            if (data.success && Array.isArray(data.devices)) {
                data.devices.forEach(dev => {
                    if (!dev.mac_address) return;
                    const existing = deviceTracker.get(dev.mac_address);
                    if (!existing) {
                        deviceTracker.set(dev.mac_address, {
                            ...dev,
                            status: 'offline',
                            missedScans: 3,
                            seenInCurrentSession: false,
                            firstSeen: parseDeviceTimestamp(dev.last_seen)
                        });
                    } else {
                        existing.custom_name = dev.custom_name || existing.custom_name;
                        existing.hostname = dev.custom_name || dev.hostname || existing.hostname;
                        existing.device_type = dev.device_type || existing.device_type;
                        existing.is_trusted = Boolean(dev.is_trusted || existing.is_trusted);
                    }
                });
                saveInventoryToCache();
                renderDevices();
            }
        } catch (err) {
            // Backend offline — local cache already rendered above
        }
    }

    async function removeOfflineInventoryDevice(macAddress) {
        deviceTracker.delete(macAddress);
        saveInventoryToCache();
        renderDevices();
        try {
            await fetch(`${API_BASE_URL}/devices/inventory/${encodeURIComponent(macAddress)}`, {
                method: 'DELETE'
            });
        } catch (err) {
            console.warn('Offline delete will sync on next backend connection:', err);
        }
    }

    function updateDeviceTable(tbodyElement, devices, options = {}) {
        if (!tbodyElement) return;
        const { allowDeleteInactive = false, emptyMessage = 'No network has been scanned yet.' } = options;

        if (devices.length === 0) {
            tbodyElement.innerHTML = `
                <tr>
                    <td colspan="6" style="text-align:center; opacity:0.5;">${emptyMessage}</td>
                </tr>
            `;
            return;
        }

        if (tbodyElement.querySelector('td[colspan]')) {
            tbodyElement.innerHTML = '';
        }

        const existingRows = new Map();
        Array.from(tbodyElement.children).forEach(row => {
            const mac = row.getAttribute('data-mac');
            if (mac) existingRows.set(mac, row);
        });

        const targetMacs = new Set(devices.map(d => d.mac_address));
        existingRows.forEach((row, mac) => {
            if (!targetMacs.has(mac)) row.remove();
        });

        devices.forEach((device, index) => {
            const timeString = device.firstSeen.toLocaleTimeString([], { hour12: false });
            const state = normalizeDeviceStatus(device.status);

            let badgeClass = 'badge-offline';
            let displayStatus = 'Offline';

            if (state === 'reachable') {
                badgeClass = 'badge-online';
                const tier = (device.reachability_tier || 'ICMP').toUpperCase();
                displayStatus = tier !== 'ICMP' ? `Reachable (${tier})` : 'Reachable';
            } else if (state === 'unreachable') {
                badgeClass = 'badge-unreachable';
                displayStatus = 'Unreachable';
            }

            const isInactive = state !== 'reachable';
            const shapeClass = getDeviceShapeClass(device.device_type);
            const trustHTML = device.is_trusted ? `<span class="trust-pill">TRUSTED</span>` : '';
            const policy = device.traffic_policy;
            const policyHTML = policy
                ? (policy.mode === 'block'
                    ? `<span class="policy-pill policy-blocked">BLOCKED</span>`
                    : `<span class="policy-pill policy-guest">GUEST ${policy.bandwidth_kbps}K${policy.lan_isolated ? ' • ISO' : ''}</span>`)
                : '';
            const nameCellHTML = `<span class="device-name-cell"><span class="legend-shape ${shapeClass}" title="${(device.device_type || 'mobile').toUpperCase()}"></span><span>${device.hostname}</span>${trustHTML}${policyHTML}</span>`;
            const deleteBtnHTML = (allowDeleteInactive && isInactive)
                ? `<button type="button" class="map-hud-edit-btn inventory-delete-btn" data-mac="${device.mac_address}" title="Remove Inactive Device">
                        <i data-lucide="trash-2" style="width: 14px; height: 14px;"></i>
                   </button>`
                : '';

            let row = existingRows.get(device.mac_address);

            if (row) {
                const cells = row.children;
                if (cells[0].innerHTML !== nameCellHTML) cells[0].innerHTML = nameCellHTML;
                if (cells[1].textContent !== device.ip_address) cells[1].textContent = device.ip_address;
                if (cells[2].textContent !== device.mac_address) cells[2].textContent = device.mac_address;
                if (cells[3].textContent !== timeString) cells[3].textContent = timeString;

                const badge = cells[4].querySelector('.badge');
                if (badge) {
                    const expectedClass = `badge ${badgeClass}`;
                    if (badge.className !== expectedClass) badge.className = expectedClass;
                    if (badge.textContent !== displayStatus) badge.textContent = displayStatus;
                }

                cells[5].setAttribute('data-admin-only', 'true');

                const hasDeleteBtn = Boolean(cells[5].querySelector('.inventory-delete-btn'));
                const wantsDeleteBtn = Boolean(deleteBtnHTML);
                if (hasDeleteBtn !== wantsDeleteBtn) {
                    cells[5].innerHTML = `
                        <button type="button" class="map-hud-edit-btn verify-device-btn" data-mac="${device.mac_address}" title="Label & Verify Hardware">
                            <i data-lucide="shield-check" style="width: 14px; height: 14px;"></i>
                        </button>
                        ${deleteBtnHTML}
                    `;
                    cells[5].querySelector('.verify-device-btn')?.addEventListener('click', () => openVerifyModal(device.mac_address));
                    cells[5].querySelector('.inventory-delete-btn')?.addEventListener('click', () => removeOfflineInventoryDevice(device.mac_address));
                    refreshIcons(cells[5]);
                }

                if (tbodyElement.children[index] !== row) {
                    tbodyElement.insertBefore(row, tbodyElement.children[index] || null);
                }
            } else {
                row = document.createElement('tr');
                row.setAttribute('data-mac', device.mac_address);
                row.innerHTML = `
                    <td>${nameCellHTML}</td>
                    <td class="font-mono">${device.ip_address}</td>
                    <td class="font-mono">${device.mac_address}</td>
                    <td class="font-mono" style="opacity: 0.7;">${timeString}</td>
                    <td><span class="badge ${badgeClass}">${displayStatus}</span></td>
                    <td data-admin-only="true" style="text-align: right; white-space: nowrap;">
                        <button type="button" class="map-hud-edit-btn verify-device-btn" data-mac="${device.mac_address}" title="Label & Verify Hardware">
                            <i data-lucide="shield-check" style="width: 14px; height: 14px;"></i>
                        </button>
                        ${deleteBtnHTML}
                    </td>
                `;
                row.querySelector('.verify-device-btn').addEventListener('click', () => openVerifyModal(device.mac_address));
                row.querySelector('.inventory-delete-btn')?.addEventListener('click', () => removeOfflineInventoryDevice(device.mac_address));
                tbodyElement.insertBefore(row, tbodyElement.children[index] || null);
                refreshIcons(row);
            }
        });
    }

    function renderDevices() {
        const allDevices = Array.from(deviceTracker.values()).sort((a, b) => b.firstSeen - a.firstSeen);
        syncDiagnosticsGatewayContext();

        // Live Active Devices: only Reachable and transient Unreachable hosts (aged-out Offline stays in Inventory)
        const activeSessionDevices = isBackendOnline
            ? allDevices
                .filter(d => normalizeDeviceStatus(d.status) !== 'offline')
                .sort((a, b) => {
                    const rankDiff = getStatusRank(a.status) - getStatusRank(b.status);
                    return rankDiff !== 0 ? rankDiff : b.firstSeen - a.firstSeen;
                })
            : [];

        if (deviceTableBody) {
            updateDeviceTable(deviceTableBody, activeSessionDevices.slice(0, 10), {
                allowDeleteInactive: false,
                emptyMessage: isBackendOnline
                    ? 'No active reachable devices detected in latest scan.'
                    : 'No network has been scanned yet.'
            });
        }

        // Full Device Inventory: persistent across disconnects & refreshes (Reachable -> Unreachable -> Offline)
        const inventorySorted = [...allDevices].sort((a, b) => {
            const rankDiff = getStatusRank(a.status) - getStatusRank(b.status);
            if (rankDiff !== 0) return rankDiff;
            return b.firstSeen - a.firstSeen;
        });

        if (fullInventoryBody) {
            updateDeviceTable(fullInventoryBody, inventorySorted, {
                allowDeleteInactive: true,
                emptyMessage: 'No devices discovered yet. Run a network scan to populate inventory.'
            });
        }

        // Live Session 2-State Counts (drives Overview KPI cards and Semi-Donut)
        const total = activeSessionDevices.length;
        let reachableCount = 0;
        let unreachableCount = 0;

        activeSessionDevices.forEach(d => {
            const st = normalizeDeviceStatus(d.status);
            if (st === 'reachable') reachableCount++;
            else if (st === 'unreachable') unreachableCount++;
        });

        if (metricReachable) metricReachable.textContent = total > 0 ? reachableCount : '--';
        if (metricDiscovered) metricDiscovered.textContent = total > 0 ? total : '--';

        const labelReachable = document.querySelector('.reachable-label');
        const labelUnreachable = document.querySelector('.unreachable-label');

        if (donutValReachable) donutValReachable.textContent = reachableCount;
        if (donutValUnreachable) donutValUnreachable.textContent = unreachableCount;

        if (deviceStatusDonutInstance) {
            const donutStateKey = `${reachableCount}:${unreachableCount}`;
            if (donutStateKey !== lastDonutStateKey) {
                lastDonutStateKey = donutStateKey;

                if (total === 0) {
                    deviceStatusDonutInstance.data.datasets[0].data = [0, 100];
                    deviceStatusDonutInstance.data.datasets[0].backgroundColor = ['#51A7F8', '#191B21'];
                    [labelReachable, labelUnreachable].forEach(el => {
                        if (el) el.style.opacity = '0';
                    });
                    deviceStatusDonutInstance.update();
                } else {
                    deviceStatusDonutInstance.data.datasets[0].data = [reachableCount, unreachableCount];
                    deviceStatusDonutInstance.data.datasets[0].backgroundColor = ['#51A7F8', '#FFB347'];
                    deviceStatusDonutInstance.update();

                    const meta = deviceStatusDonutInstance.getDatasetMeta(0);
                    const centerX = meta.data[0].x;
                    const centerY = meta.data[0].y;
                    const arcRadius = (meta.data[0].outerRadius + meta.data[0].innerRadius) / 2;

                    const segments = [
                        { count: reachableCount, el: labelReachable, arc: meta.data[0] },
                        { count: unreachableCount, el: labelUnreachable, arc: meta.data[1] }
                    ];

                    const activeSegments = segments.filter(s => s.count > 0);
                    segments.forEach(s => {
                        if (!s.el) return;
                        if (s.count <= 0 || !s.arc) {
                            s.el.style.opacity = '0';
                            return;
                        }
                        if (activeSegments.length === 1) {
                            s.el.style.left = `${centerX}px`;
                            s.el.style.top = `${centerY - arcRadius}px`;
                        } else {
                            const mid = s.arc.startAngle + (s.arc.endAngle - s.arc.startAngle) / 2;
                            s.el.style.left = `${centerX + Math.cos(mid) * arcRadius}px`;
                            s.el.style.top = `${centerY + Math.sin(mid) * arcRadius}px`;
                        }
                        s.el.style.opacity = '1';
                    });
                }
            }
        }
    }

    // ==========================================
    // Network Scan Master State Machine & Timers
    // ==========================================
    let uiTimerId = null;
    let scanElapsedSeconds = 0;
    let restRemainingSeconds = 0;
    let isCurrentlyScanning = false;
    let lastDeviceSyncSignature = '';

    function setScanButtonState(state, seconds = 0) {
        if (!scanBtn) return;
        const mapScanTitle = document.getElementById('map-scan-title');
        const mapScanSub = document.getElementById('map-scan-sub');

        if (state === 'scanning') {
            scanBtn.disabled = true;
            // Only inject the radar SVG once so the spin animation never resets/flickers
            if (scanBtn.dataset.btnState !== 'scanning') {
                scanBtn.dataset.btnState = 'scanning';
                scanBtn.innerHTML = `<i data-lucide="radar" class="map-scan-spinner" style="width: 15px; height: 15px;"></i> <span>Scanning (<span id="scan-btn-sec">${seconds}</span>s)</span>`;
                refreshIcons(scanBtn);
            } else {
                const secEl = document.getElementById('scan-btn-sec');
                if (secEl) secEl.textContent = seconds;
            }
            if (mapScanTitle) mapScanTitle.textContent = 'Scanning Network Topology...';
            if (mapScanSub) mapScanSub.textContent = `Discovering local gateway & nodes (${seconds}s elapsed)`;
        } else if (state === 'resting') {
            scanBtn.disabled = false;
            if (scanBtn.dataset.btnState !== 'resting') {
                scanBtn.dataset.btnState = 'resting';
                scanBtn.innerHTML = `<i data-lucide="clock" style="width: 14px; height: 14px;"></i> <span>Next scan in <span id="scan-btn-sec">${seconds}</span>s</span>`;
                refreshIcons(scanBtn);
            } else {
                const secEl = document.getElementById('scan-btn-sec');
                if (secEl) secEl.textContent = seconds;
            }
            if (deviceTracker.size === 0 && mapScanSub) {
                mapScanSub.textContent = `Next automatic sweep in ${seconds}s`;
            }
        } else if (state === 'manual') {
            scanBtn.disabled = false;
            if (scanBtn.dataset.btnState !== 'manual') {
                scanBtn.dataset.btnState = 'manual';
                scanBtn.innerHTML = `<i data-lucide="refresh-cw" style="width: 14px; height: 14px;"></i> Scan Network`;
                refreshIcons(scanBtn);
            }
            if (deviceTracker.size === 0 && mapScanTitle && mapScanSub) {
                mapScanTitle.textContent = 'No Topology Data Yet';
                mapScanSub.textContent = 'Click "Scan Network" on Overview to map devices';
            }
        }
    }

    async function fetchAndSyncNetworkState(triggerNewScan = false) {
        try {
            const url = triggerNewScan ? `${API_BASE_URL}/devices?trigger=true` : `${API_BASE_URL}/devices`;
            const response = await fetch(url);
            const data = await response.json();

            if (!data.success) return;

            // Sync subnet, gateway & disconnected state dynamically on every poll
            const ipDisplay = document.getElementById('gateway-ip-display');
            const statusText = document.querySelector('.status-text');
            const statusDot = document.querySelector('.status-dot');

            window.aurelisNetworkConnected = data.network_connected !== false;
            if (data.local_ip) window.aurelisLocalIp = data.local_ip;
            if (data.network_cidr) window.aurelisSubnet = data.network_cidr;
            window.aurelisGatewayIp = data.gateway_ip || null;

            if (!window.aurelisNetworkConnected) {
                if (ipDisplay) ipDisplay.textContent = 'NETWORK DISCONNECTED';
                if (statusText) statusText.textContent = 'Wi-Fi / LAN Disconnected';
                if (statusDot) statusDot.className = 'status-dot offline';

                deviceTracker.forEach(dev => {
                    dev.status = 'offline';
                    dev.missedScans = 3;
                    dev.seenInCurrentSession = false;
                });
                saveInventoryToCache();
                renderDevices();
                syncDiagnosticsGatewayContext();
                if (document.getElementById('map')?.classList.contains('active')) {
                    drawNetworkMap();
                }
            } else {
                if (ipDisplay && data.network_cidr && data.local_ip) {
                    ipDisplay.textContent = `SUBNET: ${data.network_cidr} (HOST: ${data.local_ip})`;
                }
                if (statusText) statusText.textContent = 'Network Monitoring Active';
                if (statusDot) statusDot.className = 'status-dot online';
            }

            if (data.gateway_ip) {
                window.aurelisGatewayIp = data.gateway_ip;
                rememberGatewayIp(data.gateway_ip);
            }

            // --- NEW: Update Top Bar Last Scan Time ---
            const lastScanEl = document.querySelector('.last-scan span');
            if (lastScanEl && data.last_scanned) {
                // Convert UNIX timestamp from backend to localized time string
                const scanTime = new Date(data.last_scanned * 1000).toLocaleTimeString([], { hour12: false });
                lastScanEl.textContent = `Last Scan: ${scanTime}`;
            }
            // ------------------------------------------

            // 1. Instantly Inject UI Metrics (Zero Wait on Refresh)
            if (data.gateway_health) {
                const latencyMetric = document.getElementById('metric-latency-val');
                const lossMetric = document.getElementById('metric-loss-val');
                if (latencyMetric) latencyMetric.innerHTML = `${data.gateway_health.latency} <span class="unit">ms</span>`;
                if (lossMetric) lossMetric.innerHTML = `${data.gateway_health.loss} <span class="unit">%</span>`;
            }

            let newDevicesFound = 0;
            let lastNewDeviceName = "";

            isBackendOnline = true;
            const incomingSignature = `${data.last_scanned || ''}|${data.devices.length}|` +
                data.devices.map(d => `${d.mac_address}:${d.ip_address}:${d.status}:${d.reachability_tier || 'ICMP'}:${d.hostname}:${d.device_type}:${d.is_trusted}:${d.traffic_policy ? d.traffic_policy.mode + d.traffic_policy.bandwidth_kbps : 'none'}`).join(',');

            if (incomingSignature !== lastDeviceSyncSignature) {
                lastDeviceSyncSignature = incomingSignature;

                const activeMacs = new Set();

                data.devices.forEach(device => {
                    activeMacs.add(device.mac_address.toLowerCase());
                    const incomingStatus = normalizeDeviceStatus(device.status || 'reachable');

                    if (!deviceTracker.has(device.mac_address)) {
                        const cleanHost = (device.hostname || '').trim().toLowerCase();
                        if (cleanHost && cleanHost !== 'unknown') {
                            for (const [oldMac, oldDev] of deviceTracker.entries()) {
                                const oldInactive = normalizeDeviceStatus(oldDev.status) !== 'reachable';
                                const oldHost = (oldDev.hostname || '').trim().toLowerCase();
                                if (oldInactive && oldHost === cleanHost && (oldDev.is_trusted || oldDev.custom_name)) {
                                    device.custom_name = oldDev.custom_name || device.custom_name;
                                    device.hostname = oldDev.custom_name || device.hostname;
                                    device.device_type = oldDev.device_type || device.device_type;
                                    device.is_trusted = oldDev.is_trusted;
                                    deviceTracker.delete(oldMac);
                                    break;
                                }
                            }
                        }

                        device.status = incomingStatus;
                        device.missedScans = incomingStatus === 'reachable' ? 0 : 1;
                        device.seenInCurrentSession = true;
                        device.firstSeen = new Date();
                        device.traffic_policy = device.traffic_policy || null; // <-- FIX: use `device`, not `existing`
                        deviceTracker.set(device.mac_address, device);
                        newDevicesFound++;
                        lastNewDeviceName = device.hostname || device.ip_address;
                    } else {
                        const existing = deviceTracker.get(device.mac_address);
                        existing.status = incomingStatus;
                        existing.reachability_tier = device.reachability_tier || existing.reachability_tier || 'ICMP';
                        existing.seenInCurrentSession = true;
                        existing.ip_address = device.ip_address;
                        existing.hostname = device.hostname;
                        existing.raw_hostname = device.raw_hostname || existing.raw_hostname;
                        existing.custom_name = device.custom_name;
                        existing.device_type = device.device_type || existing.device_type;
                        existing.vendor = device.vendor || existing.vendor;
                        existing.is_randomized = device.is_randomized;
                        existing.is_trusted = device.is_trusted;
                        existing.traffic_policy = device.traffic_policy || null;
                        if (incomingStatus === 'reachable') {
                            existing.missedScans = 0;
                            existing.firstSeen = new Date();
                        } else {
                            existing.missedScans = Math.max(1, existing.missedScans || 1);
                        }
                    }
                });

                // Age absent hosts: 1–2 missed sweeps = Unreachable, >=3 missed sweeps = Offline
                if (!data.is_scanning && data.devices.length > 0) {
                    deviceTracker.forEach((dev, mac) => {
                        if (!activeMacs.has(mac.toLowerCase())) {
                            if (normalizeDeviceStatus(dev.status) === 'offline') return;
                            dev.missedScans = (dev.missedScans || 0) + 1;
                            dev.status = dev.missedScans >= OFFLINE_MISSED_SCANS_THRESHOLD
                                ? 'offline'
                                : 'unreachable';
                        }
                    });
                }

                saveInventoryToCache();
                renderDevices();
            }

            // 2. Timer & State Management
            if (data.is_scanning) {
                // Backend is actively scanning. Start counting up.
                if (!isCurrentlyScanning) {
                    isCurrentlyScanning = true;
                    scanElapsedSeconds = 0;
                    clearInterval(uiTimerId);
                    setScanButtonState('scanning', scanElapsedSeconds);

                    uiTimerId = setInterval(() => {
                        scanElapsedSeconds++;
                        setScanButtonState('scanning', scanElapsedSeconds);
                    }, 1000);
                }

                // Fast-poll backend every 1 second to see when it finishes
                setTimeout(() => fetchAndSyncNetworkState(false), 1000);

            } else {
                // Scan is fully complete and resting phase begins.
                if (isCurrentlyScanning) {
                    isCurrentlyScanning = false;
                    clearInterval(uiTimerId);

                    const scannedDeviceCount = Array.isArray(data.devices)
                        ? data.devices.length
                        : Array.from(deviceTracker.values()).filter(d => normalizeDeviceStatus(d.status) !== 'offline').length;

                    // Update History & Activity ONLY when a scan transitions from active to finished
                    pushLiveNetworkPerformanceData(scannedDeviceCount, data.last_scanned);
                    const historySection = document.getElementById('history');
                    if (historySection && historySection.classList.contains('active')) fetchHistory();

                    // ---> NEW: TRIGGER LIVE ANALYTICS REFRESH <---
                    const reportsSection = document.getElementById('reports');
                    if (reportsSection && reportsSection.classList.contains('active')) {
                        loadAnalyticsDashboard();
                    }
                    // ---------------------------------------------

                    // --- NEW: Fix Topology Thrashing (Only redraw when scan finishes) ---
                    if (document.getElementById('map').classList.contains('active')) drawNetworkMap();

                    // ---> YOUR RECENT ACTIVITY LOGIC STRICTLY PRESERVED <---
                    if (recentActivityList) {
                        const now = new Date().toLocaleTimeString([], { hour12: false });
                        let activityHTML = `
                            <li>
                                <span class="activity-time">${now}</span>
                                <span class="activity-desc">Network scan completed. Found ${scannedDeviceCount} devices in ${scanElapsedSeconds}s.</span>
                            </li>
                        `;

                        if (newDevicesFound > 0) {
                            activityHTML = `
                                <li>
                                    <span class="activity-time" style="color: var(--color-online);">${now}</span>
                                    <span class="activity-desc">New device discovered: ${lastNewDeviceName}</span>
                                </li>
                            ` + activityHTML;
                        }

                        recentActivityList.insertAdjacentHTML('afterbegin', activityHTML);
                        while (recentActivityList.children.length > 3) {
                            recentActivityList.removeChild(recentActivityList.lastChild);
                        }
                    }
                }

                // Start the countdown timer for the next cycle
                const delaySetting = localStorage.getItem('aurelis-scan-interval') || '15000';
                const delayMs = parseInt(delaySetting, 10);

                if (delayMs === -1) {
                    // Manual Scans Only
                    setScanButtonState('manual');
                } else if (delayMs === 0) {
                    // Aggressive (0s rest) - Instantly trigger the next scan
                    setScanButtonState('resting', 0);
                    setTimeout(() => fetchAndSyncNetworkState(true), 500);
                } else {
                    // Balanced or Relaxed (Countdown)
                    restRemainingSeconds = delayMs / 1000;
                    setScanButtonState('resting', restRemainingSeconds);

                    clearInterval(uiTimerId);
                    uiTimerId = setInterval(() => {
                        restRemainingSeconds--;
                        if (restRemainingSeconds <= 0) {
                            clearInterval(uiTimerId);
                            // Timer hit zero, trigger the next scan automatically
                            fetchAndSyncNetworkState(true);
                        } else {
                            setScanButtonState('resting', restRemainingSeconds);
                        }
                    }, 1000);
                }
            }
        } catch (error) {
            console.error("Network state sync failed:", error);
            setScanButtonState('manual');
        }
    }

    if (scanBtn) {
        // Manual Override: Abort any resting countdown and force a fresh scan
        scanBtn.addEventListener('click', () => {
            clearInterval(uiTimerId);
            fetchAndSyncNetworkState(true);
        });
    }

    // Pause / Resume polling and WebGL dynamically based on Page Visibility API
    document.addEventListener('visibilitychange', () => {
        if (document.hidden) {
            if (window.networkTopology3D) {
                window.networkTopology3D.pause();
            }
        } else {
            if (window.networkTopology3D && document.getElementById('map')?.classList.contains('active')) {
                window.networkTopology3D.resume();
            }
            if (!isCurrentlyScanning) {
                fetchAndSyncNetworkState(false);
            }
        }
    });

    // ==========================================
    // Active Gateway Sync & Custom IP Selectors
    // ==========================================
    let lastSyncedGatewayIp = null;

    function syncDiagnosticsGatewayContext() {
        const allDevices = Array.from(deviceTracker.values());
        const gwDevice = window.findGatewayDevice ? window.findGatewayDevice(allDevices) : null;
        const activeGwIp = window.aurelisGatewayIp || gwDevice?.ip_address || '';
        const gwName = (gwDevice && gwDevice.hostname && gwDevice.hostname !== 'Unknown')
            ? gwDevice.hostname
            : 'Active Router / Hotspot';

        const contextEl = document.getElementById('ping-gateway-context');
        if (contextEl) {
            if (activeGwIp) {
                const subnetNote = window.aurelisSubnet ? ` • ${window.aurelisSubnet}` : '';
                contextEl.textContent = `Currently connected to: ${gwName} (${activeGwIp})${subnetNote}`;
            } else {
                contextEl.textContent = 'Currently connected to: Detecting gateway...';
            }
        }

        // Auto-populate Ping input whenever the network gateway changes (e.g. Wi-Fi <-> Hotspot)
        const pingField = document.getElementById('ping-target-input');
        if (pingField && activeGwIp && activeGwIp !== lastSyncedGatewayIp) {
            pingField.value = activeGwIp;
            lastSyncedGatewayIp = activeGwIp;
        }
    }

    function initCustomIpDropdowns() {
        const pairs = [
            { inputId: 'ping-target-input', menuId: 'ping-ip-dropdown' },
            { inputId: 'port-target-input', menuId: 'port-ip-dropdown' },
            { inputId: 'traceroute-target-input', menuId: 'traceroute-ip-dropdown' }
        ];

        function closeAllMenus(exceptMenu = null) {
            pairs.forEach(({ menuId }) => {
                const m = document.getElementById(menuId);
                if (m && m !== exceptMenu) m.classList.remove('is-open');
            });
        }

        pairs.forEach(({ inputId, menuId }) => {
            const input = document.getElementById(inputId);
            const menu = document.getElementById(menuId);
            const toggle = document.querySelector(`.ip-selector-toggle[data-for="${inputId}"]`);
            if (!input || !menu) return;

            function renderMenuItems(filterText = '') {
                const query = filterText.trim().toLowerCase();
                const allDevices = Array.from(deviceTracker.values()).sort((a, b) => {
                    const aIsGw = a.ip_address === window.aurelisGatewayIp ? -1 : 0;
                    const bIsGw = b.ip_address === window.aurelisGatewayIp ? -1 : 0;
                    if (aIsGw !== bIsGw) return aIsGw - bIsGw;
                    return b.firstSeen - a.firstSeen;
                });

                const filtered = query
                    ? allDevices.filter(d =>
                        d.ip_address.toLowerCase().includes(query) ||
                        (d.hostname || '').toLowerCase().includes(query) ||
                        (d.mac_address || '').toLowerCase().includes(query)
                    )
                    : allDevices;

                if (filtered.length === 0) {
                    menu.innerHTML = `<div style="padding: 10px 12px; font-size: 11.5px; opacity: 0.6;">No matching discovered hosts — type any custom IP to scan.</div>`;
                    return;
                }

                menu.innerHTML = filtered.map(d => {
                    const isGw = d.ip_address === window.aurelisGatewayIp;
                    const shapeClass = getDeviceShapeClass(d.device_type);
                    const gwBadge = isGw ? `<span class="ip-gw-tag">GATEWAY</span>` : '';
                    return `
                        <div class="ip-dropdown-item" data-ip="${d.ip_address}">
                            <div class="ip-dropdown-host">
                                <span class="legend-shape ${shapeClass}"></span>
                                <span>${d.hostname || 'Unknown'}</span>
                                ${gwBadge}
                            </div>
                            <div class="ip-dropdown-meta">
                                <strong style="color: var(--color-text-primary);">${d.ip_address}</strong><br>
                                <span style="opacity: 0.65;">${d.mac_address}</span>
                            </div>
                        </div>
                    `;
                }).join('');

                menu.querySelectorAll('.ip-dropdown-item').forEach(item => {
                    item.addEventListener('mousedown', (e) => {
                        e.preventDefault(); // Prevent input blur before selection completes
                        input.value = item.getAttribute('data-ip');
                        menu.classList.remove('is-open');
                    });
                });
            }

            input.addEventListener('focus', () => {
                closeAllMenus(menu);
                renderMenuItems('');
                menu.classList.add('is-open');
            });

            input.addEventListener('input', () => {
                renderMenuItems(input.value);
                menu.classList.add('is-open');
            });

            if (toggle) {
                toggle.addEventListener('mousedown', (e) => {
                    e.preventDefault();
                    e.stopPropagation();
                    const willOpen = !menu.classList.contains('is-open');
                    closeAllMenus();
                    if (willOpen) {
                        renderMenuItems('');
                        menu.classList.add('is-open');
                        input.focus();
                    }
                });
            }
        });

        document.addEventListener('mousedown', (e) => {
            if (!e.target.closest('.ip-selector-wrap')) {
                closeAllMenus();
            }
        });
    }

    initCustomIpDropdowns();

    // ==========================================
    // Targeted Ping Execution: Burst & Continuous Live Stream
    // ==========================================
    const runPingBtn = document.getElementById('run-ping-btn');
    const startLivePingBtn = document.getElementById('start-live-ping-btn');
    const stopLivePingBtn = document.getElementById('stop-live-ping-btn');
    const pingInput = document.getElementById('ping-target-input');
    const pingResultsPanel = document.getElementById('ping-results-panel');
    const livePingChartWrap = document.getElementById('live-ping-chart-wrap');
    const livePingStatusBadge = document.getElementById('live-ping-status-badge');
    const livePingStatusText = document.getElementById('live-ping-status-text');

    let activePingMode = 'burst';
    let livePingEventSource = null;
    let livePingChartInstance = null;
    let livePingSessionStats = null;

    function syncPingResultToDeviceTracker(ip, rawStatus, tier = 'ICMP') {
        const pingStatus = normalizeDeviceStatus(rawStatus);
        for (const [, device] of deviceTracker.entries()) {
            if (device.ip_address === ip) {
                device.status = pingStatus;
                if (pingStatus === 'reachable') {
                    device.reachability_tier = tier;
                    device.seenInCurrentSession = true;
                    device.missedScans = 0;
                    device.firstSeen = new Date();
                } else {
                    device.missedScans = Math.max(1, device.missedScans || 1);
                }
                break;
            }
        }
        saveInventoryToCache();
        renderDevices();
        if (document.getElementById('map')?.classList.contains('active')) {
            drawNetworkMap();
        }
    }

    function initLivePingChart() {
        const canvas = document.getElementById('live-ping-chart');
        if (!canvas) return;
        if (livePingChartInstance) livePingChartInstance.destroy();

        const ctx = canvas.getContext('2d');
        const grad = ctx.createLinearGradient(0, 0, 0, 210);
        grad.addColorStop(0, 'rgba(81, 167, 248, 0.35)');
        grad.addColorStop(1, 'rgba(81, 167, 248, 0.0)');

        livePingChartInstance = new Chart(ctx, {
            type: 'line',
            data: {
                labels: [],
                datasets: [
                    {
                        label: 'RTT (ms)',
                        data: [],
                        borderColor: '#51A7F8',
                        backgroundColor: grad,
                        borderWidth: 2,
                        fill: true,
                        tension: 0.3,
                        pointRadius: 3,
                        pointBackgroundColor: '#08090C',
                        pointBorderColor: '#51A7F8'
                    },
                    {
                        label: 'Jitter (ms)',
                        data: [],
                        borderColor: '#EA7B94',
                        backgroundColor: 'transparent',
                        borderWidth: 1.8,
                        borderDash: [4, 4],
                        fill: false,
                        tension: 0.3,
                        pointRadius: 2
                    }
                ]
            },
            options: {
                responsive: true,
                maintainAspectRatio: false,
                animation: false,
                plugins: {
                    legend: {
                        labels: { color: '#cbd5e1', font: { family: 'Space Mono', size: 11 } }
                    }
                },
                scales: {
                    y: {
                        beginAtZero: true,
                        grid: { color: 'rgba(255,255,255,0.06)' },
                        ticks: { color: '#a7a9b2' }
                    },
                    x: {
                        grid: { display: false },
                        ticks: { color: '#a7a9b2', maxTicksLimit: 8, maxRotation: 0 }
                    }
                }
            }
        });
    }

    async function stopAndCommitLivePing(commitToDb = true) {
        if (livePingEventSource) {
            livePingEventSource.close();
            livePingEventSource = null;
        }

        if (startLivePingBtn) startLivePingBtn.style.display = activePingMode === 'live' ? 'inline-flex' : 'none';
        if (stopLivePingBtn) stopLivePingBtn.style.display = 'none';
        if (pingInput) pingInput.disabled = false;

        if (livePingStatusBadge) {
            livePingStatusBadge.classList.remove('is-streaming');
        }
        if (livePingStatusText) {
            livePingStatusText.textContent = 'STREAM STOPPED • SUMMARY SAVED';
        }

        const snapshot = livePingSessionStats;
        livePingSessionStats = null;

        if (commitToDb && snapshot && snapshot.packets_sent > 0) {
            try {
                await fetch(`${API_BASE_URL}/diagnostics/ping/commit`, {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify(snapshot)
                });
                const historySection = document.getElementById('history');
                if (historySection && historySection.classList.contains('active')) fetchHistory();
                loadAnalyticsDashboard();
            } catch (err) {
                console.error('Failed to commit live ping summary:', err);
            }
        }
    }

    document.querySelectorAll('[data-ping-mode]').forEach(btn => {
        btn.addEventListener('click', async () => {
            const nextMode = btn.getAttribute('data-ping-mode');
            if (nextMode === activePingMode) return;

            if (livePingEventSource) {
                await stopAndCommitLivePing(true);
            }

            activePingMode = nextMode;
            document.querySelectorAll('[data-ping-mode]').forEach(b => {
                b.classList.toggle('active', b === btn);
            });

            if (activePingMode === 'burst') {
                if (runPingBtn) runPingBtn.style.display = 'inline-flex';
                if (startLivePingBtn) startLivePingBtn.style.display = 'none';
                if (stopLivePingBtn) stopLivePingBtn.style.display = 'none';
                if (livePingChartWrap) livePingChartWrap.style.display = 'none';
                if (livePingStatusBadge) livePingStatusBadge.style.display = 'none';
            } else {
                if (runPingBtn) runPingBtn.style.display = 'none';
                if (startLivePingBtn) startLivePingBtn.style.display = 'inline-flex';
                if (stopLivePingBtn) stopLivePingBtn.style.display = 'none';
            }
        });
    });

    if (runPingBtn) {
        runPingBtn.addEventListener('click', async () => {
            const ip = pingInput?.value.trim();
            if (!ip) {
                alert("Please enter a valid IP address.");
                return;
            }

            runPingBtn.disabled = true;
            runPingBtn.innerHTML = `<i data-lucide="loader" class="map-scan-spinner" style="width: 14px; height: 14px;"></i> Probing...`;
            refreshIcons(runPingBtn);

            try {
                const response = await fetch(`${API_BASE_URL}/diagnostics/ping`, {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({ ip_address: ip, count: 4 })
                });
                const result = await response.json();

                if (result.success) {
                    const data = result.data;
                    const tier = (data.probe_method || 'ICMP').toUpperCase();
                    if (pingResultsPanel) pingResultsPanel.style.display = 'block';
                    if (livePingChartWrap) livePingChartWrap.style.display = 'none';
                    if (livePingStatusBadge) livePingStatusBadge.style.display = 'none';

                    const statusEl = document.getElementById('res-status');
                    statusEl.textContent = data.status.toUpperCase();
                    statusEl.style.color = data.status === 'reachable' ? 'var(--color-online)' : '#FF6B8B';

                    document.getElementById('res-probe-tier').textContent = data.status === 'reachable'
                        ? `Verified via Layer ${tier === 'ARP' ? '2 ARP' : tier === 'TCP' ? '4 TCP' : '3 ICMP'}`
                        : 'No reply across ARP / ICMP / TCP';
                    document.getElementById('res-loss').textContent = `${data.packet_loss_percent}%`;
                    document.getElementById('res-latency-title').textContent = 'Avg Latency';
                    document.getElementById('res-latency').textContent = `${data.avg_latency_ms} ms`;
                    document.getElementById('res-jitter-sub').textContent = `Min ${data.min_latency_ms} ms • Max ${data.max_latency_ms} ms`;
                    document.getElementById('res-received').textContent = `${data.packets_received}/${data.packets_sent}`;
                    document.getElementById('res-minmax-sub').textContent = `${tier} burst probe`;

                    syncPingResultToDeviceTracker(ip, data.status, tier);

                    const historySection = document.getElementById('history');
                    if (historySection && historySection.classList.contains('active')) fetchHistory();
                    loadAnalyticsDashboard();
                } else {
                    alert("Diagnostic error: " + result.error);
                }
            } catch (err) {
                console.error("Ping request failed:", err);
                alert("Failed to connect to Flask diagnostics backend.");
            } finally {
                runPingBtn.disabled = false;
                runPingBtn.innerHTML = `<i data-lucide="activity" style="width: 14px; height: 14px;"></i> Run Ping Test`;
                refreshIcons(runPingBtn);
            }
        });
    }

    if (startLivePingBtn) {
        startLivePingBtn.addEventListener('click', () => {
            const ip = pingInput?.value.trim();
            if (!ip) {
                alert("Please enter or select a valid IP address.");
                return;
            }

            if (livePingEventSource) {
                livePingEventSource.close();
            }

            livePingSessionStats = {
                ip_address: ip,
                packets_sent: 0,
                packets_received: 0,
                packet_loss_percent: 100.0,
                avg_latency_ms: 0.0,
                max_latency_ms: 0.0,
                jitter_ms: 0.0,
                probe_method: 'ICMP'
            };

            if (pingResultsPanel) pingResultsPanel.style.display = 'block';
            if (livePingChartWrap) livePingChartWrap.style.display = 'block';
            if (livePingStatusBadge) {
                livePingStatusBadge.style.display = 'inline-flex';
                livePingStatusBadge.classList.add('is-streaming');
            }
            if (livePingStatusText) {
                livePingStatusText.textContent = `LIVE STREAMING (${ip}) • 1s INTERVAL`;
            }

            startLivePingBtn.style.display = 'none';
            if (stopLivePingBtn) stopLivePingBtn.style.display = 'inline-flex';
            if (pingInput) pingInput.disabled = true;

            initLivePingChart();

            const streamUrl = `${API_BASE_URL}/diagnostics/ping/stream?ip_address=${encodeURIComponent(ip)}`;
            livePingEventSource = new EventSource(streamUrl);

            livePingEventSource.onmessage = (event) => {
                const tick = JSON.parse(event.data);
                livePingSessionStats = {
                    ip_address: tick.target,
                    packets_sent: tick.packets_sent,
                    packets_received: tick.packets_received,
                    packet_loss_percent: tick.packet_loss_percent,
                    avg_latency_ms: tick.avg_latency_ms,
                    max_latency_ms: tick.max_latency_ms,
                    jitter_ms: tick.jitter_ms,
                    probe_method: tick.probe_method
                };

                const tier = (tick.probe_method || 'ICMP').toUpperCase();
                const statusEl = document.getElementById('res-status');
                statusEl.textContent = tick.status.toUpperCase();
                statusEl.style.color = tick.status === 'reachable' ? 'var(--color-online)' : '#FF6B8B';

                document.getElementById('res-probe-tier').textContent = tick.status === 'reachable'
                    ? `Active via ${tier}`
                    : 'Timeout (retrying...)';
                document.getElementById('res-loss').textContent = `${tick.packet_loss_percent}%`;
                document.getElementById('res-latency-title').textContent = 'Avg / Jitter';
                document.getElementById('res-latency').textContent = `${tick.avg_latency_ms} ms`;
                document.getElementById('res-jitter-sub').textContent = `Jitter: ${tick.jitter_ms} ms • Last: ${tick.rtt_ms !== null ? tick.rtt_ms + ' ms' : 'Timeout'}`;
                document.getElementById('res-received').textContent = `${tick.packets_received}/${tick.packets_sent}`;
                document.getElementById('res-minmax-sub').textContent = `Min ${tick.min_latency_ms} • Max ${tick.max_latency_ms} ms`;

                if (livePingChartInstance) {
                    livePingChartInstance.data.labels.push(tick.timestamp);
                    livePingChartInstance.data.datasets[0].data.push(tick.rtt_ms);
                    livePingChartInstance.data.datasets[1].data.push(tick.jitter_ms);

                    if (livePingChartInstance.data.labels.length > 30) {
                        livePingChartInstance.data.labels.shift();
                        livePingChartInstance.data.datasets[0].data.shift();
                        livePingChartInstance.data.datasets[1].data.shift();
                    }
                    livePingChartInstance.update('none');
                }

                syncPingResultToDeviceTracker(ip, tick.status, tier);
            };

            livePingEventSource.onerror = () => {
                if (livePingStatusText) {
                    livePingStatusText.textContent = 'STREAM INTERRUPTED';
                }
                stopAndCommitLivePing(true);
            };
        });
    }

    if (stopLivePingBtn) {
        stopLivePingBtn.addEventListener('click', () => stopAndCommitLivePing(true));
    }

    // Targeted TCP Port & Service Scanner
    const runPortScanBtn = document.getElementById('run-port-scan-btn');
    const portTargetInput = document.getElementById('port-target-input');
    const portScanMode = document.getElementById('port-scan-mode');
    const portResultsPanel = document.getElementById('port-results-panel');
    const portResultsBody = document.getElementById('port-results-body');

    if (runPortScanBtn) {
        runPortScanBtn.addEventListener('click', async () => {
            const ip = portTargetInput?.value.trim();
            if (!ip) {
                alert("Please enter or select a target IP address.");
                return;
            }

            runPortScanBtn.disabled = true;
            runPortScanBtn.innerHTML = `<i data-lucide="radar" class="map-scan-spinner" style="width: 14px; height: 14px;"></i> Scanning...`;
            refreshIcons(runPortScanBtn);

            try {
                const res = await fetch(`${API_BASE_URL}/diagnostics/ports`, {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({
                        ip_address: ip,
                        mode: portScanMode ? portScanMode.value : 'common'
                    })
                });
                const result = await res.json();

                if (result.success) {
                    const data = result.data;
                    portResultsPanel.style.display = 'block';
                    document.getElementById('port-res-open').textContent = data.open_count;
                    document.getElementById('port-res-high').textContent = data.high_risk_count;
                    document.getElementById('port-res-total').textContent = data.scanned_count;
                    document.getElementById('port-res-time').textContent = `${data.scan_duration_ms} ms`;

                    portResultsBody.innerHTML = '';
                    if (data.open_ports.length === 0) {
                        portResultsBody.innerHTML = `<tr><td colspan="5" style="text-align: center; opacity: 0.65;">No open TCP ports detected in this scan range.</td></tr>`;
                    } else {
                        data.open_ports.forEach(item => {
                            const tr = document.createElement('tr');
                            tr.innerHTML = `
                                <td class="font-mono"><strong>${item.port}</strong>/${item.protocol}</td>
                                <td class="font-mono">${item.service}</td>
                                <td><span class="risk-pill risk-${item.risk}">${item.risk}</span></td>
                                <td class="font-mono" style="opacity: 0.8;">${item.banner}</td>
                                <td style="opacity: 0.85;">${item.note}</td>
                            `;
                            portResultsBody.appendChild(tr);
                        });
                    }
                } else {
                    alert("Port scan error: " + result.error);
                }
            } catch (err) {
                console.error("Port scan failed:", err);
                alert("Failed to connect to Flask port scanner backend.");
            } finally {
                runPortScanBtn.disabled = false;
                runPortScanBtn.innerHTML = `<i data-lucide="radar" style="width: 14px; height: 14px;"></i> Scan Ports`;
                refreshIcons(runPortScanBtn);
            }
        });
    }

    // Network History Real-Time Stream & Management
    const historyScansBody = document.getElementById('history-scans-body');
    const historyPingsBody = document.getElementById('history-pings-body');
    const clearHistoryBtn = document.getElementById('clear-history-btn');
    const exportCsvBtn = document.getElementById('export-csv-btn');

    async function fetchHistory() {
        if (!historyScansBody || !historyPingsBody) return;

        try {
            const [scansRes, pingsRes] = await Promise.all([
                fetch(`${API_BASE_URL}/history/scans`),
                fetch(`${API_BASE_URL}/history/pings`)
            ]);

            const scansData = await scansRes.json();
            const pingsData = await pingsRes.json();

            if (scansData.success && scansData.data.length > 0) {
                historyScansBody.innerHTML = '';
                scansData.data.forEach(scan => {
                    const tr = document.createElement('tr');
                    tr.innerHTML = `
                        <td class="font-mono">#${scan.id}</td>
                        <td class="font-mono" style="opacity: 0.7;">${scan.timestamp}</td>
                        <td><span class="badge badge-online">${scan.discovered_count} Devices</span></td>
                    `;
                    historyScansBody.appendChild(tr);
                });
            } else if (historyScansBody) {
                historyScansBody.innerHTML = `<tr><td colspan="3" style="text-align:center; opacity:0.6;">No scan history recorded yet.</td></tr>`;
            }

            if (pingsData.success && pingsData.data.length > 0) {
                historyPingsBody.innerHTML = '';
                pingsData.data.forEach(ping => {
                    const tr = document.createElement('tr');
                    const badgeClass = ping.status === 'reachable' ? 'badge-online' : 'badge-offline';
                    const method = (ping.probe_method || 'ICMP').toUpperCase();
                    tr.innerHTML = `
                        <td class="font-mono" style="opacity: 0.7;">${ping.timestamp}</td>
                        <td class="font-mono">${ping.ip_address}</td>
                        <td class="font-mono">${ping.avg_latency_ms} ms</td>
                        <td><span class="probe-tier-pill">${method}</span></td>
                        <td><span class="badge ${badgeClass}">${ping.status.toUpperCase()}</span></td>
                    `;
                    historyPingsBody.appendChild(tr);
                });
            } else if (historyPingsBody) {
                historyPingsBody.innerHTML = `<tr><td colspan="5" style="text-align:center; opacity:0.6;">No ping diagnostics recorded yet.</td></tr>`;
            }
        } catch (error) {
            console.error("Failed to sync history logs:", error);
        }
    }

    // Auto-fetch history when clicking the Network History tab
    const historyNavBtn = document.querySelector('.nav-item[data-target="history"]');
    if (historyNavBtn) {
        historyNavBtn.addEventListener('click', fetchHistory);
    }

    // Also auto-refresh history streams whenever a background scan finishes
    if (scanBtn) {
        scanBtn.addEventListener('click', () => {
            setTimeout(fetchHistory, 1500); // Give the backend 1.5s to write to SQLite before fetching
        });
    }

    // Clear History Button Logic
    if (clearHistoryBtn) {
        clearHistoryBtn.addEventListener('click', async () => {
            if (!confirm("Are you sure you want to wipe all stored scan and ping history from the database?")) return;

            try {
                const res = await fetch(`${API_BASE_URL}/history/clear`, { method: 'POST' });
                const data = await res.json();
                if (data.success) {
                    fetchHistory(); // Refresh tables instantly to empty state
                    alert("History successfully cleared.");
                } else {
                    alert("Failed to clear history: " + data.error);
                }
            } catch (err) {
                console.error("Clear history error:", err);
            }
        });
    }

    // Export CSV Button Logic (Downloads both or scans CSV)
    if (exportCsvBtn) {
        exportCsvBtn.addEventListener('click', () => {
            // Trigger direct download of the scans CSV report
            window.location.href = `${API_BASE_URL}/history/export/scans`;
        });
    }

    // Security Recommendations Engine Integration
    const securityAlertsContainer = document.getElementById('security-alerts-container');
    const refreshSecurityBtn = document.getElementById('refresh-security-btn');

    async function fetchSecurityAlerts() {
        if (!securityAlertsContainer) return;

        if (refreshSecurityBtn) {
            refreshSecurityBtn.disabled = true;
            refreshSecurityBtn.innerHTML = `<i data-lucide="loader"></i> Auditing...`;
            refreshIcons(refreshSecurityBtn);
        }

        try {
            // Artificial UX delay: Gives the audit button "visual weight" so it doesn't feel broken
            await new Promise(resolve => setTimeout(resolve, 1200));

            const response = await fetch(`${API_BASE_URL}/security/alerts`);
            const data = await response.json();

            if (data.success) {
                securityAlertsContainer.innerHTML = '';

                data.data.forEach(alert => {
                    let borderColor = 'rgba(255, 255, 255, 0.1)';
                    let iconColor = '#fff';

                    if (alert.type === 'critical') {
                        borderColor = 'rgba(255, 60, 60, 0.5)';
                        iconColor = '#ff3c3c';
                    } else if (alert.type === 'warning') {
                        borderColor = 'rgba(255, 170, 0, 0.5)';
                        iconColor = '#ffaa00';
                    } else if (alert.type === 'success') {
                        borderColor = 'rgba(0, 255, 128, 0.5)';
                        iconColor = '#00ff80';
                    } else if (alert.type === 'info') {
                        borderColor = 'rgba(81, 167, 248, 0.5)'; // Changed to blue for standard info
                        iconColor = '#51A7F8';
                    }

                    const card = document.createElement('div');
                    card.className = 'panel';
                    card.style.borderLeft = `4px solid ${iconColor}`;
                    card.style.display = 'flex';
                    card.style.gap = '20px';
                    card.style.alignItems = 'flex-start';

                    const actionBtnHTML = (alert.action && alert.action.type === 'reapply_policy')
                        ? `<div data-admin-only="true" style="margin-top: 10px;">
                               <button type="button" class="btn-glass btn-glass-accent sec-reapply-btn" style="padding: 6px 14px; font-size: 11.5px;">
                                   <i data-lucide="shield-alert" style="width: 13px; height: 13px;"></i> ${alert.action.label || 'Re-Apply Policy Now'}
                               </button>
                           </div>`
                        : '';

                    card.innerHTML = `
                        <div style="color: ${iconColor}; padding-top: 4px;">
                            <i data-lucide="${alert.icon}" style="width: 24px; height: 24px;"></i>
                        </div>
                        <div style="flex: 1;">
                            <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 8px;">
                                <h3 style="margin: 0; font-size: 1.1rem;">${alert.title}</h3>
                                <span class="font-mono" style="font-size: 0.75rem; opacity: 0.5;">${alert.id}</span>
                            </div>
                            <p style="margin: 0 0 12px 0; opacity: 0.8; line-height: 1.5;">${alert.message}</p>
                            <div style="background: rgba(0,0,0,0.2); padding: 10px 14px; border-radius: 6px; font-size: 0.9rem; border: 1px solid rgba(255,255,255,0.05);">
                                <strong style="color: var(--color-pink);">RECOMMENDATION:</strong> ${alert.recommendation}
                                ${actionBtnHTML}
                            </div>
                        </div>
                    `;

                    if (alert.action && alert.action.type === 'reapply_policy') {
                        card.querySelector('.sec-reapply-btn')?.addEventListener('click', async (e) => {
                            const btn = e.currentTarget;
                            btn.disabled = true;
                            btn.textContent = 'Applying...';
                            try {
                                const res = await fetch(`${API_BASE_URL}/traffic/policy`, {
                                    method: 'POST',
                                    headers: { 'Content-Type': 'application/json' },
                                    body: JSON.stringify(alert.action)
                                });
                                const result = await res.json();
                                if (result.success) {
                                    fetchSecurityAlerts();
                                    fetchAndSyncNetworkState(false);
                                } else {
                                    alert(result.error || 'Failed to re-apply policy.');
                                }
                            } catch (err) {
                                console.error('Re-apply policy error:', err);
                            }
                        });
                    }
                    securityAlertsContainer.appendChild(card);
                });
                refreshIcons(securityAlertsContainer);

                const scoreValEl = document.getElementById('security-score-val');
                const scoreBadgeEl = document.getElementById('security-score-badge');
                if (scoreValEl && typeof data.score === 'number') {
                    scoreValEl.textContent = data.score;
                    if (scoreBadgeEl) {
                        const color = data.score >= 80 ? '#51A7F8' : data.score >= 55 ? '#FFB347' : '#FF6B8B';
                        scoreValEl.style.color = color;
                        scoreBadgeEl.style.borderColor = color;
                    }
                }
            }

        } catch (error) {
            console.error("Failed to fetch security alerts:", error);
            securityAlertsContainer.innerHTML = `<div class="panel" style="color: #ff3c3c;">Failed to connect to Security Engine.</div>`;
        } finally {
            if (refreshSecurityBtn) {
                refreshSecurityBtn.disabled = false;
                refreshSecurityBtn.innerHTML = `<i data-lucide="shield-check"></i> Run Security Audit`;
                refreshIcons(refreshSecurityBtn);
            }
        }
    }

    // Auto-fetch alerts when clicking the Security tab
    const securityNavBtn = document.querySelector('.nav-item[data-target="security"]');
    if (securityNavBtn) {
        securityNavBtn.addEventListener('click', fetchSecurityAlerts);
    }

    if (refreshSecurityBtn) {
        refreshSecurityBtn.addEventListener('click', fetchSecurityAlerts);
    }

    // Network Topology Engine (Phase 9: Three.js Bridge)
    function drawNetworkMap() {
        if (!window.networkTopology3D) return;

        const allDevices = Array.from(deviceTracker.values());
        window.networkTopology3D.buildGraph(allDevices);
    }

    // Redraw dynamically if window resizes (Three.js handles its own canvas resize)
    window.addEventListener('resize', () => {
        if (document.getElementById('map').classList.contains('active')) {
            drawNetworkMap();
        }
    });

    // Analytics & Reports Integration (Phase 7)
    let latencyChartInstance = null;
    let packetLossChartInstance = null;
    let currentSelectedIP = null; // Track the currently viewed IP to prevent UI jumping

    // Dedicated plugin for the Analytics Chart (Subtle hue-matched glow)
    const dynamicGlowPlugin = {
        id: 'dynamicGlow',
        beforeDatasetDraw(chart, args, options) {
            const ctx = chart.ctx;
            if (chart.config.type === 'line' && args.meta.type === 'line') {
                ctx.save();

                // Bypass the compiled options and grab our custom variable directly from the raw dataset
                const datasetIndex = args.meta.index;
                const rawDataset = chart.data.datasets[datasetIndex];

                // Use our custom glowColor, and safely fallback to the borderColor just in case
                const glowColor = rawDataset.glowColor || rawDataset.borderColor;

                ctx.shadowColor = glowColor;
                ctx.shadowBlur = 10;
                ctx.shadowOffsetX = 0;
                ctx.shadowOffsetY = 0;
            }
        },
        afterDatasetDraw(chart, args, options) {
            chart.ctx.restore();
        }
    };

    // Procedurally generates a split color palette based on the IP string
    function getColorForIP(ip) {
        let hash = 0;
        for (let i = 0; i < ip.length; i++) {
            hash = ip.charCodeAt(i) + ((hash << 5) - hash);
        }
        const hue = Math.abs(hash) % 360;

        return {
            almostWhiteLine: `hsl(${hue}, 60%, 78%)`, // High lightness, pale tint
            vibrantGlow: `hsl(${hue}, 50%, 50%)`,     // High saturation, rich neon
            tableHighlight: `hsl(${hue}, 70%, 65%)`,  // Standard UI accent
            bgTop: `hsla(${hue}, 70%, 65%, 0.4)`,
            bgBottom: `hsla(${hue}, 70%, 65%, 0.0)`
        };
    }

    let pendingStatsDeleteIp = null;

    function openScopedStatsDeleteConfirm(ipAddress) {
        pendingStatsDeleteIp = ipAddress;
        const overlay = document.getElementById('stats-delete-confirm');
        const label = document.getElementById('stats-delete-target-ip');
        if (label) label.textContent = ipAddress;
        if (overlay) {
            overlay.style.display = 'flex';
            refreshIcons(overlay);
        }
    }

    function closeScopedStatsDeleteConfirm() {
        pendingStatsDeleteIp = null;
        const overlay = document.getElementById('stats-delete-confirm');
        if (overlay) overlay.style.display = 'none';
    }

    document.getElementById('cancel-stats-delete-btn')?.addEventListener('click', closeScopedStatsDeleteConfirm);

    document.getElementById('confirm-stats-delete-btn')?.addEventListener('click', async () => {
        if (!pendingStatsDeleteIp) return;
        const targetIp = pendingStatsDeleteIp;
        const confirmBtn = document.getElementById('confirm-stats-delete-btn');
        if (confirmBtn) {
            confirmBtn.disabled = true;
            confirmBtn.textContent = 'Deleting...';
        }

        try {
            const res = await fetch(`${API_BASE_URL}/reports/statistics/${encodeURIComponent(targetIp)}`, {
                method: 'DELETE'
            });
            const data = await res.json();
            if (data.success) {
                if (currentSelectedIP === targetIp) {
                    currentSelectedIP = null;
                }
                closeScopedStatsDeleteConfirm();
                await loadAnalyticsDashboard();
                fetchHistory();
            } else {
                alert('Failed to delete host statistics: ' + (data.error || 'Unknown error'));
            }
        } catch (err) {
            console.error('Failed to delete target IP statistics:', err);
            alert('Failed to connect to Flask backend to delete host statistics.');
        } finally {
            if (confirmBtn) {
                confirmBtn.disabled = false;
                confirmBtn.textContent = 'Delete Host';
            }
        }
    });

    function clearAnalyticsCharts() {
        const labelEl = document.getElementById('trend-target-label');
        if (labelEl) labelEl.textContent = '(Select target to view)';
        if (latencyChartInstance) {
            latencyChartInstance.destroy();
            latencyChartInstance = null;
        }
        if (packetLossChartInstance) {
            packetLossChartInstance.destroy();
            packetLossChartInstance = null;
        }
    }

    async function loadAnalyticsDashboard() {
        const statsBody = document.getElementById('statistics-table-body');
        if (!statsBody) return;

        try {
            const statsRes = await fetch(`${API_BASE_URL}/reports/statistics`);
            const statsResult = await statsRes.json();

            if (statsResult.success && statsResult.data.length > 0) {
                const activeGwIp = window.aurelisGatewayIp
                    || window.findGatewayDevice?.(Array.from(deviceTracker.values()))?.ip_address
                    || null;

                const knownGateways = getKnownGateways();
                if (activeGwIp) knownGateways.add(activeGwIp);

                const isGatewayIp = (ip) =>
                    knownGateways.has(ip) || ip.endsWith('.1') || ip.endsWith('.254');

                // Pin Active Gateway (#1), Historical Gateways (#2), then client hosts by latency
                const statsData = [...statsResult.data].sort((a, b) => {
                    const aRank = (activeGwIp && a.ip_address === activeGwIp) ? 2 : (isGatewayIp(a.ip_address) ? 1 : 0);
                    const bRank = (activeGwIp && b.ip_address === activeGwIp) ? 2 : (isGatewayIp(b.ip_address) ? 1 : 0);
                    if (aRank !== bRank) return bRank - aRank;
                    return b.avg_latency - a.avg_latency;
                });

                statsBody.innerHTML = '';

                statsData.forEach((stat) => {
                    const colors = getColorForIP(stat.ip_address);
                    const isGw = isGatewayIp(stat.ip_address);
                    const gwTagHTML = isGw ? `<span class="stats-gw-badge">GATEWAY</span>` : '';

                    const tr = document.createElement('tr');
                    tr.style.cursor = 'pointer';
                    tr.style.transition = 'background-color 0.2s ease, border-left 0.2s ease';
                    tr.dataset.ip = stat.ip_address;
                    tr.dataset.selected = 'false';

                    // Persist each IP's procedural highlight color permanently across refreshes & tab switches
                    tr.innerHTML = `
                        <td class="font-mono stats-ip-cell${isGw ? ' stats-ip-cell--gateway' : ''}" style="color: ${colors.tableHighlight};">
                            <div class="stats-ip-stack">
                                ${gwTagHTML}
                                <span>${stat.ip_address}</span>
                            </div>
                        </td>
                        <td class="font-mono" style="white-space: nowrap;">${stat.avg_latency} ms</td>
                        <td class="font-mono" style="white-space: nowrap;">${stat.max_latency} ms</td>
                        <td class="font-mono" style="white-space: nowrap;">${stat.avg_packet_loss}%</td>
                        <td data-admin-only="true" style="text-align: right;">
                            <button type="button" class="stats-row-delete-btn" title="Remove target statistics" aria-label="Delete ${stat.ip_address}">&times;</button>
                        </td>
                    `;

                    tr.querySelector('.stats-row-delete-btn')?.addEventListener('click', (e) => {
                        e.stopPropagation();
                        openScopedStatsDeleteConfirm(stat.ip_address);
                    });

                    // Hover Effects
                    tr.addEventListener('mouseenter', () => {
                        if (tr.dataset.selected !== 'true') tr.style.backgroundColor = 'rgba(255, 255, 255, 0.03)';
                    });
                    tr.addEventListener('mouseleave', () => {
                        if (tr.dataset.selected !== 'true') tr.style.backgroundColor = 'transparent';
                    });

                    // Click to Select & Render (preserves IP text colors on all rows)
                    tr.addEventListener('click', () => {
                        Array.from(statsBody.children).forEach(row => {
                            row.style.backgroundColor = 'transparent';
                            row.style.borderLeft = 'none';
                            row.dataset.selected = 'false';
                        });

                        tr.style.backgroundColor = 'rgba(255, 255, 255, 0.08)';
                        tr.style.borderLeft = `3px solid ${colors.tableHighlight}`;
                        tr.dataset.selected = 'true';

                        currentSelectedIP = stat.ip_address;
                        renderTrendCharts(stat.ip_address, colors);
                    });

                    statsBody.appendChild(tr);
                });

                window.currentStatsData = statsData;

                // Restore previous selection, or default to the Gateway at the top
                if (currentSelectedIP) {
                    const targetRow = Array.from(statsBody.children).find(row => row.dataset.ip === currentSelectedIP);
                    if (targetRow) {
                        targetRow.click();
                    } else if (statsBody.firstChild) {
                        statsBody.firstChild.click();
                    }
                } else if (statsBody.firstChild) {
                    statsBody.firstChild.click();
                }

            } else {
                window.currentStatsData = [];
                clearAnalyticsCharts();
                statsBody.innerHTML = `<tr><td colspan="5" style="text-align:center; opacity:0.5;">No ping diagnostics recorded yet. Run a ping test first.</td></tr>`;
            }
        } catch (error) {
            console.error("Failed to load analytics:", error);
        }
    }

    async function renderTrendCharts(ipAddress, colors) {
        try {
            const res = await fetch(`${API_BASE_URL}/reports/trend/${ipAddress}`);
            const result = await res.json();

            if (result.success && result.labels.length > 0) {
                // Determine Hostname from Tracker
                let hostname = "UNKNOWN";
                for (let [mac, device] of deviceTracker.entries()) {
                    if (device.ip_address === ipAddress && device.hostname !== "Unknown") {
                        hostname = device.hostname;
                        break;
                    }
                }

                // Update Subtext Label safely
                const labelEl = document.getElementById('trend-target-label');
                if (labelEl) labelEl.textContent = `(Target: ${hostname} - ${ipAddress})`;

                // Convert UTC to Local Time & Full Date+Time for hover tooltips
                const timeLabels = result.labels.map(utcStr => {
                    const dateObj = new Date(utcStr.replace(' ', 'T') + 'Z');
                    return dateObj.toLocaleTimeString([], { hour12: false });
                });
                const fullDateLabels = result.labels.map(utcStr => {
                    const dateObj = new Date(utcStr.replace(' ', 'T') + 'Z');
                    return formatChartDateTime(dateObj);
                });

                // Render Latency Trend Chart
                const latCtx = document.getElementById('latency-trend-chart').getContext('2d');
                let latGradient = latCtx.createLinearGradient(0, 0, 0, 250);
                latGradient.addColorStop(0, colors.bgTop);
                latGradient.addColorStop(1, colors.bgBottom);

                if (latencyChartInstance) latencyChartInstance.destroy();
                latencyChartInstance = new Chart(latCtx, {
                    type: 'line',
                    data: {
                        labels: timeLabels,
                        datasets: [{
                            label: 'Avg Latency (ms)',
                            data: result.latency,
                            // Apply the split colors
                            borderColor: colors.almostWhiteLine,
                            glowColor: colors.vibrantGlow, // Feeds the dynamicGlowPlugin
                            backgroundColor: latGradient,
                            borderWidth: 2,
                            fill: true,
                            tension: 0.4,
                            pointBackgroundColor: '#000000ff',
                            pointBorderColor: colors.lightLine,
                            pointBorderWidth: 2,
                            pointRadius: 4,
                            pointHoverRadius: 6
                        }]
                    },
                    options: {
                        responsive: true,
                        maintainAspectRatio: false,
                        plugins: {
                            legend: { display: false },
                            tooltip: {
                                backgroundColor: 'rgba(25, 27, 33, 0.94)',
                                titleFont: { family: 'Space Mono', size: 11 },
                                callbacks: {
                                    title: (items) => fullDateLabels[items[0]?.dataIndex ?? 0] || items[0]?.label || ''
                                }
                            }
                        },
                        scales: {
                            y: { grid: { color: 'rgba(255,255,255,0.05)' }, ticks: { color: '#a7a9b2' }, beginAtZero: true },
                            x: { grid: { display: false }, ticks: { color: '#a7a9b2', maxTicksLimit: 6 } }
                        }
                    },
                    // Attach the NEW plugin here
                    plugins: [dynamicGlowPlugin]
                });

                // Render Packet Loss Bar Chart
                const lossCtx = document.getElementById('packet-loss-chart').getContext('2d');
                if (packetLossChartInstance) packetLossChartInstance.destroy();
                packetLossChartInstance = new Chart(lossCtx, {
                    type: 'bar',
                    data: {
                        labels: timeLabels,
                        datasets: [{
                            label: 'Packet Loss (%)',
                            data: result.loss,
                            backgroundColor: colors.bgTop,
                            borderColor: colors.border,
                            borderWidth: 1,
                            borderRadius: 4
                        }]
                    },
                    options: {
                        responsive: true,
                        maintainAspectRatio: false,
                        plugins: {
                            legend: { display: false },
                            tooltip: {
                                backgroundColor: 'rgba(25, 27, 33, 0.94)',
                                titleFont: { family: 'Space Mono', size: 11 },
                                callbacks: {
                                    title: (items) => fullDateLabels[items[0]?.dataIndex ?? 0] || items[0]?.label || ''
                                }
                            }
                        },
                        scales: {
                            y: { grid: { color: 'rgba(255,255,255,0.05)' }, ticks: { color: '#a7a9b2' }, beginAtZero: true },
                            x: { grid: { display: false }, ticks: { color: '#a7a9b2', maxTicksLimit: 6 } }
                        }
                    }
                });
            }
        } catch (error) {
            console.error("Failed to render trend charts:", error);
        }
    }

    // Report Generator Function (Feature 4)
    document.getElementById('generate-report-btn')?.addEventListener('click', () => {
        const date = new Date().toLocaleString();
        const devices = Array.from(deviceTracker.values());
        const stats = window.currentStatsData || [];

        let report = `====================================================\n`;
        report += `           AURELIS NETWORK SECURITY REPORT          \n`;
        report += `====================================================\n`;
        report += `Generated: ${date}\n\n`;

        report += `--- [ 1. ACTIVE DEVICE INVENTORY ] ---\n`;
        report += `Total Devices Detected: ${devices.length}\n`;
        devices.forEach(d => {
            report += `- [${d.status.toUpperCase()}] ${d.ip_address} | MAC: ${d.mac_address} | Host: ${d.hostname}\n`;
        });
        report += `\n`;

        report += `--- [ 2. NETWORK PERFORMANCE SUMMARY ] ---\n`;
        if (stats.length === 0) {
            report += `No ping diagnostics data available.\n`;
        } else {
            stats.forEach(s => {
                report += `Target: ${s.ip_address}\n`;
                report += `  - Tests Conducted: ${s.total_tests}\n`;
                report += `  - Avg Latency: ${s.avg_latency} ms (Max: ${s.max_latency} ms)\n`;
                report += `  - Packet Loss: ${s.avg_packet_loss}%\n\n`;
            });
        }

        report += `====================================================\n`;
        report += `End of Report\n`;

        // Trigger file download
        const blob = new Blob([report], { type: 'text/plain' });
        const url = URL.createObjectURL(blob);
        const a = document.createElement('a');
        a.href = url;
        a.download = `Aurelis_Network_Report_${new Date().getTime()}.txt`;
        document.body.appendChild(a);
        a.click();
        document.body.removeChild(a);
        URL.revokeObjectURL(url);
    });

    // Branded PDF Report Export (Bonus Feature)
    const exportPdfBtn = document.getElementById('export-pdf-btn');
    if (exportPdfBtn) {
        exportPdfBtn.addEventListener('click', async () => {
            exportPdfBtn.disabled = true;
            exportPdfBtn.innerHTML = `<i data-lucide="loader" class="map-scan-spinner" style="width: 14px; height: 14px;"></i> Generating PDF...`;
            refreshIcons(exportPdfBtn);

            try {
                const res = await fetch(`${API_BASE_URL}/reports/export/pdf`);
                if (!res.ok) {
                    const errData = await res.json().catch(() => ({}));
                    throw new Error(errData.error || 'PDF export failed');
                }
                const blob = await res.blob();
                const url = URL.createObjectURL(blob);
                const a = document.createElement('a');
                a.href = url;
                a.download = `Aurelis_Diagnostic_Report_${Date.now()}.pdf`;
                document.body.appendChild(a);
                a.click();
                document.body.removeChild(a);
                URL.revokeObjectURL(url);
            } catch (err) {
                console.error('PDF export error:', err);
                alert('Failed to generate PDF report: ' + err.message);
            } finally {
                exportPdfBtn.disabled = false;
                exportPdfBtn.innerHTML = `<i data-lucide="file-down" style="width: 14px; height: 14px;"></i> Export PDF Report`;
                refreshIcons(exportPdfBtn);
            }
        });
    }

    // ==========================================
    // Wireshark PCAP / PCAPNG Packet Analyzer
    // ==========================================
    const uploadPcapBtn = document.getElementById('upload-pcap-btn');
    const pcapFileInput = document.getElementById('pcap-file-input');
    const pcapSearchInput = document.getElementById('pcap-packet-search');
    let pcapProtocolChartInstance = null;
    let currentPcapData = null;
    let activePcapProtoFilter = 'ALL';

    function formatCaptureBytes(bytes) {
        if (bytes >= 1024 * 1024) {
            return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
        }
        return `${(bytes / 1024).toFixed(1)} KB`;
    }

    function renderFilteredPcapPackets() {
        const packetsBody = document.getElementById('pcap-packets-body');
        const headingEl = document.getElementById('pcap-inspector-heading');
        if (!packetsBody || !currentPcapData) return;

        const query = (pcapSearchInput?.value || '').trim().toLowerCase();
        const allDecoded = currentPcapData.packets || [];

        const filtered = allDecoded.filter(p => {
            const proto = (p.protocol || '').toUpperCase();
            if (activePcapProtoFilter !== 'ALL') {
                if (activePcapProtoFilter === 'WEB') {
                    if (!['HTTP', 'HTTPS/TLS', 'HTTP-5000', 'HTTP-ALT', 'HTTPS-ALT', 'QUIC'].includes(proto)) return false;
                } else if (activePcapProtoFilter === 'DNS') {
                    if (!['DNS', 'MDNS'].includes(proto)) return false;
                } else if (activePcapProtoFilter === 'ICMP') {
                    if (!['ICMP', 'ICMPV6'].includes(proto)) return false;
                } else if (proto !== activePcapProtoFilter) {
                    return false;
                }
            }

            if (!query) return true;
            return (
                String(p.no).includes(query) ||
                (p.source || '').toLowerCase().includes(query) ||
                (p.destination || '').toLowerCase().includes(query) ||
                proto.toLowerCase().includes(query) ||
                (p.info || '').toLowerCase().includes(query)
            );
        });

        const visibleRows = filtered.slice(0, 100);

        if (headingEl) {
            const capNote = filtered.length > 100
                ? `Previewing 100 of ${filtered.length} matching frames`
                : `${filtered.length} matching frames`;
            headingEl.textContent = `Decoded Frame Inspector (${capNote} / ${currentPcapData.total_packets.toLocaleString()} Total)`;
        }

        if (visibleRows.length === 0) {
            packetsBody.innerHTML = `<tr><td colspan="7" style="text-align: center; opacity: 0.6;">No decoded packets match the active protocol or search filter.</td></tr>`;
            return;
        }

        packetsBody.innerHTML = visibleRows.map(p => `
            <tr>
                <td class="font-mono">${p.no}</td>
                <td class="font-mono" style="opacity: 0.7; white-space: nowrap;">${p.time}</td>
                <td class="font-mono">${p.source}</td>
                <td class="font-mono">${p.destination}</td>
                <td><span class="badge badge-online">${p.protocol}</span></td>
                <td class="font-mono">${p.length}</td>
                <td class="font-mono" style="opacity: 0.85;">${p.info}</td>
            </tr>
        `).join('');
    }

    document.querySelectorAll('[data-pcap-proto]').forEach(btn => {
        btn.addEventListener('click', () => {
            activePcapProtoFilter = (btn.getAttribute('data-pcap-proto') || 'ALL').trim().toUpperCase();
            document.querySelectorAll('[data-pcap-proto]').forEach(b => {
                b.classList.toggle('active', b === btn);
            });

            // Clear leftover protocol keywords (e.g., "udp") when switching protocol tabs
            const currentSearch = (pcapSearchInput?.value || '').trim().toLowerCase();
            if (['tcp', 'udp', 'http', 'https', 'tls', 'dns', 'arp', 'icmp', 'quic'].includes(currentSearch)) {
                pcapSearchInput.value = '';
            }

            renderFilteredPcapPackets();
        });
    });

    pcapSearchInput?.addEventListener('input', renderFilteredPcapPackets);

    if (uploadPcapBtn && pcapFileInput) {
        uploadPcapBtn.addEventListener('click', () => pcapFileInput.click());

        pcapFileInput.addEventListener('change', async (e) => {
            const file = e.target.files?.[0];
            if (!file) return;

            uploadPcapBtn.disabled = true;
            uploadPcapBtn.innerHTML = `<i data-lucide="loader" class="map-scan-spinner" style="width: 14px; height: 14px;"></i> Decoding...`;
            refreshIcons(uploadPcapBtn);

            try {
                const formData = new FormData();
                formData.append('file', file);

                const res = await fetch(`${API_BASE_URL}/pcap/analyze`, {
                    method: 'POST',
                    body: formData
                });
                const result = await res.json();

                if (!result.success) {
                    alert('Capture analysis error: ' + result.error);
                    return;
                }

                const d = result.data;
                currentPcapData = d;
                activePcapProtoFilter = 'ALL';
                document.querySelectorAll('[data-pcap-proto]').forEach(b => {
                    b.classList.toggle('active', b.getAttribute('data-pcap-proto') === 'ALL');
                });
                if (pcapSearchInput) pcapSearchInput.value = '';

                document.getElementById('pcap-empty-state').style.display = 'none';
                document.getElementById('pcap-results-container').style.display = 'block';

                document.getElementById('pcap-stat-packets').textContent = d.total_packets.toLocaleString();
                const fileEl = document.getElementById('pcap-stat-file');
                fileEl.textContent = d.filename;
                fileEl.title = d.filename;

                const volEl = document.getElementById('pcap-stat-bytes');
                volEl.textContent = formatCaptureBytes(d.total_bytes);
                volEl.title = `${d.total_bytes.toLocaleString()} bytes`;
                document.getElementById('pcap-stat-avg').textContent = `Avg ${d.avg_packet_size} B / packet`;

                document.getElementById('pcap-stat-duration').textContent = `${d.duration_sec} s`;
                document.getElementById('pcap-stat-pps').textContent = `${d.packets_per_sec} packets/sec`;

                // Explicitly sort protocols by descending packet count (prevents Flask alphabetical key sorting)
                const protoEntries = Object.entries(d.protocols).sort((a, b) => b[1] - a[1]);
                document.getElementById('pcap-stat-top-proto').textContent = d.top_protocol || protoEntries[0]?.[0] || '--';
                document.getElementById('pcap-stat-format').textContent = `${d.format} • ${d.link_layer || 'Ethernet'}`;

                const linkMetaEl = document.getElementById('pcap-link-layer-meta');
                if (linkMetaEl) {
                    linkMetaEl.textContent = `Link Layer: ${d.link_layer || 'Ethernet II'} • Format: ${d.format}`;
                }

                // Security & Traffic Observations
                const obsContainer = document.getElementById('pcap-observations-list');
                obsContainer.innerHTML = d.observations.map(obs => {
                    const color = obs.severity === 'critical' ? '#FF6B8B' : obs.severity === 'warning' ? '#FFB347' : '#51A7F8';
                    return `
                        <div class="panel" style="padding: 14px 18px; border-left: 3px solid ${color};">
                            <strong style="color: ${color}; display: block; margin-bottom: 4px;">${obs.title}</strong>
                            <span style="font-size: 12px; opacity: 0.85;">${obs.detail}</span>
                        </div>
                    `;
                }).join('');

                // Protocol Doughnut Chart (sorted highest -> lowest)
                const protoCanvas = document.getElementById('pcap-protocol-chart');
                if (protoCanvas) {
                    if (pcapProtocolChartInstance) pcapProtocolChartInstance.destroy();
                    pcapProtocolChartInstance = new Chart(protoCanvas.getContext('2d'), {
                        type: 'doughnut',
                        data: {
                            labels: protoEntries.map(([k]) => k),
                            datasets: [{
                                data: protoEntries.map(([, v]) => v),
                                backgroundColor: ['#EA7B94', '#51A7F8', '#FFB347', '#A78BFA', '#34D399', '#94A3B8'],
                                borderWidth: 0
                            }]
                        },
                        options: {
                            responsive: true,
                            maintainAspectRatio: false,
                            cutout: '64%',
                            plugins: {
                                legend: {
                                    position: 'right',
                                    labels: { color: '#cbd5e1', font: { family: 'Space Mono', size: 11 } }
                                }
                            }
                        }
                    });
                }

                // Top Talkers Table
                const talkersBody = document.getElementById('pcap-talkers-body');
                talkersBody.innerHTML = d.top_talkers.map(t => `
                    <tr>
                        <td class="font-mono pcap-talker-flow" style="font-size: 11.5px;" title="${t.flow}">${t.flow}</td>
                        <td class="font-mono" style="text-align: right;">${t.packets.toLocaleString()}</td>
                        <td class="font-mono" style="text-align: right;">${formatCaptureBytes(t.bytes)}</td>
                    </tr>
                `).join('');

                // Render Decoded Frame Inspector
                renderFilteredPcapPackets();
            } catch (err) {
                console.error('PCAP upload error:', err);
                alert('Failed to analyze capture file.');
            } finally {
                uploadPcapBtn.disabled = false;
                uploadPcapBtn.innerHTML = `<i data-lucide="upload" style="width: 14px; height: 14px;"></i> Load Wireshark Capture`;
                refreshIcons(uploadPcapBtn);
                pcapFileInput.value = '';
            }
        });
    }

    // Auto-fetch analytics when clicking the Reports tab
    const reportsNavBtn = document.querySelector('.nav-item[data-target="reports"]');
    if (reportsNavBtn) {
        reportsNavBtn.addEventListener('click', loadAnalyticsDashboard);
    }

    // System Settings Integration (Phase 8)
    const themeSelect = document.getElementById('setting-theme');
    const intervalSelect = document.getElementById('setting-interval');
    const fxSelect = document.getElementById('setting-fx');
    const factoryResetBtn = document.getElementById('factory-reset-btn');

    const savedFx = localStorage.getItem('aurelis-fx-mode') || 'full';
    document.documentElement.setAttribute('data-fx', savedFx);
    if (fxSelect) {
        fxSelect.value = savedFx;
        fxSelect.addEventListener('change', (e) => {
            const mode = e.target.value;
            document.documentElement.setAttribute('data-fx', mode);
            localStorage.setItem('aurelis-fx-mode', mode);
        });
    }

    // Initialize Settings from Local Storage
    if (themeSelect && intervalSelect) {
        // Load saved theme
        const currentTheme = localStorage.getItem('aurelis-theme') || 'dark';
        themeSelect.value = currentTheme;

        // Load saved interval (default 15s)
        const currentInterval = localStorage.getItem('aurelis-scan-interval') || '15000';
        intervalSelect.value = currentInterval;

        // Listen for Theme Changes via Dropdown
        themeSelect.addEventListener('change', (e) => {
            const newTheme = e.target.value;
            if (newTheme === 'light') {
                document.documentElement.setAttribute('data-theme', 'light');
                localStorage.setItem('aurelis-theme', 'light');
                updateThemeIcon(true); // From your earlier code
            } else {
                document.documentElement.removeAttribute('data-theme');
                localStorage.setItem('aurelis-theme', 'dark');
                updateThemeIcon(false);
            }
        });

        // Listen for Interval Changes
        intervalSelect.addEventListener('change', (e) => {
            const newInterval = e.target.value;
            localStorage.setItem('aurelis-scan-interval', newInterval);
            clearInterval(uiTimerId);
            fetchAndSyncNetworkState(false);
        });
    }

    // Factory Reset Logic
    if (factoryResetBtn) {
        factoryResetBtn.addEventListener('click', async () => {
            const confirmed = confirm("WARNING: This will permanently delete all network scans, ping history, and reset your UI preferences. Are you absolutely sure?");
            if (!confirmed) return;

            factoryResetBtn.innerHTML = `<i data-lucide="loader"></i> Wiping Data...`;
            refreshIcons(factoryResetBtn);

            try {
                // Call the existing wipe endpoint we built earlier
                const res = await fetch(`${API_BASE_URL}/history/clear`, { method: 'POST' });
                const data = await res.json();

                if (data.success) {
                    // Clear Local Storage
                    localStorage.removeItem('aurelis-theme');
                    localStorage.removeItem('aurelis-scan-interval');
                    localStorage.removeItem('aurelis-fx-mode');
                    localStorage.removeItem(INVENTORY_CACHE_KEY);
                    localStorage.removeItem(KNOWN_GATEWAYS_KEY);

                    alert("Factory Reset complete. AURELIS will now reload.");
                    window.location.reload(); // Refresh the page to reset all memory states
                } else {
                    alert("Database wipe failed: " + data.error);
                }
            } catch (err) {
                console.error("Reset error:", err);
                alert("Failed to communicate with backend for reset.");
            } finally {
                factoryResetBtn.innerHTML = `Execute Reset`;
            }
        });
    }

    // ==========================================
    // Hardware Alias & Trust Verification Modal
    // ==========================================
    const verifyModal = document.getElementById('device-verify-modal');
    const verifyMeta = document.getElementById('verify-modal-meta');
    const verifyNameInput = document.getElementById('verify-custom-name');
    const verifyTypeSelect = document.getElementById('verify-device-type');
    const verifyTrustedCheck = document.getElementById('verify-is-trusted');
    const saveVerifyBtn = document.getElementById('save-verify-btn');
    let activeVerifyMac = null;

    function openVerifyModal(macAddress) {
        const device = deviceTracker.get(macAddress);
        if (!device || !verifyModal) return;

        activeVerifyMac = macAddress;
        verifyMeta.textContent = `IP: ${device.ip_address} | MAC: ${device.mac_address} | Vendor: ${device.vendor || 'Unknown'}`;
        verifyNameInput.value = device.custom_name || (device.hostname !== 'Unknown' ? device.hostname : '');
        verifyTypeSelect.value = 'auto';
        verifyTrustedCheck.checked = Boolean(device.is_trusted);
        verifyModal.style.display = 'flex';
    }

    document.getElementById('edit-router-btn')?.addEventListener('click', () => {
        const gateway = window.findGatewayDevice(Array.from(deviceTracker.values()));
        if (gateway) openVerifyModal(gateway.mac_address);
    });

    document.getElementById('close-verify-modal')?.addEventListener('click', () => {
        if (verifyModal) verifyModal.style.display = 'none';
    });
    document.getElementById('cancel-verify-btn')?.addEventListener('click', () => {
        if (verifyModal) verifyModal.style.display = 'none';
    });

    saveVerifyBtn?.addEventListener('click', async () => {
        if (!activeVerifyMac) return;
        const device = deviceTracker.get(activeVerifyMac);
        if (!device) return;

        const customName = verifyNameInput.value.trim();
        const deviceType = verifyTypeSelect.value;
        const isTrusted = verifyTrustedCheck.checked;

        saveVerifyBtn.disabled = true;
        saveVerifyBtn.textContent = 'Saving...';

        try {
            const res = await fetch(`${API_BASE_URL}/devices/registry`, {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({
                    mac_address: activeVerifyMac,
                    custom_name: customName,
                    device_type: deviceType,
                    is_trusted: isTrusted,
                    raw_hostname: device.raw_hostname || device.hostname
                })
            });
            const result = await res.json();
            if (result.success) {
                device.custom_name = customName || null;
                device.hostname = customName || device.raw_hostname || 'Unknown';
                if (deviceType !== 'auto') device.device_type = deviceType;
                device.is_trusted = isTrusted;

                renderDevices();
                drawNetworkMap();
                if (document.getElementById('security')?.classList.contains('active')) {
                    fetchSecurityAlerts();
                }
                verifyModal.style.display = 'none';
            }
        } catch (err) {
            console.error('Failed to save device verification:', err);
        } finally {
            saveVerifyBtn.disabled = false;
            saveVerifyBtn.textContent = 'Save & Verify';
        }
    });

    // ==========================================
    // Bell-Curve Scrollbar Progress Indicator
    // ==========================================
    function initScrollBellIndicator() {
        const marker = document.getElementById('scroll-bell-marker');
        const pctLabel = document.getElementById('scroll-bell-pct');
        if (!marker || !pctLabel) return;

        let hideTimer = null;
        let lastY = -1;
        let scrollRafId = null;

        function getScrollContainer() {
            const candidates = [
                document.querySelector('.app-container'),
                document.querySelector('.main-content'),
                document.documentElement
            ];
            for (const el of candidates) {
                if (el && el.scrollHeight > el.clientHeight + 8) {
                    return el;
                }
            }
            return null;
        }

        function hideScrollBell() {
            clearTimeout(hideTimer);
            marker.classList.remove('is-visible');
        }

        function onActiveScroll() {
            if (document.getElementById('map')?.classList.contains('active')) {
                hideScrollBell();
                return;
            }

            const scroller = getScrollContainer();
            if (!scroller) {
                hideScrollBell();
                return;
            }

            const maxScroll = scroller.scrollHeight - scroller.clientHeight;
            if (maxScroll <= 8) {
                hideScrollBell();
                return;
            }

            const isDoc = scroller === document.documentElement;
            const scrollTop = isDoc
                ? (window.scrollY || document.documentElement.scrollTop)
                : scroller.scrollTop;

            const progress = Math.min(1, Math.max(0, scrollTop / maxScroll));
            const pct = Math.round(progress * 100);
            const pctText = `${String(pct).padStart(2, '0')}%`;
            if (pctLabel.textContent !== pctText) {
                pctLabel.textContent = pctText;
            }

            marker.style.right = '0px';

            // Map 0% -> 100% linearly across the entire visible scroll track
            const rect = isDoc ? { top: 0, height: window.innerHeight } : scroller.getBoundingClientRect();
            const trackTop = Math.max(0, rect.top);
            const trackBottom = Math.min(window.innerHeight, rect.top + rect.height);
            const markerHeight = 110; // Matches SVG height
            const edgePad = 4;

            const minY = trackTop + edgePad;
            const maxY = Math.max(minY, trackBottom - markerHeight - edgePad);
            const yPos = Math.round((minY + progress * (maxY - minY)) * 10) / 10;

            if (yPos !== lastY) {
                lastY = yPos;
                marker.style.transform = `translate3d(0, ${yPos}px, 0)`;
            }

            marker.classList.add('is-visible');
            clearTimeout(hideTimer);
            hideTimer = setTimeout(() => {
                marker.classList.remove('is-visible');
            }, 850);
        }

        function handleScrollEvent() {
            if (scrollRafId) return;
            scrollRafId = requestAnimationFrame(() => {
                scrollRafId = null;
                onActiveScroll();
            });
        }

        window.addEventListener('scroll', handleScrollEvent, { capture: true, passive: true });
        navItems.forEach(item => item.addEventListener('click', hideScrollBell));
    }

    // ==========================================
    // Phase C: 3D Topology Click-to-Inspect Quick Actions
    // ==========================================
    let inspectedMapDevice = null;

    window.openTopologyInspector = function (device) {
        if (!device) return;

        // Pull the freshest record from deviceTracker in case status/hostname updated after map build
        const liveDevice = (device.mac_address && deviceTracker.get(device.mac_address)) || device;
        inspectedMapDevice = liveDevice;

        const card = document.getElementById('map-node-inspector');
        if (!card) return;

        const isGateway = (window.aurelisGatewayIp && liveDevice.ip_address === window.aurelisGatewayIp)
            || liveDevice.ip_address?.endsWith('.1')
            || liveDevice.ip_address?.endsWith('.254');

        document.getElementById('inspector-badge').textContent = isGateway
            ? 'GATEWAY ROUTER'
            : (liveDevice.device_type || 'HOST').toUpperCase();
        document.getElementById('inspector-title').textContent = liveDevice.hostname || liveDevice.ip_address || 'Unknown';
        document.getElementById('inspector-ip').textContent = liveDevice.ip_address || '--';
        document.getElementById('inspector-mac').textContent = liveDevice.mac_address || '--';
        document.getElementById('inspector-vendor').textContent = liveDevice.vendor || 'Unknown Vendor';

        const statusEl = document.getElementById('inspector-status');
        const normalizedStatus = normalizeDeviceStatus(liveDevice.status);

        if (normalizedStatus === 'reachable') {
            const tier = (liveDevice.reachability_tier || 'ICMP').toUpperCase();
            statusEl.textContent = `REACHABLE (${tier})`;
            statusEl.style.color = 'var(--color-online, #34D399)';
        } else if (normalizedStatus === 'unreachable') {
            statusEl.textContent = 'UNREACHABLE';
            statusEl.style.color = '#FFB347';
        } else {
            statusEl.textContent = 'OFFLINE';
            statusEl.style.color = '#91636d';
        }

        const trafficBox = document.getElementById('inspector-traffic-controls');
        const blockBtn = document.getElementById('inspector-block-btn');
        const unblockBtn = document.getElementById('inspector-unblock-btn');
        const rateSelect = document.getElementById('inspector-guest-rate');
        const isolateCheck = document.getElementById('inspector-guest-isolate');

        if (trafficBox) {
            // Hide traffic controls for Gateway Router or General Users
            trafficBox.style.display = (!isGateway && currentAuthRole === 'admin') ? 'block' : 'none';
            const activePol = liveDevice.traffic_policy;

            if (activePol) {
                blockBtn.style.display = activePol.mode === 'block' ? 'none' : 'inline-flex';
                unblockBtn.style.display = 'inline-flex';
                if (activePol.mode === 'guest') {
                    rateSelect.value = String(activePol.bandwidth_kbps || 512);
                    isolateCheck.checked = Boolean(activePol.lan_isolated);
                }
            } else {
                blockBtn.style.display = 'inline-flex';
                unblockBtn.style.display = 'none';
            }
        }

        card.style.display = 'block';
        refreshIcons(card);
    };

    window.closeTopologyInspector = function () {
        const card = document.getElementById('map-node-inspector');
        if (card) card.style.display = 'none';
        inspectedMapDevice = null;
    };

    document.getElementById('close-inspector-btn')?.addEventListener('click', window.closeTopologyInspector);

    function scrollToDiagnosticPanel(inputEl) {
        const panel = inputEl?.closest('.panel');
        if (!panel) return;
        setTimeout(() => {
            panel.scrollIntoView({ behavior: 'smooth', block: 'start' });
        }, 70);
    }

    document.querySelectorAll('[data-map-action]').forEach((btn) => {
        btn.addEventListener('click', () => {
            if (!inspectedMapDevice?.ip_address) return;
            const targetIp = inspectedMapDevice.ip_address;
            const targetMac = inspectedMapDevice.mac_address;
            const action = btn.dataset.mapAction;

            if (action === 'inventory') {
                document.querySelector('.nav-item[data-target="inventory"]')?.click();
                if (targetMac && targetMac !== 'N/A') {
                    setTimeout(() => openVerifyModal(targetMac), 60);
                }
                return;
            }

            // Switch to Network Diagnostics tab (automatically resets stale results first)
            document.querySelector('.nav-item[data-target="diagnostics"]')?.click();

            if (action === 'ping') {
                const pingInput = document.getElementById('ping-target-input');
                if (pingInput) pingInput.value = targetIp;
                scrollToDiagnosticPanel(pingInput);
                document.getElementById('run-ping-btn')?.click();
            } else if (action === 'ports') {
                const portInput = document.getElementById('port-target-input');
                if (portInput) portInput.value = targetIp;
                scrollToDiagnosticPanel(portInput);
                document.getElementById('run-port-scan-btn')?.click();
            } else if (action === 'traceroute') {
                const trInput = document.getElementById('traceroute-target-input');
                if (trInput) trInput.value = targetIp;
                scrollToDiagnosticPanel(trInput);
                document.getElementById('traceroute-form')?.dispatchEvent(new Event('submit', { cancelable: true, bubbles: true }));
            }
        });
    });

    async function submitTrafficPolicy(mode) {
        if (!inspectedMapDevice?.ip_address) return;
        const rateVal = parseInt(document.getElementById('inspector-guest-rate')?.value || '512', 10);
        const isolateVal = Boolean(document.getElementById('inspector-guest-isolate')?.checked);

        try {
            const res = await fetch(`${API_BASE_URL}/traffic/policy`, {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({
                    ip_address: inspectedMapDevice.ip_address,
                    mac_address: inspectedMapDevice.mac_address,
                    hostname: inspectedMapDevice.raw_hostname || inspectedMapDevice.hostname,
                    mode,
                    bandwidth_kbps: rateVal,
                    lan_isolated: isolateVal
                })
            });
            const result = await res.json();
            if (!result.success) {
                alert(result.error || 'Traffic control request blocked by guardrail.');
                return;
            }
            const dev = deviceTracker.get(inspectedMapDevice.mac_address);
            if (dev) {
                dev.traffic_policy = result.policy;
                window.openTopologyInspector(dev);
            }
            renderDevices();
        } catch (err) {
            console.error('Traffic policy failed:', err);
            alert('Failed to apply traffic policy. Ensure Flask is running as Administrator.');
        }
    }

    document.getElementById('inspector-block-btn')?.addEventListener('click', () => submitTrafficPolicy('block'));
    document.getElementById('inspector-guest-btn')?.addEventListener('click', () => submitTrafficPolicy('guest'));

    document.getElementById('inspector-unblock-btn')?.addEventListener('click', async () => {
        if (!inspectedMapDevice?.mac_address) return;
        const mac = inspectedMapDevice.mac_address;
        try {
            const res = await fetch(`${API_BASE_URL}/traffic/policy/${encodeURIComponent(mac)}`, {
                method: 'DELETE'
            });
            const result = await res.json();
            if (result.success) {
                const dev = deviceTracker.get(mac);
                if (dev) {
                    dev.traffic_policy = null;
                    window.openTopologyInspector(dev);
                }
                renderDevices();
            }
        } catch (err) {
            console.error('Failed to release policy:', err);
        }
    });

    // ==========================================
    // Phase C: Hop-by-Hop Traceroute & Diagnostics Reset
    // ==========================================
    function resetTracerouteView() {
        const trInput = document.getElementById('traceroute-target-input');
        const trHops = document.getElementById('traceroute-hops-select');
        const summaryBar = document.getElementById('traceroute-summary-bar');
        const timeline = document.getElementById('traceroute-timeline');

        if (trInput) trInput.value = '';
        if (trHops) trHops.value = '15';
        if (summaryBar) summaryBar.style.display = 'none';
        if (timeline) {
            timeline.innerHTML = `
                <div class="traceroute-empty-state">
                    Enter a destination IP or domain above to map its hop-by-hop transit path.
                </div>
            `;
        }
    }

    function resetDiagnosticsPanels() {
        // Stop & commit any running Continuous Live Ping stream before clearing panels
        if (typeof stopAndCommitLivePing === 'function' && livePingEventSource) {
            stopAndCommitLivePing(true);
        }
        if (livePingChartWrap) livePingChartWrap.style.display = 'none';
        if (livePingStatusBadge) livePingStatusBadge.style.display = 'none';

        // 1. Reset Targeted Ping Test results & restore default active gateway IP
        const pingPanel = document.getElementById('ping-results-panel');
        const pingField = document.getElementById('ping-target-input');
        if (pingPanel) pingPanel.style.display = 'none';
        ['res-status', 'res-loss', 'res-latency', 'res-received'].forEach(id => {
            const el = document.getElementById(id);
            if (el) el.textContent = '--';
        });
        if (pingField) {
            const allDevices = Array.from(deviceTracker.values());
            const gwDevice = window.findGatewayDevice ? window.findGatewayDevice(allDevices) : null;
            pingField.value = window.aurelisGatewayIp || gwDevice?.ip_address || lastSyncedGatewayIp || '';
        }

        // 2. Reset TCP Port & Service Scanner results & input
        const portPanel = document.getElementById('port-results-panel');
        const portBody = document.getElementById('port-results-body');
        const portField = document.getElementById('port-target-input');
        const portMode = document.getElementById('port-scan-mode');
        if (portPanel) portPanel.style.display = 'none';
        if (portBody) portBody.innerHTML = '';
        if (portField) portField.value = '';
        if (portMode) portMode.value = 'common';

        // 3. Reset Hop-by-Hop Traceroute results & input
        resetTracerouteView();

        // 4. Close any open IP selector dropdowns
        document.querySelectorAll('.ip-dropdown-menu.is-open').forEach(menu => {
            menu.classList.remove('is-open');
        });
    }

    document.getElementById('close-traceroute-btn')?.addEventListener('click', resetTracerouteView);

    document.querySelectorAll('.traceroute-preset').forEach((presetBtn) => {
        presetBtn.addEventListener('click', () => {
            const input = document.getElementById('traceroute-target-input');
            if (!input) return;
            input.value = presetBtn.dataset.target === 'gateway'
                ? (window.aurelisGatewayIp || '192.168.1.1')
                : presetBtn.dataset.target;
        });
    });

    const tracerouteForm = document.getElementById('traceroute-form');
    if (tracerouteForm) {
        tracerouteForm.addEventListener('submit', async (e) => {
            e.preventDefault();
            const target = document.getElementById('traceroute-target-input')?.value.trim();
            const maxHops = parseInt(document.getElementById('traceroute-hops-select')?.value || '15', 10);
            const btn = document.getElementById('run-traceroute-btn');
            const timeline = document.getElementById('traceroute-timeline');
            const summaryBar = document.getElementById('traceroute-summary-bar');

            if (!target || !timeline) return;

            btn.disabled = true;
            btn.innerHTML = `<i data-lucide="loader" class="map-scan-spinner" style="width: 14px; height: 14px;"></i> Tracing...`;
            timeline.innerHTML = `<div style="text-align:center; padding:24px; font-size:12.5px; opacity:0.8;">Tracing Layer 3 hops to <span class="font-mono">${target}</span>...</div>`;
            refreshIcons(btn);

            try {
                const res = await fetch(`${API_BASE_URL}/diagnostics/traceroute`, {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({ target, max_hops: maxHops })
                });
                const result = await res.json();

                if (!result.success) {
                    timeline.innerHTML = `<div style="color:#FF6B8B; padding:16px; font-size:12.5px;">${result.error}</div>`;
                    return;
                }

                const d = result.data;
                summaryBar.style.display = 'flex';
                document.getElementById('tr-meta-target').textContent = d.target;
                document.getElementById('tr-meta-ip').textContent = d.resolved_ip || d.target;
                document.getElementById('tr-meta-hops').textContent = d.hop_count;

                const statusEl = document.getElementById('tr-meta-status');
                statusEl.textContent = d.reached ? 'DESTINATION REACHED' : 'PARTIAL / ICMP FILTERED';
                statusEl.style.color = d.reached ? 'var(--color-online, #34D399)' : '#FFB347';

                if (!d.hops || d.hops.length === 0) {
                    timeline.innerHTML = `<div style="padding:18px; text-align:center; opacity:0.75;">No hop responses recorded.</div>`;
                    return;
                }

                const maxRtt = Math.max(...d.hops.map(h => h.avg_rtt_ms || 0), 10);
                timeline.innerHTML = d.hops.map((h) => {
                    const isTimeout = h.status === 'timeout';
                    const pct = isTimeout ? 0 : Math.min(100, Math.max(8, Math.round(((h.avg_rtt_ms || 1) / maxRtt) * 100)));
                    const rttLabel = isTimeout ? '* ms' : `${h.avg_rtt_ms} ms`;

                    return `
                        <div class="hop-row">
                            <span class="hop-index">#${String(h.hop).padStart(2, '0')}</span>
                            <span class="font-mono" style="${isTimeout ? 'opacity:0.45;' : ''}">${h.ip_address}</span>
                            <span style="font-size:11px; opacity:0.75;">${h.zone}</span>
                            <div class="hop-bar-track">
                                <div class="hop-bar-fill" style="width:${pct}%; ${isTimeout ? 'opacity:0;' : ''}"></div>
                            </div>
                            <span class="font-mono" style="text-align:right; color:${isTimeout ? '#FFB347' : 'var(--color-text-primary)'};">${rttLabel}</span>
                        </div>
                    `;
                }).join('');
            } catch (err) {
                console.error('Traceroute error:', err);
                timeline.innerHTML = `<div style="color:#FF6B8B; padding:16px; font-size:12.5px;">Failed to communicate with traceroute service.</div>`;
            } finally {
                btn.disabled = false;
                btn.innerHTML = `<i data-lucide="route" style="width: 14px; height: 14px;"></i> Trace Route`;
                refreshIcons(btn);
            }
        });
    }

    initScrollBellIndicator();

    // Initialize Appliance Auth & RBAC State
    initAuthSystem();

    // Hydrate persistent Device Inventory immediately (works both online and when Flask is stopped)
    hydratePersistentInventory();

    // Execute the fetch immediately when the app loads
    fetchNetworkInfo();

    // Initialize the Overview Performance Chart
    updateNetworkPerformanceChart();

    // Initial state sync with backend
    fetchAndSyncNetworkState(false);
});