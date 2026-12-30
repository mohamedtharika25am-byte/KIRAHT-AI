/**
 * KIRAHT AI — Futuristic Web HUD Frontend Engine
 * Connects to FastAPI backend via WebSocket (ws://127.0.0.1:8000/ws).
 * Features:
 *  - 3D Rotating Arc Reactor Core with active computing pulse & gyro spin
 *  - Word-by-word streaming typing queue with glowing tactical cursor
 *  - Real-time SVG circular telemetry dials (CPU, RAM, Battery, Disk)
 *  - Large tactile quick action tiles (Chrome, VS Code, Screenshot, Workspace, YouTube)
 *  - Interactive high-contrast QR Code & Screenshot card renderers
 */

(function () {
  'use strict';

  // State Variables
  let ws = null;
  let isConnected = false;
  let reconnectTimeout = null;
  let reconnectAttempts = 0;
  let pendingOutboundMessages = [];
  let offlineNoticeShown = false;

  // Streaming State & Word Queue
  let currentStreamingCard = null;
  let currentStreamingContentEl = null;
  let accumulatedStreamText = '';
  let wordStreamQueue = [];
  let wordStreamInterval = null;
  let isStreamingActive = false;
  let pendingStreamEnd = null;
  let thinkingCard = null;
  let isGenerating = false;
  let lastOptimisticUserMessage = null;
  let generationWatchdogTimer = null;
  let isUserScrolledUp = false;
  let historyOffset = 0;
  const HISTORY_BATCH_SIZE = 50;
  let isVoiceAutoSendEnabled = localStorage.getItem('kiraht_voice_auto_send') === 'true';
  let activeVoiceLang = localStorage.getItem('kiraht_voice_lang') || 'auto';
  let isSfxEnabled = localStorage.getItem('kiraht_sfx_enabled') !== 'false';
  let replyFaahPlayedForTurn = false;
  let isAssistantSpeakingNow = false;
  let lastAssistantSpokenClean = '';
  let lastAssistantSpokenAt = 0;

  function isLikelySelfEcho(spokenText) {
    if (!spokenText || !lastAssistantSpokenClean) return false;
    if (Date.now() - lastAssistantSpokenAt > 20000) return false;
    const s = spokenText.toLowerCase().replace(/[^a-z0-9\u0B80-\u0BFF\s]/g, ' ').replace(/\s+/g, ' ').trim();
    const a = lastAssistantSpokenClean.toLowerCase().replace(/[^a-z0-9\u0B80-\u0BFF\s]/g, ' ').replace(/\s+/g, ' ').trim();
    if (!s || !a || s.length < 4) return false;
    if (a.includes(s) && s.length >= 6) return true;
    const sWords = s.split(' ');
    const aSet = new Set(a.split(' '));
    const overlap = sWords.filter(w => aSet.has(w)).length;
    return sWords.length >= 3 && (overlap / sWords.length) >= 0.75;
  }

  // DOM Elements - Core & Navigation
  const chatViewport = document.getElementById('chat-viewport');
  const chatInput = document.getElementById('chat-input');
  const btnSend = document.getElementById('btn-send');
  const btnClearChat = document.getElementById('btn-clear-chat');
  const btnScrollBottom = document.getElementById('btn-scroll-bottom');
  const statusState = document.getElementById('status-state');
  const statusDetail = document.getElementById('status-detail');
  const networkDot = document.getElementById('network-dot');
  const networkStatusText = document.getElementById('network-status-text');
  const activityLogStream = document.getElementById('activity-log-stream');
  const hudClock = document.getElementById('hud-clock');
  const hudUptime = document.getElementById('hud-uptime');
  const headerEngineText = document.getElementById('header-engine-text');
  const reactorCore = document.getElementById('reactor-core');
  const reactorEpicenter = document.getElementById('reactor-epicenter');
  const epicenterPlasmaCore = document.getElementById('epicenter-plasma-core');
  const coreStatusText = document.getElementById('core-status-text');
  const btnShortcutsModal = document.getElementById('btn-shortcuts-modal');
  const shortcutsModal = document.getElementById('shortcuts-modal');
  const btnCloseShortcuts = document.getElementById('btn-close-shortcuts');

  // DOM Elements - Telemetry Gauges
  const cpuPercent = document.getElementById('cpu-percent');
  const cpuCircle = document.getElementById('cpu-circle');
  const cpuSubtext = document.getElementById('cpu-subtext');

  const ramPercent = document.getElementById('ram-percent');
  const ramCircle = document.getElementById('ram-circle');
  const ramSubtext = document.getElementById('ram-subtext');

  const batteryPercent = document.getElementById('battery-percent');
  const batCircle = document.getElementById('bat-circle');
  const batterySubtext = document.getElementById('battery-subtext');

  const diskPercent = document.getElementById('disk-percent');
  const diskCircle = document.getElementById('disk-circle');
  const diskSubtext = document.getElementById('disk-subtext');

  const netDownload = document.getElementById('net-download');
  const netUpload = document.getElementById('net-upload');
  const netPing = document.getElementById('net-ping');
  const netConnection = document.getElementById('net-connection');

  const coreAiStatus = document.getElementById('core-ai-status');
  const coreOllamaStatus = document.getElementById('core-ollama-status');
  const coreMemStatus = document.getElementById('core-mem-status');
  const coreToolsStatus = document.getElementById('core-tools-status');
  const coreSearchStatus = document.getElementById('core-search-status');
  const coreModelName = document.getElementById('core-model-name');
  const agModelTrigger = document.getElementById('ag-model-trigger');
  const agEngineBadge = document.getElementById('ag-engine-badge');
  const agModelPopover = document.getElementById('ag-model-popover');
  const agEngineTabs = document.getElementById('ag-engine-tabs');
  const agModelList = document.getElementById('ag-model-list');
  const slashCmdPalette = document.getElementById('slash-cmd-palette');
  const btnExportChat = document.getElementById('btn-export-chat');
  let latestModelsCache = null;

  const netSsid = document.getElementById('net-ssid');
  const osName = document.getElementById('os-name');
  const securityModeText = document.getElementById('security-mode-text');

  let lastTelemetryTime = Date.now();
  let telemetryTickCount = 0;
  let highCpuAlertFired = false;

  const CIRCLE_CIRCUMFERENCE = 251.2; // 2 * PI * 40

  // =========================================================================
  // 1. WEBSOCKET CONNECTION MANAGER
  // =========================================================================
  function initWebSocket() {
    const protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
    const wsUrl = `${protocol}//${window.location.host}/ws`;

    updateStatus('CONNECTING', 'Synchronizing with KIRAHT Core...');
    logActivity('System', 'Connecting', `WebSocket to ${wsUrl}`);

    try {
      ws = new WebSocket(wsUrl);

      ws.onopen = function () {
        isConnected = true;
        reconnectAttempts = 0;
        offlineNoticeShown = false;
        if (networkDot) networkDot.className = 'status-dot green-pulse';
        if (networkStatusText) {
          networkStatusText.textContent = 'CONNECTING...';
          networkStatusText.style.color = 'var(--text-muted)';
        }
        updateStatus('READY', 'Connected to KIRAHT AI Brain');
        logActivity('System', 'Connected', 'Tactical HUD operational @ 127.0.0.1:8000');
        if (reconnectTimeout) {
          clearTimeout(reconnectTimeout);
          reconnectTimeout = null;
        }
        // Flush any queued directives entered while reconnecting
        if (pendingOutboundMessages.length > 0) {
          const queued = pendingOutboundMessages.splice(0, pendingOutboundMessages.length);
          queued.forEach(function (payload) {
            sendWebSocket(payload);
          });
        }
      };

      ws.onmessage = function (event) {
        try {
          const packet = jsonParseSafe(event.data);
          if (!packet) return;
          handleServerPacket(packet);
        } catch (err) {
          console.error('[HUD] Packet parse error:', err);
        }
      };

      ws.onclose = function () {
        isConnected = false;
        reconnectAttempts++;
        if (networkDot) {
          networkDot.className = 'status-dot';
          networkDot.style.background = '#ff3366';
          networkDot.style.boxShadow = '0 0 10px #ff3366';
        }
        if (networkStatusText) {
          networkStatusText.textContent = 'DISCONNECTED';
          networkStatusText.style.color = '#ff3366';
        }
        updateStatus('OFFLINE', 'Connection lost — retrying in 3s...');
        logActivity('System', 'Disconnected', 'Lost link to 127.0.0.1:8000');
        if (pendingOutboundMessages.length > 0 && reconnectAttempts >= 3 && !offlineNoticeShown) {
          offlineNoticeShown = true;
          pendingOutboundMessages = [];
          if (thinkingCard && thinkingCard.parentNode) {
            thinkingCard.parentNode.removeChild(thinkingCard);
          }
          thinkingCard = null;
          currentStreamingCard = null;
          currentStreamingContentEl = null;
          appendMessageCard(
            'assistant',
            '⚠️ **Host Connection Offline**: Unable to reach KIRAHT backend at `127.0.0.1:8000`. Please start the server (`run_web.bat` or `launch_web.py`).',
            getCurrentTime(),
            { engine: 'error', source_label: 'HOST OFFLINE' }
          );
          scrollToBottom();
        }
        if (typeof setGeneratingState === 'function') setGeneratingState(false);
        scheduleReconnect();
      };

      ws.onerror = function (err) {
        console.warn('[HUD] WebSocket error:', err);
      };
    } catch (e) {
      scheduleReconnect();
    }
  }

  function scheduleReconnect() {
    if (!reconnectTimeout) {
      reconnectTimeout = setTimeout(function () {
        reconnectTimeout = null;
        initWebSocket();
      }, 3000);
    }
  }

  function sendWebSocket(payload) {
    if (ws && ws.readyState === WebSocket.OPEN) {
      ws.send(JSON.stringify(payload));
      return true;
    }
    return false;
  }

  // =========================================================================
  // 2. SERVER PACKET DISPATCHER
  // =========================================================================
  function handleServerPacket(packet) {
    switch (packet.type) {
      case 'status':
        updateStatus(packet.state, packet.detail);
        break;

      case 'cu_state':
        if (typeof window.setKirahtActionState === 'function') {
          window.setKirahtActionState(packet.state, packet.detail || '');
        }
        break;

      case 'telemetry':
        updateTelemetry(packet.data);
        break;

      case 'chat_history':
        cachedChatHistory = packet.messages || [];
        updateHistoryButtonBadge(cachedChatHistory.length);
        if (typeof syncTranscriptWithHistory === 'function') {
          syncTranscriptWithHistory();
        }
        break;

      case 'chat_message':
        if (packet.role === 'user' && lastOptimisticUserMessage && packet.content === lastOptimisticUserMessage) {
          lastOptimisticUserMessage = null;
          return;
        }
        renderSingleMessage(packet.role, packet.content, packet.timestamp, packet.meta);
        if (packet.role === 'user') {
          showThinkingIndicator();
          setGeneratingState(true);
        }
        break;

      case 'activity':
        logActivity(packet.actor, packet.action, packet.detail);
        break;

      case 'stream_chunk':
        handleStreamChunk(packet.chunk);
        break;

      case 'stream_end':
        handleStreamEnd(packet.full_text, packet.meta);
        break;

      case 'chat_cleared':
        handleChatCleared();
        break;

      case 'reminder_alert':
        renderReminderChatCard(packet.reminder);
        if (typeof showAlarmRingBanner === 'function') {
          showAlarmRingBanner(packet.reminder);
        }
        break;

      case 'start_timer':
        if (typeof startCountdownTimer === 'function') {
          startCountdownTimer(packet.seconds, packet.label);
        }
        break;

      case 'resource_warning':
        if (typeof renderResourceWarningCard === 'function') {
          renderResourceWarningCard(packet.alert);
        }
        break;

      case 'pong':
        break;

      case 'error':
        if (thinkingCard) {
          if (thinkingCard.parentNode) {
            thinkingCard.parentNode.removeChild(thinkingCard);
          }
          thinkingCard = null;
          currentStreamingCard = null;
          currentStreamingContentEl = null;
        }
        setGeneratingState(false);
        logActivity('System', 'Error', packet.error);
        appendMessageCard('assistant', `⚠️ **System Diagnostic Notice**:\n${packet.error || 'The model was unable to complete the request. Systems remain standing by.'}`, getCurrentTime(), { engine: 'error', source_label: 'DIAGNOSTIC NOTICE' });
        break;
    }
  }

  // =========================================================================
  // 3. CIRCULAR TELEMETRY GAUGES
  // =========================================================================
  function setCircleProgress(circleEl, percent) {
    if (!circleEl) return;
    const clamped = Math.max(0, Math.min(100, percent));
    const offset = CIRCLE_CIRCUMFERENCE - (clamped / 100) * CIRCLE_CIRCUMFERENCE;
    circleEl.style.strokeDashoffset = offset;
  }

  function updateTelemetry(data) {
    if (!data) return;
    lastTelemetryTime = Date.now();
    telemetryTickCount++;

    // CPU
    if (data.cpu) {
      if (cpuPercent) cpuPercent.textContent = `${data.cpu.percent}%`;
      setCircleProgress(cpuCircle, data.cpu.percent);
      if (cpuSubtext) cpuSubtext.textContent = `${data.cpu.cores} Cores`;
    }

    // RAM
    if (data.ram) {
      if (ramPercent) ramPercent.textContent = `${data.ram.percent}%`;
      setCircleProgress(ramCircle, data.ram.percent);
      if (ramSubtext) ramSubtext.textContent = `${data.ram.used_gb}G/${data.ram.total_gb}G`;
    }

    // Battery
    if (data.battery) {
      if (batteryPercent) batteryPercent.textContent = `${data.battery.percent}%`;
      setCircleProgress(batCircle, data.battery.percent);
      if (batterySubtext) {
        batterySubtext.textContent = data.battery.charging ? 'Charging' : (data.battery.percent > 95 ? 'Full' : 'Battery');
      }
    }

    // Disk C:
    if (data.disks && data.disks.length > 0) {
      const cDisk = data.disks[0];
      if (diskPercent) diskPercent.textContent = `${cDisk.percent}%`;
      setCircleProgress(diskCircle, cDisk.percent);
      if (diskSubtext) diskSubtext.textContent = `${cDisk.free_gb} GB Free`;
    }

    // Network & Host
    if (data.network) {
      const isNetOnline = Boolean(data.network.online);
      if (networkStatusText) {
        networkStatusText.textContent = isNetOnline ? 'ONLINE' : 'OFFLINE';
        networkStatusText.style.color = isNetOnline ? 'var(--accent-cyan)' : '#ffaa00';
      }
      if (networkDot) {
        if (isNetOnline) {
          networkDot.className = 'status-dot green-pulse';
          networkDot.style.background = '#00f3ff';
          networkDot.style.boxShadow = '0 0 10px #00f3ff';
        } else {
          networkDot.className = 'status-dot';
          networkDot.style.background = '#ffaa00';
          networkDot.style.boxShadow = '0 0 10px #ffaa00';
        }
      }
      if (netSsid) netSsid.textContent = data.network.ssid || (isNetOnline ? 'Wi-Fi' : 'Offline');
      if (netDownload) netDownload.textContent = data.network.download || '0.0 KB/s';
      if (netUpload) netUpload.textContent = data.network.upload || '0.0 KB/s';
      if (netPing) netPing.textContent = data.network.ping || (isNetOnline ? '24 ms' : 'Offline');
      if (netConnection) netConnection.textContent = data.network.connection || (isNetOnline ? 'Wi-Fi' : 'No Internet');
    }
    if (data.os && osName) {
      osName.textContent = data.os.name ? data.os.name.split(' (')[0] : 'Windows 11';
    }

    // KIRAHT CORE Section
    if (data.core) {
      if (coreAiStatus) {
        const isAiOnline = data.core.ai === 'ONLINE';
        coreAiStatus.innerHTML = `<span class="telem-dot-mini ${isAiOnline ? 'green-pulse' : ''}" style="${isAiOnline ? '' : 'background:#ff3366;'}"></span> ${data.core.ai}`;
        coreAiStatus.className = `stat-value ${isAiOnline ? 'text-green' : 'text-red'}`;
      }
      if (coreOllamaStatus) {
        const isOllamaUp = data.core.ollama === 'CONNECTED' || (data.ai && data.ai.ollama_connected);
        const olText = isOllamaUp ? 'CONNECTED' : 'OFFLINE';
        coreOllamaStatus.innerHTML = `<span class="telem-dot-mini ${isOllamaUp ? 'green-pulse' : ''}" style="${isOllamaUp ? '' : 'background:#ff3366;'}"></span> ${olText}`;
        coreOllamaStatus.className = `stat-value ${isOllamaUp ? 'text-green' : 'text-red'}`;
      }
      if (coreMemStatus) {
        coreMemStatus.innerHTML = `<span class="telem-dot-mini green-pulse"></span> ${data.core.memory || 'ACTIVE'}`;
      }
      if (coreToolsStatus) {
        coreToolsStatus.innerHTML = `<span class="telem-dot-mini green-pulse"></span> ${data.core.tools || 'READY'}`;
      }
      if (coreSearchStatus) {
        coreSearchStatus.innerHTML = `<span class="telem-dot-mini green-pulse"></span> ${data.core.search || 'READY'}`;
      }
      if (coreModelName) {
        coreModelName.textContent = data.core.model || 'qwen2.5:3b';
      }
    } else if (data.ai && coreModelName) {
      coreModelName.textContent = data.ai.model || 'qwen2.5:3b';
    }

    // AI Engine Header & Dynamic Antigravity Switcher Sync
    if (data.ai && headerEngineText) {
      const enginePart = data.ai.engine ? data.ai.engine.split(' ')[0].toUpperCase() : 'GEMINI';
      headerEngineText.textContent = `AI: ${enginePart}`;
    }
    if (data.ai) {
      syncAntigravitySwitcherUI({
        engine: data.ai.engine_pref || 'auto',
        active_model: (data.core && data.core.model) || data.ai.model || 'qwen2.5:3b',
        ollama_model: data.ai.ollama_model,
        gemini_model: data.ai.gemini_model,
        ollama_models: (latestModelsCache && latestModelsCache.ollama_models) || (data.ai.ollama_model ? [data.ai.ollama_model] : ['qwen2.5:3b']),
        gemini_models: (latestModelsCache && latestModelsCache.gemini_models) || ['gemini-3.1-flash-lite', 'gemini-3.5-flash-lite', 'gemini-3-flash-preview']
      });
    }
    const welcomeActiveModel = document.getElementById('welcome-active-model');
    if (welcomeActiveModel && data.ai && data.ai.model) {
      welcomeActiveModel.textContent = (data.core && data.core.model) || data.ai.model;
    }

    // Security Mode Pill
    if (securityModeText) {
      const sMode = data.security || 'WRITE MODE';
      securityModeText.textContent = sMode;
      securityModeText.style.color = sMode.includes('WRITE') ? 'var(--accent-green)' : 'var(--accent-cyan)';
    }

    // Synchronize backend session start timestamp for smooth, non-flickering uptime
    if (data.uptime && data.uptime.start_timestamp) {
      serverSessionStartTs = data.uptime.start_timestamp * 1000;
    }

    // Stream active telemetry heartbeat periodically without spamming raw dashes
    if (telemetryTickCount % 20 === 0 && data.cpu && typeof data.cpu.percent === 'number' && data.ram) {
      const cpuVal = `${data.cpu.percent}%`;
      const ramVal = `${data.ram.percent}%`;
      const pingVal = data.network ? (data.network.ping || '24ms') : '24ms';
      const dlVal = data.network ? (data.network.download || '0.0 KB/s') : '0.0 KB/s';
      const ulVal = data.network ? (data.network.upload || '0.0 KB/s') : '0.0 KB/s';
      logActivity('Telemetry', 'Heartbeat', `CPU ${cpuVal} • RAM ${ramVal} • Ping ${pingVal} • [↓${dlVal} ↑${ulVal}]`);
    }

    // High compute spike detection
    if (data.cpu && data.cpu.percent > 70 && !highCpuAlertFired) {
      logActivity('System', 'Compute Spike', `CPU load elevated to ${data.cpu.percent}%`);
      highCpuAlertFired = true;
      setTimeout(function () { highCpuAlertFired = false; }, 10000);
    }
  }

  // Active Telemetry Stream Watchdog & Polling Fallback
  setInterval(async function () {
    if (Date.now() - lastTelemetryTime > 2500) {
      try {
        const resp = await fetch('/api/telemetry');
        if (resp.ok) {
          const telemData = await resp.json();
          updateTelemetry(telemData);
        }
      } catch (e) {
        // network or server busy
      }
    }
  }, 2000);

  // =========================================================================
  // 4. CHAT HISTORY & MESSAGING (ON-DEMAND ARCHIVE & FRESH BOOT)
  // =========================================================================
  let cachedChatHistory = [];
  let isHistoryRendered = false;

  function createUserAvatarElement() {
    const avatar = document.createElement('div');
    avatar.className = 'message-avatar';
    const userImg = document.createElement('img');
    userImg.src = '/static/img/user_avatar.jpg?v=2.2';
    userImg.className = 'message-avatar-img user-avatar-img';
    userImg.alt = 'User';
    userImg.onerror = function () {
      this.style.display = 'none';
      if (!avatar.querySelector('.avatar-fallback-user')) {
        avatar.innerHTML = '<span class="avatar-fallback-user">👤</span>';
      }
    };
    avatar.appendChild(userImg);
    return avatar;
  }

  function createAssistantAvatarElement() {
    const avatar = document.createElement('div');
    avatar.className = 'message-avatar';
    const avatarImg = document.createElement('img');
    avatarImg.src = '/static/img/kiraht_ai_logo.png?v=4.0';
    avatarImg.className = 'message-avatar-img assistant-avatar-img';
    avatarImg.alt = 'KIRAHT';
    avatar.appendChild(avatarImg);
    return avatar;
  }

  function updateHistoryButtonBadge(count) {
    const navCountEl = document.getElementById('nav-history-count');
    const tileDescEl = document.getElementById('tile-history-desc');
    const collapseBtn = document.getElementById('btn-collapse-history');
    const totalCount = (cachedChatHistory && cachedChatHistory.length) ? cachedChatHistory.length : (count || 0);

    if (navCountEl) {
      if (totalCount > 0) {
        navCountEl.textContent = totalCount;
        navCountEl.style.display = 'inline-block';
      } else {
        navCountEl.style.display = 'none';
      }
    }
    // Only display collapse button when history batches have actually been loaded on screen
    if (collapseBtn) {
      collapseBtn.style.display = historyOffset > 0 ? 'inline-block' : 'none';
    }
    if (tileDescEl) {
      tileDescEl.textContent = totalCount > 0 ? `${totalCount} past logs saved` : 'View past conversations';
    }
  }

  function displayLoadedHistory() {
    if (!cachedChatHistory || cachedChatHistory.length === 0) {
      fetch('/api/history?limit=500&offset=0')
        .then(function (res) { return res.json(); })
        .then(function (data) {
          if (Array.isArray(data) && data.length > 0) {
            cachedChatHistory = data;
            loadNextHistoryBatch();
          } else {
            logActivity('History', 'Empty', 'No archived conversations found');
            alert('No previous conversation history found, Sir.');
          }
        })
        .catch(function () {
          logActivity('History', 'Empty', 'Archive file unavailable');
          alert('No previous history recorded yet, Sir.');
        });
      return;
    }

    loadNextHistoryBatch();
  }

  function collapseHistoryBatch() {
    if (!chatViewport) return;
    const batchGroups = chatViewport.querySelectorAll('.history-batch-group');
    if (batchGroups.length === 0) return;

    // Remove the oldest rendered batch group
    const oldestGroup = batchGroups[0];
    if (oldestGroup && oldestGroup.parentNode) {
      oldestGroup.parentNode.removeChild(oldestGroup);
    }

    historyOffset = Math.max(0, historyOffset - HISTORY_BATCH_SIZE);
    updateHistoryButtonBadge(historyOffset);

    const navText = document.getElementById('nav-history-text');
    const collapseBtn = document.getElementById('btn-collapse-history');
    if (historyOffset === 0) {
      if (navText) navText.textContent = '+50 HISTORY';
      if (collapseBtn) collapseBtn.style.display = 'none';
    } else {
      if (navText) navText.textContent = `+50 HISTORY`;
      if (collapseBtn) collapseBtn.style.display = 'inline-block';
    }
    logActivity('System', 'History Collapsed', `Collapsed 50 messages. Active history on screen: ${historyOffset}`);
  }

  function loadNextHistoryBatch() {
    if (!chatViewport || !cachedChatHistory || cachedChatHistory.length === 0) return;
    dismissWelcomeHero();

    const totalAvailable = cachedChatHistory.length;
    if (historyOffset >= totalAvailable) {
      logActivity('History', 'Complete', `All ${totalAvailable} archived messages already rendered`);
      const navText = document.getElementById('nav-history-text');
      const tileTitle = document.getElementById('tile-history-title');
      if (navText) navText.textContent = `ALL HISTORY (${totalAvailable})`;
      if (tileTitle) tileTitle.textContent = `ALL HISTORY (${totalAvailable})`;
      return;
    }

    // Slice next 50 messages backward (e.g. latest 50, then 50-100, etc.)
    const startIndex = Math.max(0, totalAvailable - historyOffset - HISTORY_BATCH_SIZE);
    const endIndex = totalAvailable - historyOffset;
    const batch = cachedChatHistory.slice(startIndex, endIndex);
    historyOffset += batch.length;

    // Create a container for this batch
    const batchContainer = document.createElement('div');
    batchContainer.className = 'history-batch-group';

    const batchDivider = document.createElement('div');
    batchDivider.className = 'history-divider';
    batchDivider.innerHTML = `<span>📜 ARCHIVED LOGS [${historyOffset}/${totalAvailable}] 📜</span>`;
    batchContainer.appendChild(batchDivider);

    batch.forEach(function (msg) {
      const isUser = msg.role === 'user';
      const card = document.createElement('div');
      card.className = `message-card ${isUser ? 'user-card' : 'assistant-card'}`;

      const avatar = isUser ? createUserAvatarElement() : createAssistantAvatarElement();

      const body = document.createElement('div');
      body.className = 'message-body';
      const header = document.createElement('div');
      header.className = 'message-header';
      const headerLeft = document.createElement('div');
      headerLeft.className = 'message-header-left';
      const sender = document.createElement('span');
      sender.className = 'sender-name';
      sender.textContent = isUser ? 'You' : 'KIRAHT AI';
      headerLeft.appendChild(sender);

      if (!isUser) {
        const badge = createEngineSourceBadge(msg.meta);
        headerLeft.appendChild(badge);
      }

      const time = document.createElement('span');
      time.className = 'message-timestamp';
      time.textContent = msg.timestamp || 'Archived';
      header.appendChild(headerLeft);
      header.appendChild(time);

      const contentEl = document.createElement('div');
      contentEl.className = 'message-content';
      contentEl.innerHTML = formatMarkdown(msg.content);

      body.appendChild(header);
      body.appendChild(contentEl);
      card.appendChild(avatar);
      card.appendChild(body);
      batchContainer.appendChild(card);
    });

    // Prepend batch to top of chatViewport smoothly
    chatViewport.insertBefore(batchContainer, chatViewport.firstChild);

    // Update buttons
    const navText = document.getElementById('nav-history-text');
    const btnNav = document.getElementById('btn-load-history');
    const tileTitle = document.getElementById('tile-history-title');
    const tileDesc = document.getElementById('tile-history-desc');

    const collapseBtn = document.getElementById('btn-collapse-history');
    if (collapseBtn) collapseBtn.style.display = 'inline-block';

    if (historyOffset >= totalAvailable) {
      if (navText) navText.textContent = `ALL (${totalAvailable})`;
      if (tileTitle) tileTitle.textContent = `ALL (${totalAvailable})`;
      if (tileDesc) tileDesc.textContent = `All ${totalAvailable} logs loaded`;
    } else {
      if (navText) navText.textContent = `+50 HISTORY`;
      if (tileTitle) tileTitle.textContent = `+50 HISTORY`;
      if (tileDesc) tileDesc.textContent = `${historyOffset} of ${totalAvailable} loaded`;
    }

    logActivity('System', 'History Loaded', `Rendered batch of ${batch.length} messages (${historyOffset}/${totalAvailable})`);
  }

  function renderSingleMessage(role, content, timestamp, meta) {
    dismissWelcomeHero();
    if (role === 'assistant') {
      if (!replyFaahPlayedForTurn) {
        replyFaahPlayedForTurn = true;
        playReplyFaahSound();
      }
      if (thinkingCard) {
        if (thinkingCard.parentNode) {
          thinkingCard.parentNode.removeChild(thinkingCard);
        }
        thinkingCard = null;
        currentStreamingCard = null;
        currentStreamingContentEl = null;
      }
    }
    appendMessageCard(role, content, timestamp, meta);
    if (role === 'assistant') {
      replyFaahPlayedForTurn = false;
    }
    scrollToBottom();
  }

  function createEngineSourceBadge(meta) {
    const badge = document.createElement('span');
    badge.className = 'engine-source-badge';

    let icon = '⚡';
    let text = 'GEMINI CLOUD';
    let variant = 'gemini';

    if (!meta) {
      badge.classList.add('badge-gemini');
      badge.innerHTML = `<span class="badge-icon">⚡</span> <span class="badge-text">GEMINI CLOUD</span>`;
      return badge;
    }

    const sourceLabel = meta.source_label || '';
    const engine = (meta.engine || '').toLowerCase();
    const tool = (meta.tool || '').toLowerCase();

    if (tool === 'screenshot' || sourceLabel.includes('SCREENSHOT')) {
      variant = 'screenshot';
      icon = '📸';
      text = 'SCREENSHOT TOOL';
    } else if (sourceLabel.startsWith('APP:')) {
      variant = 'app';
      icon = '📱';
      text = sourceLabel;
    } else if (engine === 'tool' || tool || sourceLabel.startsWith('TOOL:')) {
      variant = 'tool';
      icon = '🛠️';
      text = sourceLabel || `TOOL: ${(tool || 'SYSTEM').toUpperCase()}`;
    } else if (engine === 'ollama' || sourceLabel.includes('OLLAMA')) {
      variant = 'ollama';
      icon = '🦙';
      text = meta.model ? `OLLAMA (${meta.model})` : (sourceLabel || 'OLLAMA LOCAL');
    } else if (engine === 'gemini' || sourceLabel.includes('GEMINI')) {
      variant = 'gemini';
      icon = '⚡';
      text = meta.model ? `GEMINI (${meta.model})` : (sourceLabel || 'GEMINI CLOUD');
    } else if (sourceLabel) {
      variant = 'gemini';
      icon = '⚡';
      text = sourceLabel;
    }

    badge.classList.add(`badge-${variant}`);
    badge.innerHTML = `<span class="badge-icon">${icon}</span> <span class="badge-text">${text}</span>`;
    return badge;
  }

  function appendMessageCard(role, content, timestamp, meta) {
    const isUser = role === 'user';
    const card = document.createElement('div');
    card.className = `message-card ${isUser ? 'user-card' : 'assistant-card'}`;

    const avatar = isUser ? createUserAvatarElement() : createAssistantAvatarElement();

    const body = document.createElement('div');
    body.className = 'message-body';

    const header = document.createElement('div');
    header.className = 'message-header';

    const headerLeft = document.createElement('div');
    headerLeft.className = 'message-header-left';

    const sender = document.createElement('span');
    sender.className = 'sender-name';
    sender.textContent = isUser ? 'You' : 'KIRAHT AI';
    headerLeft.appendChild(sender);

    if (!isUser) {
      const badge = createEngineSourceBadge(meta);
      headerLeft.appendChild(badge);
    }

    const time = document.createElement('span');
    time.className = 'message-timestamp';
    time.textContent = timestamp || getCurrentTime();

    header.appendChild(headerLeft);
    if (!isUser && content) {
      const copyBtn = document.createElement('button');
      copyBtn.type = 'button';
      copyBtn.className = 'btn-msg-copy';
      copyBtn.title = 'Copy reply';
      copyBtn.textContent = '📋';
      copyBtn.addEventListener('click', function () {
        if (navigator.clipboard && navigator.clipboard.writeText) {
          navigator.clipboard.writeText(content).then(() => {
            copyBtn.textContent = '✓';
            setTimeout(() => { copyBtn.textContent = '📋'; }, 1200);
          }).catch(() => {});
        }
      });
      header.appendChild(copyBtn);
    }
    header.appendChild(time);

    const contentEl = document.createElement('div');
    contentEl.className = 'message-content';
    contentEl.innerHTML = formatMarkdown(content);

    // Check for screenshot meta preview
    if (meta && meta.screenshot_url) {
      const img = document.createElement('img');
      img.src = meta.screenshot_url;
      img.className = 'chat-preview-img';
      img.alt = 'Screenshot Preview';
      img.onclick = function () { window.open(meta.screenshot_url, '_blank'); };
      contentEl.appendChild(img);
    }

    body.appendChild(header);
    body.appendChild(contentEl);

    card.appendChild(avatar);
    card.appendChild(body);

    chatViewport.appendChild(card);

    // Synchronize to Voice Transcript Sidebar
    if (typeof appendTranscriptEntry === 'function' && content) {
      appendTranscriptEntry(role, content, timestamp, meta);
    }
    if (!isUser && typeof updateVoiceResponseCard === 'function' && content) {
      updateVoiceResponseCard(content);
    }

    if (!isUser && ((typeof isVoiceModeEnabled !== 'undefined' && isVoiceModeEnabled) || isVoiceTriggered) && content) {
      speakAloud(content);
      isVoiceTriggered = false;
    }
    return contentEl;
  }

  function renderReminderChatCard(reminder) {
    if (!chatViewport || !reminder) return;
    dismissWelcomeHero();

    const card = document.createElement('div');
    card.className = 'message-card assistant-card reminder-card';
    card.setAttribute('data-reminder-id', reminder.id);

    const avatar = createAssistantAvatarElement();

    const body = document.createElement('div');
    body.className = 'message-body';

    const header = document.createElement('div');
    header.className = 'message-header';

    const headerLeft = document.createElement('div');
    headerLeft.className = 'message-header-left';

    const sender = document.createElement('span');
    sender.className = 'sender-name';
    sender.textContent = 'KIRAHT AI';
    headerLeft.appendChild(sender);

    const remBadge = document.createElement('span');
    remBadge.className = 'reminder-header-badge';
    remBadge.innerHTML = `<span>${reminder.icon || '🕌'}</span> ${reminder.category === 'prayer' ? 'PRAYER ALERT' : 'EVENT ALERT'}`;
    headerLeft.appendChild(remBadge);

    const time = document.createElement('span');
    time.className = 'message-timestamp';
    time.textContent = getCurrentTime();

    header.appendChild(headerLeft);
    header.appendChild(time);

    const contentEl = document.createElement('div');
    contentEl.className = 'message-content';
    contentEl.innerHTML = `
      <div style="font-weight: 800; font-size: 13px; color: var(--accent-cyan); margin-bottom: 4px;">
        ${escapeHtml(reminder.title)}
      </div>
      <div style="font-size: 12px; color: var(--text-primary); margin-bottom: 6px;">
        ${escapeHtml(reminder.message)}
      </div>
      <div style="font-family: var(--font-mono); font-size: 11px; color: var(--accent-green); margin-bottom: 8px;">
        ⏱️ Scheduled Time: <strong>${escapeHtml(reminder.time || '')}</strong>
      </div>
    `;

    // Interactive Action Row: Accept & Deny/Snooze
    const actionsRow = document.createElement('div');
    actionsRow.className = 'reminder-actions-row';

    const btnAccept = document.createElement('button');
    btnAccept.className = 'btn-reminder-action btn-reminder-accept';
    btnAccept.type = 'button';
    btnAccept.innerHTML = `<span>✅</span> ACCEPT`;

    const btnDeny = document.createElement('button');
    btnDeny.className = 'btn-reminder-action btn-reminder-deny';
    btnDeny.type = 'button';
    btnDeny.innerHTML = `<span>⏰</span> SNOOZE 10M`;

    btnAccept.onclick = function () {
      handleReminderActionClick(reminder.id, 'accept', card, btnAccept, btnDeny);
    };
    btnDeny.onclick = function () {
      handleReminderActionClick(reminder.id, 'deny', card, btnAccept, btnDeny);
    };

    actionsRow.appendChild(btnAccept);
    actionsRow.appendChild(btnDeny);
    contentEl.appendChild(actionsRow);

    body.appendChild(header);
    body.appendChild(contentEl);

    card.appendChild(avatar);
    card.appendChild(body);

    chatViewport.appendChild(card);
    if (!isUserScrolledUp) {
      scrollToBottom();
    }

    const spokenText = `Sir, reminder for ${reminder.title}. ${reminder.message}`;
    if (typeof speakAloud === 'function') {
      speakAloud(spokenText);
    }
  }

  function handleReminderActionClick(reminderId, action, cardEl, btnAccept, btnDeny, snoozeMinutes) {
    if (btnAccept) btnAccept.disabled = true;
    if (btnDeny) btnDeny.disabled = true;

    if (typeof hideAlarmRingBanner === 'function') {
      hideAlarmRingBanner(reminderId);
    }

    if (action === 'accept') {
      if (btnAccept) {
        btnAccept.innerHTML = `<span>✅</span> ACCEPTED`;
        btnAccept.style.background = 'rgba(0, 255, 136, 0.4)';
      }
      if (btnDeny) btnDeny.style.display = 'none';
    } else {
      const mins = snoozeMinutes || 10;
      if (btnDeny) {
        btnDeny.innerHTML = `<span>⏰</span> SNOOZED (${mins}M)`;
        btnDeny.style.background = 'rgba(255, 170, 0, 0.4)';
      }
      if (btnAccept) btnAccept.style.display = 'none';
    }

    const payload = {
      type: 'reminder_action',
      id: reminderId,
      action: action
    };
    if (snoozeMinutes) {
      payload.snooze_minutes = snoozeMinutes;
    }

    if (!sendWebSocket(payload)) {
      fetch('/api/reminders/action', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ id: reminderId, action: action, snooze_minutes: snoozeMinutes || null })
      }).catch(() => {});
    }
  }

  function renderResourceWarningCard(alert) {
    if (!chatViewport || !alert) return;
    dismissWelcomeHero();
    playGuardianAlertSound();

    const card = document.createElement('div');
    card.className = 'message-card assistant-card guardian-alert-card';

    const avatar = createAssistantAvatarElement();
    const body = document.createElement('div');
    body.className = 'message-body';

    const header = document.createElement('div');
    header.className = 'message-header';
    const procs = Array.isArray(alert.top_processes) ? alert.top_processes : [];
    const procHtml = procs.map(p =>
      `<div>• <strong>${escapeHtml(p.name)}</strong> (PID ${p.pid}): CPU ${p.cpu_percent}% • RAM ${p.ram_mb} MB</div>`
    ).join('');

    header.innerHTML = `
      <div class="message-header-left">
        <span class="sender-name">KIRAHT AI</span>
        <span class="reminder-header-badge" style="border-color:#ff5e5e; color:#ff9090;">🚨 SYSTEM GUARDIAN</span>
      </div>
      <span class="message-timestamp">${escapeHtml(alert.timestamp || getCurrentTime())}</span>
    `;

    const contentEl = document.createElement('div');
    contentEl.className = 'message-content';
    contentEl.innerHTML = `
      <div style="font-weight:800; color:#ff7b7b; margin-bottom:4px;">
        Sustained High ${escapeHtml(alert.metric || 'CPU')} Usage (${escapeHtml(String(alert.value || 90))}%)
      </div>
      <div style="font-size:11px; color:var(--text-secondary); margin-bottom:6px;">
        CPU: <strong>${alert.cpu}%</strong> • RAM: <strong>${alert.ram}%</strong>
      </div>
      <div style="font-family:var(--font-mono); font-size:10.5px; color:#e6f4ff; margin-bottom:8px;">
        ${procHtml || 'No top process details available.'}
      </div>
    `;

    const actionsRow = document.createElement('div');
    actionsRow.className = 'reminder-actions-row';

    const btnInspect = document.createElement('button');
    btnInspect.className = 'btn-reminder-action btn-reminder-accept';
    btnInspect.type = 'button';
    btnInspect.innerHTML = '🔍 INSPECT PROCESS';
    btnInspect.onclick = function () {
      btnInspect.disabled = true;
      sendWebSocket({ type: 'guardian_action', action: 'inspect', top_processes: procs });
    };

    const btnTaskMgr = document.createElement('button');
    btnTaskMgr.className = 'btn-reminder-action btn-reminder-accept';
    btnTaskMgr.type = 'button';
    btnTaskMgr.style.cssText = 'border-color:#f59e0b; color:#fde68a;';
    btnTaskMgr.innerHTML = '🛠️ TASK MANAGER';
    btnTaskMgr.onclick = async function () {
      try {
        await fetch('/api/system/taskmanager', { method: 'POST' });
        showVoiceToast('🛠️ Opening Windows Task Manager...', 'info');
      } catch (e) {
        showVoiceToast('⚠️ Could not open Task Manager', 'error');
      }
    };

    const btnDismiss = document.createElement('button');
    btnDismiss.className = 'btn-reminder-action btn-reminder-deny';
    btnDismiss.type = 'button';
    btnDismiss.innerHTML = '✖ DISMISS';
    btnDismiss.onclick = function () {
      card.remove();
    };

    actionsRow.appendChild(btnTaskMgr);
    actionsRow.appendChild(btnInspect);
    actionsRow.appendChild(btnDismiss);
    contentEl.appendChild(actionsRow);

    body.appendChild(header);
    body.appendChild(contentEl);
    card.appendChild(avatar);
    card.appendChild(body);
    chatViewport.appendChild(card);
    scrollToBottom();
    logActivity('Guardian', `${alert.metric || 'System'} Warning`, `${alert.value || 90}% sustained`);
  }

  // =========================================================================
  // 5. WORD-BY-WORD STREAMING & GEMINI-STYLE THINKING INDICATOR
  // =========================================================================
  function showThinkingIndicator() {
    if (thinkingCard || currentStreamingCard) return;

    const card = document.createElement('div');
    card.className = 'message-card assistant-card thinking-card';

    const avatar = document.createElement('div');
    avatar.className = 'message-avatar';
    const avatarImg = document.createElement('img');
    avatarImg.src = '/static/img/kiraht_ai_logo.png?v=4.0';
    avatarImg.className = 'message-avatar-img assistant-avatar-img';
    avatarImg.alt = 'K';
    avatar.appendChild(avatarImg);

    const body = document.createElement('div');
    body.className = 'message-body';

    const header = document.createElement('div');
    header.className = 'message-header';

    const headerLeft = document.createElement('div');
    headerLeft.className = 'message-header-left';

    const sender = document.createElement('span');
    sender.className = 'sender-name';
    sender.textContent = 'KIRAHT AI';
    headerLeft.appendChild(sender);

    const thinkingBadge = document.createElement('span');
    thinkingBadge.className = 'engine-source-badge badge-thinking';
    thinkingBadge.innerHTML = `<span class="badge-icon">⏳</span> <span class="badge-text">ROUTING...</span>`;
    headerLeft.appendChild(thinkingBadge);

    const time = document.createElement('span');
    time.className = 'message-timestamp';
    time.textContent = getCurrentTime();

    header.appendChild(headerLeft);
    header.appendChild(time);

    const contentEl = document.createElement('div');
    contentEl.className = 'message-content thinking-content';
    contentEl.innerHTML = `
      <div class="thinking-bubble">
        <span class="thinking-dot dot-cyan"></span>
        <span class="thinking-dot dot-purple"></span>
        <span class="thinking-dot dot-blue"></span>
        <span class="thinking-text">Thinking...</span>
      </div>
    `;

    body.appendChild(header);
    body.appendChild(contentEl);

    card.appendChild(avatar);
    card.appendChild(body);

    chatViewport.appendChild(card);
    scrollToBottom();

    thinkingCard = card;
    currentStreamingCard = card;
    currentStreamingContentEl = contentEl;
    logActivity('KIRAHT', 'Processing', 'Analyzing prompt & context...');
  }

  function startWordStreamWorker() {
    if (wordStreamInterval) return;

    wordStreamInterval = setInterval(function () {
      // Background Tab Throttling Protection: If tab is hidden in background, drain immediately
      if (document.hidden && wordStreamQueue.length > 0) {
        accumulatedStreamText += wordStreamQueue.join('');
        wordStreamQueue = [];
        if (currentStreamingContentEl) {
          try {
            currentStreamingContentEl.innerHTML = formatMarkdown(accumulatedStreamText) + '<span class="typing-cursor"></span>';
          } catch (e) {
            currentStreamingContentEl.textContent = accumulatedStreamText;
          }
          if (!isUserScrolledUp) {
            scrollToBottom();
          }
        }
        if (pendingStreamEnd) {
          clearInterval(wordStreamInterval);
          wordStreamInterval = null;
          finishStream(pendingStreamEnd.fullText, pendingStreamEnd.meta);
          pendingStreamEnd = null;
        }
        return;
      }

      if (wordStreamQueue.length > 0) {
        // Adaptive drain: drain faster if backlog accumulates or if stream has ended
        const drainBatch = pendingStreamEnd
          ? Math.min(wordStreamQueue.length, 6)
          : (wordStreamQueue.length > 25 ? 4 : (wordStreamQueue.length > 10 ? 2 : 1));

        for (let i = 0; i < drainBatch; i++) {
          if (wordStreamQueue.length > 0) {
            accumulatedStreamText += wordStreamQueue.shift();
          }
        }
        if (currentStreamingContentEl) {
          try {
            currentStreamingContentEl.innerHTML = formatMarkdown(accumulatedStreamText) + '<span class="typing-cursor"></span>';
          } catch (fmtErr) {
            currentStreamingContentEl.textContent = accumulatedStreamText;
          }
          if (!isUserScrolledUp) {
            scrollToBottom();
          }
        }
      } else if (!isStreamingActive && pendingStreamEnd) {
        // Queue is finished draining and stream has finished
        clearInterval(wordStreamInterval);
        wordStreamInterval = null;
        finishStream(pendingStreamEnd.fullText, pendingStreamEnd.meta);
        pendingStreamEnd = null;
      }
    }, 20); // 20ms cadence gives a fluid, natural word-by-word typing experience
  }

  // Handle Tab Switch (Visibility Change) to instantly drain pending streaming queues
  document.addEventListener('visibilitychange', function () {
    if (!document.hidden && wordStreamQueue.length > 0) {
      accumulatedStreamText += wordStreamQueue.join('');
      wordStreamQueue = [];
      if (currentStreamingContentEl) {
        try {
          currentStreamingContentEl.innerHTML = formatMarkdown(accumulatedStreamText) + '<span class="typing-cursor"></span>';
        } catch (e) {
          currentStreamingContentEl.textContent = accumulatedStreamText;
        }
        if (!isUserScrolledUp) {
          scrollToBottom();
        }
      }
      if (pendingStreamEnd) {
        if (wordStreamInterval) {
          clearInterval(wordStreamInterval);
          wordStreamInterval = null;
        }
        finishStream(pendingStreamEnd.fullText, pendingStreamEnd.meta);
        pendingStreamEnd = null;
      }
    }
  });

  function handleStreamChunk(chunk) {
    if (!chunk) return;

    if (!replyFaahPlayedForTurn) {
      replyFaahPlayedForTurn = true;
      playReplyFaahSound();
    }

    // Reset 45-second watchdog timer on every active chunk so active long responses are never cut short
    if (isGenerating && generationWatchdogTimer) {
      clearTimeout(generationWatchdogTimer);
      generationWatchdogTimer = setTimeout(function () {
        if (isGenerating) {
          console.warn('[HUD] Stream chunk 45s watchdog fired - auto recovering controls');
          logActivity('System', 'Watchdog', 'Stream timed out waiting for next token; controls restored');
          if (thinkingCard && thinkingCard.parentNode) {
            thinkingCard.parentNode.removeChild(thinkingCard);
            thinkingCard = null;
          }
          setGeneratingState(false);
        }
      }, 45000);
    }

    // Seamlessly transition from Gemini-style thinking dots to real streamed tokens
    if (thinkingCard) {
      if (currentStreamingContentEl) {
        currentStreamingContentEl.innerHTML = '';
        currentStreamingContentEl.classList.remove('thinking-content');
      }
      thinkingCard.classList.remove('thinking-card');
      thinkingCard = null;
      accumulatedStreamText = '';
      wordStreamQueue = [];
      isStreamingActive = true;
    }

    if (!currentStreamingCard) {
      dismissWelcomeHero();
      accumulatedStreamText = '';
      wordStreamQueue = [];
      isStreamingActive = true;

      const card = document.createElement('div');
      card.className = 'message-card assistant-card';

      const avatar = document.createElement('div');
      avatar.className = 'message-avatar';
      const avatarImg = document.createElement('img');
      avatarImg.src = '/static/img/kiraht_ai_logo.png?v=4.0';
      avatarImg.className = 'message-avatar-img assistant-avatar-img';
      avatarImg.alt = 'K';
      avatar.appendChild(avatarImg);

      const body = document.createElement('div');
      body.className = 'message-body';

      const header = document.createElement('div');
      header.className = 'message-header';

      const headerLeft = document.createElement('div');
      headerLeft.className = 'message-header-left';

      const sender = document.createElement('span');
      sender.className = 'sender-name';
      sender.textContent = 'KIRAHT AI';
      headerLeft.appendChild(sender);

      const streamBadge = document.createElement('span');
      streamBadge.className = 'engine-source-badge badge-thinking';
      streamBadge.innerHTML = `<span class="badge-icon">⚡</span> <span class="badge-text">STREAMING...</span>`;
      headerLeft.appendChild(streamBadge);

      const time = document.createElement('span');
      time.className = 'message-timestamp';
      time.textContent = getCurrentTime();

      header.appendChild(headerLeft);
      header.appendChild(time);

      const contentEl = document.createElement('div');
      contentEl.className = 'message-content';

      body.appendChild(header);
      body.appendChild(contentEl);

      card.appendChild(avatar);
      card.appendChild(body);

      chatViewport.appendChild(card);

      currentStreamingCard = card;
      currentStreamingContentEl = contentEl;
    }

    // Tokenize chunk into words while preserving spacing and linebreaks
    const tokens = chunk.match(/\S+|\s+/g) || [chunk];
    for (let i = 0; i < tokens.length; i++) {
      wordStreamQueue.push(tokens[i]);
    }

    isStreamingActive = true;
    startWordStreamWorker();
  }

  function handleStreamEnd(fullText, meta) {
    isStreamingActive = false;

    // If queue is already empty, finish immediately
    if (wordStreamQueue.length === 0) {
      if (wordStreamInterval) {
        clearInterval(wordStreamInterval);
        wordStreamInterval = null;
      }
      finishStream(fullText, meta);
    } else {
      // Allow remaining words to drain smoothly, then finish
      pendingStreamEnd = { fullText, meta };
      startWordStreamWorker();

      // Hard safety timer: guarantee stream finishes and STOP resets within 1.2s max
      setTimeout(function () {
        if (pendingStreamEnd) {
          if (wordStreamInterval) {
            clearInterval(wordStreamInterval);
            wordStreamInterval = null;
          }
          finishStream(pendingStreamEnd.fullText, pendingStreamEnd.meta);
          pendingStreamEnd = null;
        }
      }, 1200);
    }
  }

  function finishStream(fullText, meta) {
    let textToRender = fullText || accumulatedStreamText || '';
    if (!textToRender && !currentStreamingCard) {
      textToRender = 'Sir, the command was processed. Systems remain standing by.';
    }
    if (!replyFaahPlayedForTurn && textToRender) {
      replyFaahPlayedForTurn = true;
      playReplyFaahSound();
    }
    try {
      if (!currentStreamingCard && textToRender) {
        if (thinkingCard && thinkingCard.parentNode) {
          thinkingCard.parentNode.removeChild(thinkingCard);
        }
        thinkingCard = null;
        appendMessageCard('assistant', textToRender, getCurrentTime(), meta);
      } else {
        if (currentStreamingCard) {
          const headerLeft = currentStreamingCard.querySelector('.message-header-left');
          if (headerLeft) {
            const oldBadge = headerLeft.querySelector('.engine-source-badge');
            if (oldBadge) {
              headerLeft.removeChild(oldBadge);
            }
            const badge = createEngineSourceBadge(meta);
            headerLeft.appendChild(badge);
          }
        }

        if (currentStreamingContentEl) {
          currentStreamingContentEl.innerHTML = formatMarkdown(textToRender);

          if (meta && meta.screenshot_url) {
            const img = document.createElement('img');
            img.src = meta.screenshot_url;
            img.className = 'chat-preview-img';
            img.alt = 'Screenshot';
            img.onclick = function () { window.open(meta.screenshot_url, '_blank'); };
            currentStreamingContentEl.appendChild(img);
          }
        }
      }

      const engineTag = (meta && meta.engine) ? meta.engine.toUpperCase() : 'AI';
      const sourceLabel = (meta && meta.source_label) ? meta.source_label : `Delivered via ${engineTag}`;
      logActivity('KIRAHT', 'Response Done', sourceLabel);

      // Synchronize to Voice Transcript Sidebar
      if (typeof appendTranscriptEntry === 'function' && textToRender) {
        appendTranscriptEntry('assistant', textToRender, getCurrentTime(), meta);
      }
      if (typeof updateVoiceResponseCard === 'function' && textToRender) {
        updateVoiceResponseCard(textToRender);
      }

      if (((typeof isVoiceModeEnabled !== 'undefined' && isVoiceModeEnabled) || isVoiceTriggered) && textToRender) {
        speakAloud(textToRender);
        isVoiceTriggered = false;
      }
    } catch (finishErr) {
      console.warn('[HUD] finishStream non-fatal warning:', finishErr);
    } finally {
      currentStreamingCard = null;
      currentStreamingContentEl = null;
      accumulatedStreamText = '';
      wordStreamQueue = [];
      thinkingCard = null;
      replyFaahPlayedForTurn = false;
      setGeneratingState(false);
      if (!isUserScrolledUp) {
        scrollToBottom();
      }
    }
  }

  function getWelcomeGreeting() {
    const hr = new Date().getHours();
    if (hr >= 4 && hr < 12) return 'Good Morning, Sir.';
    if (hr >= 12 && hr < 17) return 'Good Afternoon, Sir.';
    if (hr >= 17 && hr < 22) return 'Good Evening, Sir.';
    return 'Late-Night Tactical Session, Sir.';
  }

  function getWelcomeHeroHtml() {
    const greeting = getWelcomeGreeting();
    const now = new Date();
    const todayStr = `${now.toLocaleDateString('en-GB', { day: '2-digit', month: 'short', year: 'numeric' }).toUpperCase()} • READY`;
    return `
      <div class="tactical-welcome-hero instant-boot" id="tactical-welcome-hero">
        <div class="welcome-header">
          <div class="welcome-badge">
            <span class="welcome-pulse-dot"></span>
            <span class="welcome-badge-text">SYS.MK-VII • TACTICAL AI ONLINE</span>
          </div>
          <div class="welcome-time-tag" id="welcome-live-date">${todayStr}</div>
        </div>

        <div class="welcome-main">
          <div class="welcome-avatar-wrap">
            <img src="/static/img/kiraht_ai_logo.png?v=4.0" class="welcome-avatar-img" alt="KIRAHT Core">
            <div class="welcome-avatar-glow"></div>
          </div>
          <div class="welcome-intro">
            <h2 class="welcome-title" id="welcome-greeting-title">${greeting}</h2>
            <p class="welcome-desc">
              Welcome to <strong class="text-cyan">KIRAHT Tactical AI Command</strong>. Workstation telemetry, neural models, and background automations are fully synchronized. Ready for directives.
            </p>
          </div>
        </div>

        <div class="welcome-readiness-grid">
          <div class="readiness-card">
            <span class="readiness-icon">⚡</span>
            <div class="readiness-info">
              <span class="readiness-label">Core Engine</span>
              <span class="readiness-val text-green">OPERATIONAL</span>
            </div>
          </div>
          <div class="readiness-card">
            <span class="readiness-icon">🧠</span>
            <div class="readiness-info">
              <span class="readiness-label">Neural Model</span>
              <span class="readiness-val text-cyan" id="welcome-active-model">qwen2.5:3b / Gemini</span>
            </div>
          </div>
          <div class="readiness-card">
            <span class="readiness-icon">🛡️</span>
            <div class="readiness-info">
              <span class="readiness-label">System State</span>
              <span class="readiness-val text-green">ARMED &amp; READY</span>
            </div>
          </div>
          <div class="readiness-card">
            <span class="readiness-icon">🎙️</span>
            <div class="readiness-info">
              <span class="readiness-label">Voice Protocol</span>
              <span class="readiness-val text-purple">STANDBY (Alt+V)</span>
            </div>
          </div>
        </div>

        <div class="welcome-actions-wrap">
          <span class="welcome-actions-label">QUICK DIRECTIVES:</span>
          <div class="welcome-chips-container">
            <button class="welcome-chip" type="button" data-prompt="Run full system hardware diagnostics and report status.">
              <span>⚡ System Diagnostics</span>
            </button>
            <button class="welcome-chip" type="button" data-prompt="Search the web for latest AI and technology news today.">
              <span>🌐 Web Intelligence</span>
            </button>
            <button class="welcome-chip" type="button" data-prompt="Help me review and debug the code in my current workspace.">
              <span>💻 Code Assistant</span>
            </button>
            <button class="welcome-chip chip-voice" type="button" id="welcome-chip-voice">
              <span>🎙️ Start Voice Mode</span>
            </button>
            <button class="welcome-chip chip-history" type="button" id="welcome-chip-history">
              <span>📜 Load Chat History</span>
            </button>
            <button class="welcome-chip chip-audio" type="button" id="welcome-chip-audio" title="Play Voice Greeting aloud">
              <span>🔊 Voice Greeting</span>
            </button>
          </div>
        </div>
      </div>
    `;
  }

  function dismissWelcomeHero() {
    const hero = document.getElementById('tactical-welcome-hero');
    if (!hero || hero.classList.contains('fade-out')) return;
    hero.classList.remove('delayed-boot');
    hero.classList.remove('boot-complete');
    hero.classList.add('fade-out');
    setTimeout(() => {
      if (hero && hero.parentNode) {
        hero.parentNode.removeChild(hero);
      }
    }, 320);
  }

  function triggerSystemDiagnosticsAction() {
    dismissWelcomeHero();
    const nowTime = getCurrentTime();
    appendMessageCard('user', '⚡ Run full system diagnostics', nowTime);
    showThinkingIndicator();
    setGeneratingState(true);

    fetch('/api/quick-action', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ action: 'system_status' })
    })
      .then(r => r.json())
      .then(data => {
        if (thinkingCard && thinkingCard.parentNode) {
          thinkingCard.parentNode.removeChild(thinkingCard);
          thinkingCard = null;
        }
        setGeneratingState(false);
        if (data && data.result) {
          appendMessageCard('assistant', data.result, getCurrentTime(), data.meta);
          scrollToBottom();
        }
      })
      .catch(err => {
        if (thinkingCard && thinkingCard.parentNode) {
          thinkingCard.parentNode.removeChild(thinkingCard);
          thinkingCard = null;
        }
        setGeneratingState(false);
        appendMessageCard('assistant', 'Sir, unable to retrieve diagnostic telemetry at this time.', getCurrentTime());
        scrollToBottom();
      });
  }

  function initWelcomeHero() {
    const welcomeHero = document.getElementById('tactical-welcome-hero');
    if (!welcomeHero) return;

    // Clean up delayed-boot class once the sequenced startup animation completes
    if (welcomeHero.classList.contains('delayed-boot')) {
      setTimeout(() => {
        const hero = document.getElementById('tactical-welcome-hero');
        if (hero && hero.classList.contains('delayed-boot')) {
          hero.classList.remove('delayed-boot');
          hero.classList.add('boot-complete');
        }
      }, 2750);
    }

    const titleEl = document.getElementById('welcome-greeting-title');
    if (titleEl) {
      titleEl.textContent = getWelcomeGreeting();
    }

    const dateEl = document.getElementById('welcome-live-date');
    if (dateEl) {
      const now = new Date();
      dateEl.textContent = `${now.toLocaleDateString('en-GB', { day: '2-digit', month: 'short', year: 'numeric' }).toUpperCase()} • READY`;
    }

    // Quick prompt chips
    const promptChips = welcomeHero.querySelectorAll('.welcome-chip[data-prompt]');
    promptChips.forEach(chip => {
      chip.onclick = function (e) {
        e.preventDefault();
        const promptText = chip.getAttribute('data-prompt');
        if (promptText && promptText.toLowerCase().includes('hardware diagnostics')) {
          triggerSystemDiagnosticsAction();
          return;
        }
        dismissWelcomeHero();
        const input = document.getElementById('chat-input');
        if (input) {
          input.value = promptText;
          const sendBtn = document.getElementById('btn-send');
          if (sendBtn) sendBtn.click();
        }
      };
    });

    // Voice mode chip
    const voiceChip = document.getElementById('welcome-chip-voice');
    if (voiceChip) {
      voiceChip.onclick = function (e) {
        e.preventDefault();
        dismissWelcomeHero();
        const btnVoiceMode = document.getElementById('btn-voice-mode');
        if (btnVoiceMode) btnVoiceMode.click();
      };
    }

    // History chip
    const historyChip = document.getElementById('welcome-chip-history');
    if (historyChip) {
      historyChip.onclick = function (e) {
        e.preventDefault();
        dismissWelcomeHero();
        displayLoadedHistory();
      };
    }

    // Audio greeting chip
    const audioChip = document.getElementById('welcome-chip-audio');
    if (audioChip) {
      audioChip.onclick = function (e) {
        e.preventDefault();
        const greeting = getWelcomeGreeting();
        speakAloud(`${greeting} Welcome to KIRAHT Tactical AI Command. All systems are operational and ready for your directives, Sir.`);
      };
    }
  }

  function handleChatCleared() {
    thinkingCard = null;
    currentStreamingCard = null;
    currentStreamingContentEl = null;
    wordStreamQueue = [];
    accumulatedStreamText = '';
    isHistoryRendered = false;
    historyOffset = 0;
    setGeneratingState(false);

    const navText = document.getElementById('nav-history-text');
    const btnNav = document.getElementById('btn-load-history');
    const tileTitle = document.getElementById('tile-history-title');
    const tileDesc = document.getElementById('tile-history-desc');
    const collapseBtn = document.getElementById('btn-collapse-history');

    if (navText) navText.textContent = '+50 HISTORY';
    if (btnNav) btnNav.classList.remove('active');
    if (tileTitle) tileTitle.textContent = '+50 HISTORY';
    if (tileDesc) tileDesc.textContent = `${cachedChatHistory.length} past logs saved`;
    if (collapseBtn) collapseBtn.style.display = 'none';

    if (chatViewport) {
      chatViewport.innerHTML = getWelcomeHeroHtml();
      initWelcomeHero();
    }
    if (typeof voiceTranscriptList !== 'undefined' && voiceTranscriptList) {
      voiceTranscriptList.innerHTML = '';
    }
    if (typeof transcriptCountTag !== 'undefined' && transcriptCountTag) {
      transcriptCountTag.textContent = '0 EXCHANGES';
    }
    scrollToBottom();
  }

  // =========================================================================
  // 6. ACTIVITY / TOOL LOG STREAM
  // =========================================================================
  function logActivity(actor, action, detail) {
    if (!activityLogStream) return;

    const entry = document.createElement('div');
    entry.className = 'activity-entry';

    const time = document.createElement('span');
    time.className = 'log-time';
    time.textContent = `[${getCurrentTime(true)}]`;

    const actorEl = document.createElement('span');
    const actLower = (actor || 'System').toLowerCase();
    actorEl.className = `log-actor actor-${actLower}`;
    actorEl.textContent = actor || 'System';

    const arrow = document.createElement('span');
    arrow.className = 'log-arrow';
    arrow.textContent = '➔';

    const actEl = document.createElement('span');
    actEl.className = 'log-action';
    actEl.textContent = action || '';

    const detailEl = document.createElement('span');
    detailEl.className = 'log-detail';
    detailEl.textContent = detail ? `(${detail})` : '';

    entry.appendChild(time);
    entry.appendChild(actorEl);
    entry.appendChild(arrow);
    entry.appendChild(actEl);
    entry.appendChild(detailEl);

    activityLogStream.appendChild(entry);
    activityLogStream.scrollTop = activityLogStream.scrollHeight;

    // Update unread count badge on activity tab if activity pane is in background
    const paneActivityEl = document.getElementById('pane-activity');
    const activityTabBadgeEl = document.getElementById('activity-tab-badge');
    if (paneActivityEl && !paneActivityEl.classList.contains('active') && activityTabBadgeEl) {
      let count = parseInt(activityTabBadgeEl.textContent || '0', 10) || 0;
      count += 1;
      activityTabBadgeEl.textContent = count > 99 ? '99+' : count;
    }

    // Flash left Telemetry panel Tools status on tool or app execution
    if (coreToolsStatus && (actor === 'Tool' || (action && (action.includes('Tool') || action.includes('APP:') || action.includes('Execute'))))) {
      const toolLabel = detail ? detail.replace(/^Source:\s*/i, '').replace(/[()]/g, '') : action;
      coreToolsStatus.innerHTML = `<span class="telem-dot-mini green-pulse"></span> ${toolLabel.substring(0, 16)}`;
      coreToolsStatus.className = 'stat-value text-green';
      if (window._toolStatusResetTimer) clearTimeout(window._toolStatusResetTimer);
      window._toolStatusResetTimer = setTimeout(function () {
        if (coreToolsStatus) {
          coreToolsStatus.innerHTML = `<span class="telem-dot-mini green-pulse"></span> READY`;
        }
      }, 8000);
    }

    // Keep log trimmed to 40 entries
    while (activityLogStream.children.length > 40) {
      activityLogStream.removeChild(activityLogStream.firstChild);
    }

    activityLogStream.scrollTop = activityLogStream.scrollHeight;
  }

  // =========================================================================
  // 7. INPUT, SEND & GENERATION CANCELLATION (STOP) HANDLING
  // =========================================================================
  function setGeneratingState(generating) {
    isGenerating = Boolean(generating);
    if (!btnSend) return;

    if (generationWatchdogTimer) {
      clearTimeout(generationWatchdogTimer);
      generationWatchdogTimer = null;
    }

    if (isGenerating) {
      btnSend.classList.add('btn-cancel');
      btnSend.setAttribute('title', 'Stop Generating (Esc)');
      btnSend.innerHTML = '<span class="btn-cancel-icon" style="font-size:13px;">■</span>';
      if (typeof setReactorState === 'function') setReactorState('thinking');

      // 60-second safety watchdog: Inform user instead of prematurely destroying response
      generationWatchdogTimer = setTimeout(function () {
        if (isGenerating) {
          console.warn('[HUD] Generation latency threshold reached (60s).');
          logActivity('System', 'Engine Latency', 'Neural inference taking longer than usual...');
          if (thinkingCard) {
            const thinkingText = thinkingCard.querySelector('.thinking-text');
            if (thinkingText) {
              thinkingText.textContent = 'Processing prompt... please wait a moment';
            }
          }
        }
      }, 60000);
    } else {
      btnSend.classList.remove('btn-cancel');
      btnSend.setAttribute('title', 'Send Directive (Enter)');
      btnSend.innerHTML = '<span class="send-arrow">➔</span>';
      if (typeof setReactorState === 'function' && typeof isListening !== 'undefined' && !isListening) {
        setReactorState('idle');
      }
    }
  }

  function cancelGeneration() {
    if (!isGenerating && !thinkingCard && !currentStreamingCard && (!window.speechSynthesis || !window.speechSynthesis.speaking)) return;
    logActivity('User', 'Stop', 'Generation / speech halted by user');
    sendWebSocket({ type: 'cancel' });

    if (window.speechSynthesis) {
      window.speechSynthesis.cancel();
    }
    if (typeof stopSpeakingModulation === 'function') {
      stopSpeakingModulation();
    }
    if (equalizerBars) {
      equalizerBars.classList.remove('speaking');
    }

    if (wordStreamInterval) {
      clearInterval(wordStreamInterval);
      wordStreamInterval = null;
    }
    wordStreamQueue = [];
    isStreamingActive = false;
    pendingStreamEnd = null;

    if (thinkingCard) {
      if (thinkingCard.parentNode) {
        thinkingCard.parentNode.removeChild(thinkingCard);
      }
      thinkingCard = null;
    }

    if (currentStreamingContentEl) {
      const cursor = currentStreamingContentEl.querySelector('.typing-cursor');
      if (cursor) cursor.remove();
      const stopNote = document.createElement('span');
      stopNote.className = 'badge-stopped';
      stopNote.textContent = '[Response stopped by user]';
      currentStreamingContentEl.appendChild(stopNote);
    }

    currentStreamingCard = null;
    currentStreamingContentEl = null;
    accumulatedStreamText = '';
    replyFaahPlayedForTurn = false;

    setGeneratingState(false);
    updateStatus('READY', 'Ready for command');
    if (typeof setReactorState === 'function') setReactorState('idle');
    if (typeof setVoicePipelineState === 'function') setVoicePipelineState('idle');
    scrollToBottom();
  }

  function sendMessage() {
    if (isGenerating) {
      cancelGeneration();
      return;
    }

    const text = chatInput.value.trim();
    if (!text) return;
    if (slashCmdPalette) {
      slashCmdPalette.style.display = 'none';
      slashCmdPalette.innerHTML = '';
    }
    dismissWelcomeHero();
    replyFaahPlayedForTurn = false;

    // Immediately render user message card with avatar optimistically (Point 9)
    const nowTime = getCurrentTime();
    appendMessageCard('user', text, nowTime);
    lastOptimisticUserMessage = text;

    chatInput.value = '';
    chatInput.style.height = '40px';
    chatInput.focus();

    // User explicitly entered a message: reset scroll lock and force scroll down to the new message
    isUserScrolledUp = false;
    if (btnScrollBottom) btnScrollBottom.style.display = 'none';
    scrollToBottom(true);

    // Show thinking indicator & switch button to STOP (Point 8)
    showThinkingIndicator();
    setGeneratingState(true);

    // Update live voice readout card and pipeline state
    if (voiceUserText) {
      voiceUserText.textContent = `"${text}"`;
    }
    if (userSpeechStatus) {
      userSpeechStatus.textContent = 'DISPATCHED';
      userSpeechStatus.className = 'speech-live-tag';
    }
    setVoicePipelineState('processing', 'TACTICAL SYNAPSE • DISPATCHING');

    logActivity('User', 'Transmit', text.length > 50 ? text.substring(0, 47) + '...' : text);
    if (!isConnected || !sendWebSocket({ type: 'chat', message: text })) {
      pendingOutboundMessages.push({ type: 'chat', message: text });
      updateStatus('CONNECTING', 'Reconnecting to KIRAHT Core...');
      logActivity('System', 'Queued', 'Directive queued until WebSocket reconnects...');
      if (!ws || ws.readyState === WebSocket.CLOSED) {
        initWebSocket();
      }
    }
  }

  if (btnSend) btnSend.addEventListener('click', sendMessage);

  if (chatInput) {
    const SLASH_COMMANDS = [
      { cmd: '/screen ', desc: 'Current Screen Vision: inspect active screen', run: 'fill' },
      { cmd: '/keo ', desc: 'Search Keo Library MCP (AI skills, prompts, Rust CLI, MCP)', run: 'fill' },
      { cmd: '/notes', desc: 'Open Pinterest-style Pinboard Notes', run: 'open_notes' },
      { cmd: '/status', desc: 'Run full workstation hardware diagnostics', run: 'send' },
      { cmd: '/engine auto', desc: 'Switch AI engine to Hybrid Auto', run: 'send' },
      { cmd: '/engine gemini', desc: 'Switch AI engine to Gemini Cloud', run: 'send' },
      { cmd: '/engine ollama', desc: 'Switch AI engine to Local Ollama', run: 'send' },
      { cmd: '/weather ', desc: 'Check live weather for a city', run: 'fill' },
      { cmd: '/qr ', desc: 'Generate a branded KIRAHT QR code', run: 'fill' },
      { cmd: '/clear', desc: 'Clear chat viewport cleanly', run: 'clear' }
    ];
    let slashMatches = [];
    let slashActiveIdx = 0;

    function hideSlashPalette() {
      if (slashCmdPalette) {
        slashCmdPalette.style.display = 'none';
        slashCmdPalette.innerHTML = '';
      }
      slashMatches = [];
    }

    function applySlashCommand(item) {
      if (!item) return;
      hideSlashPalette();
      if (item.run === 'open_notes') {
        chatInput.value = '';
        openNotesModal();
      } else if (item.run === 'clear') {
        chatInput.value = '';
        handleChatCleared();
      } else if (item.run === 'fill') {
        chatInput.value = item.cmd;
        chatInput.focus();
      } else {
        chatInput.value = item.cmd;
        sendMessage();
      }
    }

    function renderSlashPalette(val) {
      if (!slashCmdPalette) return;
      const trimmed = (val || '').trimStart();
      if (!trimmed.startsWith('/') || trimmed.includes('\n')) {
        hideSlashPalette();
        return;
      }
      const q = trimmed.toLowerCase();
      slashMatches = SLASH_COMMANDS.filter(c => c.cmd.toLowerCase().includes(q) || c.desc.toLowerCase().includes(q));
      if (!slashMatches.length) {
        hideSlashPalette();
        return;
      }
      slashActiveIdx = Math.min(slashActiveIdx, slashMatches.length - 1);
      slashCmdPalette.innerHTML = '';
      slashMatches.forEach((item, idx) => {
        const btn = document.createElement('button');
        btn.type = 'button';
        btn.className = `slash-cmd-item${idx === slashActiveIdx ? ' active' : ''}`;
        btn.innerHTML = `<span class="slash-cmd-name">${escapeHtml(item.cmd)}</span><span class="slash-cmd-desc">${escapeHtml(item.desc)}</span>`;
        btn.addEventListener('click', () => applySlashCommand(item));
        slashCmdPalette.appendChild(btn);
      });
      slashCmdPalette.style.display = 'block';
    }

    chatInput.addEventListener('keydown', function (e) {
      if (slashCmdPalette && slashCmdPalette.style.display !== 'none' && slashMatches.length) {
        if (e.key === 'ArrowDown') {
          e.preventDefault();
          slashActiveIdx = (slashActiveIdx + 1) % slashMatches.length;
          renderSlashPalette(chatInput.value);
          return;
        }
        if (e.key === 'ArrowUp') {
          e.preventDefault();
          slashActiveIdx = (slashActiveIdx - 1 + slashMatches.length) % slashMatches.length;
          renderSlashPalette(chatInput.value);
          return;
        }
        if (e.key === 'Tab' || (e.key === 'Enter' && !e.shiftKey)) {
          e.preventDefault();
          applySlashCommand(slashMatches[slashActiveIdx]);
          return;
        }
        if (e.key === 'Escape') {
          e.preventDefault();
          hideSlashPalette();
          return;
        }
      }
      if (e.key === 'Enter' && !e.shiftKey) {
        e.preventDefault();
        sendMessage();
      } else if (e.key === 'Escape' && isGenerating) {
        e.preventDefault();
        cancelGeneration();
      }
    });

    // Auto-expand textarea without jumping messages
    let prevInputHeight = 40;
    chatInput.addEventListener('input', function () {
      this.style.height = '40px';
      const newHeight = Math.max(40, Math.min(this.scrollHeight, 120));
      this.style.height = newHeight + 'px';
      const heightDelta = newHeight - prevInputHeight;
      prevInputHeight = newHeight;
      if (chatViewport && isUserScrolledUp && heightDelta !== 0) {
        chatViewport.scrollTop += heightDelta;
      }
      renderSlashPalette(this.value);
    });
  }

  if (btnExportChat) {
    btnExportChat.addEventListener('click', function () {
      if (!chatViewport) return;
      const cards = chatViewport.querySelectorAll('.message-card');
      if (!cards.length) {
        showVoiceToast('💬 No chat messages to export yet.', 'info');
        return;
      }
      const lines = ['# KIRAHT AI Tactical Chat Export', ''];
      cards.forEach(c => {
        const sender = c.querySelector('.sender-name')?.textContent || 'Message';
        const ts = c.querySelector('.message-timestamp')?.textContent || '';
        const text = c.querySelector('.message-content')?.innerText?.trim() || '';
        if (text) lines.push(`### ${sender} (${ts})\n${text}\n`);
      });
      const blob = new Blob([lines.join('\n')], { type: 'text/markdown;charset=utf-8' });
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = `kiraht_chat_${new Date().toISOString().slice(0, 10)}.md`;
      document.body.appendChild(a);
      a.click();
      document.body.removeChild(a);
      URL.revokeObjectURL(url);
      logActivity('System', 'Chat Exported', `${cards.length} messages saved as Markdown`);
    });
  }

  window.addEventListener('keydown', function (e) {
    if (e.key === 'Escape' && isGenerating) {
      e.preventDefault();
      cancelGeneration();
    }
  });

  // Clear chat button - Clears screen view while preserving chat_history.json
  if (btnClearChat) {
    btnClearChat.addEventListener('click', function () {
      if (confirm('Start fresh screen session, Sir? (Your chat_history.json will stay completely safe)')) {
        logActivity('User', 'Fresh Screen', 'Clearing active viewport');
        handleChatCleared();
      }
    });
  }

  // =========================================================================
  // 7.1 KIRAHT AI VOICE & TACTICAL INTERFACE ENGINE: AUDIO-REACTIVE ARC REACTOR & BARGE-IN
  // =========================================================================
  const btnMic = document.getElementById('btn-mic');
  const btnVoiceMode = document.getElementById('btn-voice-mode');
  const navVoiceText = document.getElementById('nav-voice-text');
  const equalizerBars = document.getElementById('equalizer-bars');

  // Central Voice Interface elements
  const centralVoiceInterface = document.getElementById('central-voice-interface');
  const voiceAudioStatus = document.getElementById('voice-audio-status');
  const pipelineIdle = document.getElementById('pipeline-idle');
  const pipelineListening = document.getElementById('pipeline-listening');
  const pipelineProcessing = document.getElementById('pipeline-processing');
  const pipelineSpeaking = document.getElementById('pipeline-speaking');
  const userSpeechCard = document.getElementById('user-speech-card');
  const kirahtSpeechCard = document.getElementById('kiraht-speech-card');
  const userSpeechStatus = document.getElementById('user-speech-status');
  const kirahtSpeechStatus = document.getElementById('kiraht-speech-status');
  const voiceUserText = document.getElementById('voice-user-text');
  const voiceKirahtText = document.getElementById('voice-kiraht-text');
  const btnCentralMic = document.getElementById('btn-central-mic');
  const centralMicText = document.getElementById('central-mic-text');
  const btnCentralInterrupt = document.getElementById('btn-central-interrupt');
  const btnReturnChat = document.getElementById('btn-return-chat');

  // Adaptive Right Panel Tabs & Voice Transcript elements
  const tabBtnTranscript = document.getElementById('tab-btn-transcript');
  const tabBtnActions = document.getElementById('tab-btn-actions');
  const voiceTranscriptWrapper = document.getElementById('voice-transcript-wrapper');
  const voiceTranscriptList = document.getElementById('voice-transcript-list');
  const transcriptCountTag = document.getElementById('transcript-count-tag');
  const actionTilesGrid = document.getElementById('action-tiles-grid');
  const chatInputBar = document.getElementById('chat-input-bar');

  let isVoiceModeEnabled = localStorage.getItem('kiraht_voice_mode') === 'true';
  let currentHudMode = localStorage.getItem('kiraht_hud_mode') || (isVoiceModeEnabled ? 'voice' : 'chat');
  let recognition = null;
  let isListening = false;
  let isVoiceTriggered = false;
  let cachedVoices = [];
  let synthKeepAlive = null;
  let speechDebounceTimer = null;
  let activeReactorState = 'idle';
  let currentVoiceStage = 'idle';

  // Helper: Append a message to the Voice Transcript Sidebar
  function appendTranscriptEntry(role, content, timestamp, meta) {
    if (!voiceTranscriptList) return;
    const isUser = role === 'user';
    const clean = isUser ? content : (cleanTextForSpeech(content) || content);
    if (!clean || !clean.trim()) return;

    const entry = document.createElement('div');
    entry.className = `transcript-entry ${isUser ? 'user-entry' : 'assistant-entry'}`;

    const metaDiv = document.createElement('div');
    metaDiv.className = 'transcript-entry-meta';

    const roleTag = document.createElement('span');
    roleTag.className = 'transcript-role-tag';
    roleTag.textContent = isUser ? 'OPERATOR' : 'KIRAHT AI';

    const timeSpan = document.createElement('span');
    timeSpan.className = 'transcript-time';
    timeSpan.textContent = timestamp || getCurrentTime();

    metaDiv.appendChild(roleTag);
    metaDiv.appendChild(timeSpan);
    entry.appendChild(metaDiv);

    const textDiv = document.createElement('div');
    textDiv.className = 'transcript-entry-text';
    textDiv.textContent = clean;
    entry.appendChild(textDiv);

    if (meta && meta.tool) {
      const toolBadge = document.createElement('div');
      toolBadge.className = 'transcript-tool-badge';
      toolBadge.textContent = `⚡ TOOL: ${meta.tool}`;
      entry.appendChild(toolBadge);
    }

    voiceTranscriptList.appendChild(entry);
    voiceTranscriptList.scrollTop = voiceTranscriptList.scrollHeight;

    if (transcriptCountTag) {
      const count = voiceTranscriptList.querySelectorAll('.transcript-entry').length;
      transcriptCountTag.textContent = `${count} EXCHANGES`;
    }
  }

  // Helper: Synchronize entire conversation history into Voice Transcript
  function syncTranscriptWithHistory() {
    if (!voiceTranscriptList) return;
    voiceTranscriptList.innerHTML = '';
    const cards = chatViewport ? chatViewport.querySelectorAll('.message-card') : [];
    cards.forEach(card => {
      const isUser = card.classList.contains('user-card');
      const textEl = card.querySelector('.message-content');
      const timeEl = card.querySelector('.message-timestamp');
      if (textEl && textEl.textContent.trim()) {
        const text = textEl.textContent.trim();
        const time = timeEl ? timeEl.textContent.trim() : getCurrentTime();
        appendTranscriptEntry(isUser ? 'user' : 'assistant', text, time);
      }
    });
  }

  // Helper: Switch Right Panel Tab (Transcript removed - keep Actions active)
  function switchRightTab(tabName) {
    if (tabBtnActions) tabBtnActions.classList.add('active');
    if (tabBtnTranscript) tabBtnTranscript.classList.remove('active');
    if (actionTilesGrid) actionTilesGrid.style.display = 'grid';
    if (voiceTranscriptWrapper) voiceTranscriptWrapper.style.display = 'none';
  }

  // Helper: Update Central Voice Readout Cards
  function updateVoiceResponseCard(text) {
    if (voiceKirahtText) {
      const clean = cleanTextForSpeech(text) || text;
      voiceKirahtText.textContent = `"${clean}"`;
    }
    if (kirahtSpeechStatus) {
      kirahtSpeechStatus.textContent = isVoiceModeEnabled ? 'SPEAKING' : 'DELIVERED';
      kirahtSpeechStatus.className = isVoiceModeEnabled ? 'speech-live-tag tag-speaking' : 'speech-live-tag';
    }
  }

  // Helper: Set Voice State Pipeline (IDLE -> LISTENING -> PROCESSING -> SPEAKING)
  function setVoicePipelineState(stage, detailText) {
    currentVoiceStage = stage;
    const stages = ['idle', 'listening', 'processing', 'speaking'];
    const elMap = {
      idle: pipelineIdle,
      listening: pipelineListening,
      processing: pipelineProcessing,
      speaking: pipelineSpeaking
    };

    stages.forEach(s => {
      const el = elMap[s];
      if (el) {
        if (s === stage) {
          el.classList.add('active');
        } else {
          el.classList.remove('active');
        }
      }
    });

    if (voiceAudioStatus) {
      if (detailText) {
        voiceAudioStatus.textContent = detailText;
      } else {
        const defaults = {
          idle: 'VOICE ENGINE READY • STANDBY',
          listening: 'MICROPHONE ACTIVE • LISTENING...',
          processing: 'TACTICAL SYNAPSE • EXECUTING...',
          speaking: 'AUDIO TRANSMISSION ACTIVE'
        };
        voiceAudioStatus.textContent = defaults[stage] || 'STANDBY';
      }
    }

    if (btnCentralMic) {
      if (stage === 'listening') {
        btnCentralMic.classList.add('active');
        if (centralMicText) centralMicText.textContent = 'MIC ACTIVE';
      } else {
        btnCentralMic.classList.remove('active');
        if (centralMicText) centralMicText.textContent = 'MIC STANDBY';
      }
    }

    // Synchronize Arc Reactor state
    if (stage === 'listening') {
      setReactorState('listening');
    } else if (stage === 'processing') {
      setReactorState('thinking');
    } else if (stage === 'speaking') {
      setReactorState('speaking');
    } else {
      if (!isGenerating && !isListening) {
        setReactorState('idle');
      }
    }
  }

  // 1. Web Audio API Context & Sci-Fi SFX Synthesizer (0 external audio files needed)
  let audioCtx = null;
  function getAudioContext() {
    if (!audioCtx) {
      const AudioCtxClass = window.AudioContext || window.webkitAudioContext;
      if (AudioCtxClass) {
        audioCtx = new AudioCtxClass();
      }
    }
    if (audioCtx && audioCtx.state === 'suspended') {
      audioCtx.resume();
    }
    return audioCtx;
  }

  // Dedicated Sci-Fi "FAAAH" Reply Sound (softened volume, triggered on KIRAHT reply)
  const faahAudio = new Audio('/static/audio/fahhh_KcgAXfs.mp3');
  faahAudio.preload = 'auto';
  faahAudio.volume = 0.22;

  function playReplyFaahSound() {
    if (!isSfxEnabled) return;
    try {
      if (faahAudio) {
        faahAudio.volume = 0.22;
        faahAudio.currentTime = 0;
        const playPromise = faahAudio.play();
        if (playPromise !== undefined) {
          playPromise.catch(function () {
            synthesizeFaahSound();
          });
        }
      } else {
        synthesizeFaahSound();
      }
    } catch (e) {
      synthesizeFaahSound();
    }
  }

  function synthesizeFaahSound() {
    if (!isSfxEnabled) return;
    try {
      const ctx = getAudioContext();
      if (!ctx) return;
      const now = ctx.currentTime;
      const bufSize = Math.floor(ctx.sampleRate * 0.35);
      const buffer = ctx.createBuffer(1, bufSize, ctx.sampleRate);
      const data = buffer.getChannelData(0);
      for (let i = 0; i < bufSize; i++) {
        data[i] = (Math.random() * 2 - 1) * 0.5;
      }
      const noise = ctx.createBufferSource();
      noise.buffer = buffer;

      // Resonant swept bandpass filter ("fffaaahhh" swoosh)
      const filter = ctx.createBiquadFilter();
      filter.type = 'bandpass';
      filter.Q.setValueAtTime(3.8, now);
      filter.frequency.setValueAtTime(3400, now);
      filter.frequency.exponentialRampToValueAtTime(650, now + 0.32);

      const gain = ctx.createGain();
      gain.gain.setValueAtTime(0.005, now);
      gain.gain.linearRampToValueAtTime(0.08, now + 0.02);
      gain.gain.exponentialRampToValueAtTime(0.001, now + 0.35);

      noise.connect(filter);
      filter.connect(gain);
      gain.connect(ctx.destination);
      noise.start(now);
      noise.stop(now + 0.36);

      // Warm plasma tone body
      const osc = ctx.createOscillator();
      const oscGain = ctx.createGain();
      osc.type = 'sine';
      osc.frequency.setValueAtTime(420, now);
      osc.frequency.exponentialRampToValueAtTime(140, now + 0.22);
      oscGain.gain.setValueAtTime(0.03, now);
      oscGain.gain.exponentialRampToValueAtTime(0.001, now + 0.25);
      osc.connect(oscGain);
      oscGain.connect(ctx.destination);
      osc.start(now);
      osc.stop(now + 0.26);
    } catch (err) {
      console.warn('[SFX] Faah sound synth error:', err);
    }
  }

  function playGuardianAlertSound() {
    if (!isSfxEnabled) return;
    try {
      const ctx = getAudioContext();
      if (!ctx) return;
      const now = ctx.currentTime;
      const pulses = [
        { offset: 0.0, freq: 880, dur: 0.12 },
        { offset: 0.15, freq: 660, dur: 0.12 },
        { offset: 0.30, freq: 988, dur: 0.18 }
      ];
      pulses.forEach(p => {
        const osc = ctx.createOscillator();
        const gain = ctx.createGain();
        osc.type = 'triangle';
        osc.frequency.setValueAtTime(p.freq, now + p.offset);
        gain.gain.setValueAtTime(0.004, now + p.offset);
        gain.gain.linearRampToValueAtTime(0.11, now + p.offset + 0.02);
        gain.gain.exponentialRampToValueAtTime(0.001, now + p.offset + p.dur);
        osc.connect(gain);
        gain.connect(ctx.destination);
        osc.start(now + p.offset);
        osc.stop(now + p.offset + p.dur + 0.02);
      });
    } catch (err) {
      console.warn('[SFX] Guardian alert chime error:', err);
    }
  }

  function playSciFiTone(type) {
    if (!isSfxEnabled) return;
    try {
      const ctx = getAudioContext();
      if (!ctx) return;
      const now = ctx.currentTime;

      if (type === 'activate') {
        // High-tech ascending chirp (440Hz -> 880Hz)
        const osc = ctx.createOscillator();
        const gain = ctx.createGain();
        osc.type = 'sine';
        osc.frequency.setValueAtTime(440, now);
        osc.frequency.exponentialRampToValueAtTime(880, now + 0.11);
        gain.gain.setValueAtTime(0.08, now);
        gain.gain.exponentialRampToValueAtTime(0.001, now + 0.13);
        osc.connect(gain);
        gain.connect(ctx.destination);
        osc.start(now);
        osc.stop(now + 0.14);
      } else if (type === 'listen') {
        // Gentle harmonic listening ping (660Hz -> 880Hz)
        const osc = ctx.createOscillator();
        const gain = ctx.createGain();
        osc.type = 'sine';
        osc.frequency.setValueAtTime(660, now);
        osc.frequency.setValueAtTime(880, now + 0.05);
        gain.gain.setValueAtTime(0.06, now);
        gain.gain.exponentialRampToValueAtTime(0.001, now + 0.18);
        osc.connect(gain);
        gain.connect(ctx.destination);
        osc.start(now);
        osc.stop(now + 0.2);
      } else if (type === 'transmit') {
        // Subtle soft uplink confirmation blip (FAAAH is reserved for KIRAHT reply)
        const osc = ctx.createOscillator();
        const gain = ctx.createGain();
        osc.type = 'sine';
        osc.frequency.setValueAtTime(520, now);
        osc.frequency.exponentialRampToValueAtTime(760, now + 0.08);
        gain.gain.setValueAtTime(0.04, now);
        gain.gain.exponentialRampToValueAtTime(0.001, now + 0.09);
        osc.connect(gain);
        gain.connect(ctx.destination);
        osc.start(now);
        osc.stop(now + 0.1);
      } else if (type === 'interrupt') {
        // Tactical cutoff disengage sound (descending 260Hz -> 70Hz sawtooth burst)
        const osc = ctx.createOscillator();
        const gain = ctx.createGain();
        osc.type = 'sawtooth';
        osc.frequency.setValueAtTime(260, now);
        osc.frequency.exponentialRampToValueAtTime(70, now + 0.09);
        gain.gain.setValueAtTime(0.12, now);
        gain.gain.exponentialRampToValueAtTime(0.001, now + 0.11);
        osc.connect(gain);
        gain.connect(ctx.destination);
        osc.start(now);
        osc.stop(now + 0.12);
      } else if (type === 'complete') {
        // Positive completion blip (587Hz -> 880Hz)
        const osc = ctx.createOscillator();
        const gain = ctx.createGain();
        osc.type = 'sine';
        osc.frequency.setValueAtTime(587.33, now);
        osc.frequency.setValueAtTime(880, now + 0.06);
        gain.gain.setValueAtTime(0.06, now);
        gain.gain.exponentialRampToValueAtTime(0.001, now + 0.16);
        osc.connect(gain);
        gain.connect(ctx.destination);
        osc.start(now);
        osc.stop(now + 0.18);
      }
    } catch (e) {
      // AudioContext policy handled gracefully
    }
  }

  // 2. Arc Reactor Core Tactical State Controller
  function setReactorState(state, statusOverride) {
    activeReactorState = state;
    if (!reactorCore) return;

    reactorCore.classList.remove('state-listening', 'state-speaking', 'state-thinking', 'state-interrupted');

    if (state === 'listening') {
      reactorCore.classList.add('state-listening');
      if (coreStatusText) {
        coreStatusText.textContent = statusOverride || '[VOICE: LISTENING]';
        coreStatusText.style.color = 'var(--accent-cyan)';
      }
    } else if (state === 'speaking') {
      reactorCore.classList.add('state-speaking');
      if (coreStatusText) {
        coreStatusText.textContent = statusOverride || '[KIRAHT: SPEAKING]';
        coreStatusText.style.color = '#00aaff';
      }
    } else if (state === 'thinking') {
      reactorCore.classList.add('state-thinking');
      if (coreStatusText) {
        coreStatusText.textContent = statusOverride || '[CORE: PROCESSING]';
        coreStatusText.style.color = 'var(--accent-amber)';
      }
    } else if (state === 'interrupted') {
      reactorCore.classList.add('state-interrupted');
      if (coreStatusText) {
        coreStatusText.textContent = statusOverride || '[ABORT: INTERRUPTED]';
        coreStatusText.style.color = '#ff1744';
      }
    } else {
      // Idle / Normal
      if (coreStatusText) {
        coreStatusText.textContent = 'SYS: ONLINE';
        coreStatusText.style.color = 'var(--accent-green)';
      }
      if (reactorEpicenter) {
        reactorEpicenter.style.transform = 'translate(-50%, -50%) scale(1)';
      }
      if (epicenterPlasmaCore) {
        epicenterPlasmaCore.style.boxShadow = '';
      }
    }
  }

  // 3. Audio-Reactive Real-Time Microphone Analysis Loop
  let micStream = null;
  let micAnalyser = null;
  let micSource = null;
  let micFreqData = null;
  let micRafId = null;
  let currentAmp = 0;

  function startMicAudioAnalysis() {
    if (micRafId) return;
    const ctx = getAudioContext();
    if (!ctx || !navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) return;

    navigator.mediaDevices.getUserMedia({ audio: true, video: false })
      .then(function (stream) {
        micStream = stream;
        micSource = ctx.createMediaStreamSource(stream);
        micAnalyser = ctx.createAnalyser();
        micAnalyser.fftSize = 256;
        micAnalyser.smoothingTimeConstant = 0.7;
        micSource.connect(micAnalyser);
        micFreqData = new Uint8Array(micAnalyser.frequencyBinCount);

        function renderAudioReaction() {
          if (!isListening && activeReactorState !== 'listening') {
            stopMicAudioAnalysis();
            return;
          }

          if (isListening && micAnalyser && micFreqData) {
            micAnalyser.getByteFrequencyData(micFreqData);
            let sum = 0;
            for (let i = 0; i < micFreqData.length; i++) {
              sum += micFreqData[i] * micFreqData[i];
            }
            const rms = Math.sqrt(sum / micFreqData.length) / 128; // ~0 to 1
            const targetAmp = Math.min(1.0, rms * 1.6);
            currentAmp += (targetAmp - currentAmp) * 0.35; // smooth lerp

            // Scale Arc Reactor epicenter based on live voice amplitude!
            if (reactorEpicenter) {
              const scale = 1 + currentAmp * 0.42;
              reactorEpicenter.style.transform = `translate(-50%, -50%) scale(${scale.toFixed(3)})`;
            }
            if (epicenterPlasmaCore) {
              const glow = 20 + currentAmp * 75;
              const alpha = (0.5 + currentAmp * 0.5).toFixed(2);
              epicenterPlasmaCore.style.boxShadow = `0 0 ${glow.toFixed(0)}px rgba(0, 243, 255, ${alpha}), inset 0 0 ${(12 + currentAmp * 35).toFixed(0)}px rgba(0, 255, 170, ${alpha})`;
            }
            if (coreStatusText && isListening) {
              if (currentAmp > 0.08) {
                coreStatusText.textContent = '[VOICE: DETECTING]';
              } else {
                coreStatusText.textContent = '[VOICE: LISTENING]';
              }
            }
          }

          micRafId = requestAnimationFrame(renderAudioReaction);
        }

        micRafId = requestAnimationFrame(renderAudioReaction);
      })
      .catch(function (err) {
        console.warn('[HUD] Audio Analyser mic notice:', err);
      });
  }

  function stopMicAudioAnalysis() {
    if (micRafId) {
      cancelAnimationFrame(micRafId);
      micRafId = null;
    }
    if (micSource) {
      try { micSource.disconnect(); } catch (e) {}
      micSource = null;
    }
    if (micStream) {
      try {
        micStream.getTracks().forEach(t => t.stop());
      } catch (e) {}
      micStream = null;
    }
    currentAmp = 0;
    if (reactorEpicenter && activeReactorState !== 'speaking') {
      reactorEpicenter.style.transform = 'translate(-50%, -50%) scale(1)';
    }
    if (epicenterPlasmaCore && activeReactorState !== 'speaking') {
      epicenterPlasmaCore.style.boxShadow = '';
    }
  }

  // 4. Speech Synthesis Simulated Acoustic Wave Modulation
  let speakingModTimer = null;
  function startSpeakingModulation() {
    if (speakingModTimer) clearInterval(speakingModTimer);
    let step = 0;
    setReactorState('speaking');
    speakingModTimer = setInterval(function () {
      if (!window.speechSynthesis || !window.speechSynthesis.speaking) {
        stopSpeakingModulation();
        return;
      }
      step++;
      const mod = 0.5 + 0.5 * Math.sin(step * 0.45) * (0.8 + 0.2 * Math.cos(step * 0.2));
      if (reactorEpicenter) {
        reactorEpicenter.style.transform = `translate(-50%, -50%) scale(${(1 + mod * 0.22).toFixed(3)})`;
      }
      if (epicenterPlasmaCore) {
        const glow = 25 + mod * 55;
        epicenterPlasmaCore.style.boxShadow = `0 0 ${glow.toFixed(0)}px rgba(0, 170, 255, 0.95), inset 0 0 ${(15 + mod * 25).toFixed(0)}px rgba(0, 243, 255, 0.75)`;
      }
    }, 50);
  }

  function stopSpeakingModulation() {
    if (speakingModTimer) {
      clearInterval(speakingModTimer);
      speakingModTimer = null;
    }
    if (!isListening && !isGenerating) {
      setReactorState('idle');
    }
  }

  // 5. Stop Keywords & Interruption Engine
  const STOP_KEYWORDS = [
    'stop', 'stop it', 'stop talking', 'shut up', 'quiet', 'be quiet',
    'silence', 'pause', 'hold on', 'wait', 'enough', 'cancel',
    'halt', 'terminate', 'neruthu', 'niruthu', 'podhum', 'vaaya moodu', 'iruda'
  ];

  function isStopPhrase(raw) {
    if (!raw) return false;
    const lower = raw.toLowerCase().trim().replace(/[!.,?]/g, '');
    return STOP_KEYWORDS.some(function (k) {
      const regex = new RegExp('(?:^|\\s)' + k + '(?:\\s|$)', 'i');
      return regex.test(lower) || lower === k;
    });
  }

  function triggerVoiceInterruption(phrase) {
    // 1. Immediately cancel vocal speech
    if (window.speechSynthesis) {
      window.speechSynthesis.cancel();
    }
    stopSpeakingModulation();

    // 2. Cancel active streaming / generation
    cancelGeneration();

    // 3. Reset equalizer
    if (equalizerBars) equalizerBars.classList.remove('speaking');

    // 4. Play tactical cutoff sound effect
    playSciFiTone('interrupt');

    // 5. Visual Crimson Shockwave on Arc Reactor
    setReactorState('interrupted');
    setTimeout(function () {
      if (isListening) {
        setReactorState('listening');
      } else {
        setReactorState('idle');
      }
    }, 1200);

    // 5. Update pipeline
    setVoicePipelineState('idle', 'INTERRUPTED BY OPERATOR');
    if (kirahtSpeechStatus) {
      kirahtSpeechStatus.textContent = 'INTERRUPTED';
      kirahtSpeechStatus.className = 'speech-live-tag';
    }

    // 6. Log
    logActivity('User', 'Voice Interrupted', `Halted by command: "${phrase || 'stop'}"`);

    // 7. Clear chat input
    if (chatInput) {
      chatInput.value = '';
      chatInput.placeholder = 'Interrupted. Listening for next command...';
    }
  }

  // 6. Mode Switcher (Chat Mode vs Voice Mode)
  function setHudMode(mode, autoListen = false) {
    currentHudMode = mode;
    localStorage.setItem('kiraht_hud_mode', mode);
    const hudMain = document.getElementById('hud-main');

    if (mode === 'voice') {
      isVoiceModeEnabled = true;
      localStorage.setItem('kiraht_voice_mode', 'true');
      if (hudMain) {
        hudMain.classList.remove('mode-chat');
        hudMain.classList.add('mode-voice');
      }
      if (centralVoiceInterface) {
        centralVoiceInterface.style.display = 'flex';
      }
      if (btnVoiceMode) {
        btnVoiceMode.classList.add('voice-active');
      }
      if (navVoiceText) {
        navVoiceText.textContent = 'VOICE: ACTIVE';
      }
      switchRightTab('actions');
      setVoicePipelineState(isListening ? 'listening' : 'idle', 'VOICE ENGINE ARMED • LISTENING');
      logActivity('System', 'HUD Mode', 'Engaged KIRAHT VOICE COMMAND INTERFACE');

      if (autoListen || !isListening) {
        playSciFiTone('activate');
        startMicListening();
      }
    } else {
      // Chat mode
      isVoiceModeEnabled = false;
      localStorage.setItem('kiraht_voice_mode', 'false');
      if (hudMain) {
        hudMain.classList.remove('mode-voice');
        hudMain.classList.add('mode-chat');
      }
      if (centralVoiceInterface) {
        centralVoiceInterface.style.display = 'none';
      }
      if (btnVoiceMode) {
        btnVoiceMode.classList.remove('voice-active');
      }
      if (navVoiceText) {
        navVoiceText.textContent = 'VOICE: OFF';
      }
      switchRightTab('actions');
      setVoicePipelineState('idle', 'CHAT INTERFACE READY');
      logActivity('System', 'HUD Mode', 'Switched to CHAT INTERFACE');

      if (window.speechSynthesis) window.speechSynthesis.cancel();
      stopSpeakingModulation();
      stopMicListening();
      if (equalizerBars) equalizerBars.classList.remove('speaking');
    }
  }

  function toggleVoiceMode() {
    if (currentHudMode === 'voice') {
      setHudMode('chat', false);
    } else {
      setHudMode('voice', true);
    }
  }

  function updateVoiceModeUI() {
    if (navVoiceText) {
      navVoiceText.textContent = currentHudMode === 'voice' ? 'VOICE: ACTIVE' : 'VOICE: OFF';
    }
    if (btnVoiceMode) {
      if (currentHudMode === 'voice') {
        btnVoiceMode.classList.add('voice-active');
      } else {
        btnVoiceMode.classList.remove('voice-active');
      }
    }
  }

  if (btnVoiceMode) {
    btnVoiceMode.addEventListener('click', toggleVoiceMode);
  }

  // 7. Speech Synthesis Output & Voice Feedback Engine
  function showVoiceToast(msg, type = 'info') {
    let toast = document.getElementById('voice-hud-toast');
    if (!toast) {
      toast = document.createElement('div');
      toast.id = 'voice-hud-toast';
      toast.className = 'voice-hud-toast';
      document.body.appendChild(toast);
    }
    toast.textContent = msg;
    toast.className = `voice-hud-toast show ${type}`;
    if (window._voiceToastTimer) clearTimeout(window._voiceToastTimer);
    window._voiceToastTimer = setTimeout(() => {
      toast.className = 'voice-hud-toast';
    }, 6000);
  }

  function loadCachedVoices() {
    if (window.speechSynthesis) {
      try {
        const v = window.speechSynthesis.getVoices();
        if (v && v.length) {
          cachedVoices = v;
        }
      } catch (e) {}
    }
  }

  if (window.speechSynthesis) {
    loadCachedVoices();
    window.speechSynthesis.onvoiceschanged = loadCachedVoices;
  }

  function startSynthKeepAlive() {
    if (synthKeepAlive) clearInterval(synthKeepAlive);
    synthKeepAlive = setInterval(() => {
      if (window.speechSynthesis && window.speechSynthesis.speaking) {
        window.speechSynthesis.pause();
        window.speechSynthesis.resume();
      } else {
        clearInterval(synthKeepAlive);
        synthKeepAlive = null;
      }
    }, 9000);
  }

  function cleanTextForSpeech(text) {
    if (!text) return '';
    return text
      .replace(/```[\s\S]*?```/g, 'Code block omitted.')
      .replace(/`([^`]+)`/g, '$1')
      .replace(/!\[[^\]]*\]\([^)]+\)/g, '')
      .replace(/\[([^\]]+)\]\([^)]+\)/g, '$1')
      .replace(/[*_#~>]/g, '')
      .replace(/https?:\/\/\S+/g, 'link')
      .replace(/\s+/g, ' ')
      .trim();
  }

  function speakViaBackend(text) {
    if (!text) return;
    const clean = cleanTextForSpeech(text);
    if (!clean) return;
    isAssistantSpeakingNow = true;
    lastAssistantSpokenClean = clean;
    lastAssistantSpokenAt = Date.now();
    if (isListening || isOfflineRecording) {
      stopMicListening();
    }
    const estMs = Math.min(12000, Math.max(2500, clean.length * 75));
    setTimeout(function () {
      isAssistantSpeakingNow = false;
      lastAssistantSpokenAt = Date.now();
    }, estMs);
    fetch('/api/voice/speak', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ text: clean, rate: 175 })
    }).catch(e => console.warn('[HUD] Backend TTS fallback notice:', e));
  }

  function speakAloud(text) {
    const clean = cleanTextForSpeech(text);
    if (!clean) return;

    isAssistantSpeakingNow = true;
    lastAssistantSpokenClean = clean;
    lastAssistantSpokenAt = Date.now();
    // Pause/stop microphone immediately so KIRAHT never hears & executes its own spoken reply
    if (isListening || isOfflineRecording) {
      stopMicListening();
    }

    if (!window.speechSynthesis) {
      speakViaBackend(clean);
      return;
    }

    try {
      window.speechSynthesis.cancel();
    } catch (e) {}

    setTimeout(() => {
      try {
        const utterance = new SpeechSynthesisUtterance(clean);
        utterance.rate = 1.05;
        utterance.pitch = 1.0;

        loadCachedVoices();
        const voices = cachedVoices.length ? cachedVoices : (window.speechSynthesis.getVoices() || []);
        const langVal = localStorage.getItem('kiraht_voice_lang') || 'en-IN';

        let chosenVoice = voices.find(v => v.lang.replace('_', '-').toLowerCase().startsWith(langVal.toLowerCase()));
        if (!chosenVoice) {
          chosenVoice = voices.find(v => v.lang.startsWith('en') && (v.name.includes('Natural') || v.name.includes('Google') || v.name.includes('David') || v.name.includes('Mark') || v.name.includes('Zira') || v.name.includes('Samantha')));
        }
        if (!chosenVoice) {
          chosenVoice = voices.find(v => v.lang.startsWith('en'));
        }
        if (chosenVoice) {
          utterance.voice = chosenVoice;
        }

        utterance.onstart = function () {
          isAssistantSpeakingNow = true;
          lastAssistantSpokenAt = Date.now();
          if (isListening || isOfflineRecording) {
            stopMicListening();
          }
          if (equalizerBars) equalizerBars.classList.add('speaking');
          startSpeakingModulation();
          setVoicePipelineState('speaking', 'KIRAHT AUDIO TRANSMISSION ACTIVE');
          if (voiceKirahtText) {
            voiceKirahtText.textContent = `"${clean}"`;
          }
          if (kirahtSpeechStatus) {
            kirahtSpeechStatus.textContent = 'SPEAKING';
            kirahtSpeechStatus.className = 'speech-live-tag tag-speaking';
          }
          startSynthKeepAlive();
          if (!isMicMutedByUser) ensureRecognitionForBargeIn();
        };

        utterance.onend = function () {
          isAssistantSpeakingNow = false;
          lastAssistantSpokenAt = Date.now();
          if (synthKeepAlive) {
            clearInterval(synthKeepAlive);
            synthKeepAlive = null;
          }
          if (equalizerBars) equalizerBars.classList.remove('speaking');
          stopSpeakingModulation();
          playSciFiTone('complete');
          if (kirahtSpeechStatus) {
            kirahtSpeechStatus.textContent = 'READY';
            kirahtSpeechStatus.className = 'speech-live-tag';
          }

          // Hands-free conversational loop (wait 1.1s for speaker echo decay before arming mic):
          if (isVoiceModeEnabled && !isGenerating && !isMicMutedByUser) {
            setVoicePipelineState('listening', 'CONTINUOUS LISTENING ARMED');
            setTimeout(function () {
              if (!isListening && !isAssistantSpeakingNow && isVoiceModeEnabled && !isMicMutedByUser) {
                startMicListening();
              }
            }, 1100);
          } else {
            setVoicePipelineState('idle', 'SYSTEM IDLE & READY');
          }
        };

        utterance.onerror = function (event) {
          isAssistantSpeakingNow = false;
          lastAssistantSpokenAt = Date.now();
          if (synthKeepAlive) {
            clearInterval(synthKeepAlive);
            synthKeepAlive = null;
          }
          if (equalizerBars) equalizerBars.classList.remove('speaking');
          stopSpeakingModulation();
          if (kirahtSpeechStatus) {
            kirahtSpeechStatus.textContent = 'READY';
            kirahtSpeechStatus.className = 'speech-live-tag';
          }
          setVoicePipelineState('idle');
          // Fallback to backend SAPI5 if browser synthesis failed
          speakViaBackend(clean);
        };

        window.speechSynthesis.speak(utterance);
      } catch (err) {
        console.error('[HUD] SpeechSynthesis error, delegating to backend:', err);
        speakViaBackend(clean);
      }
    }, 45);
  }

  // 8. Dual-Engine Speech Recognition (Hybrid Tamil + English Backend + Web Speech)
  let activeSpeechEngine = localStorage.getItem('kiraht_speech_engine') || 'offline';
  let selectedMicDeviceId = localStorage.getItem('kiraht_mic_device_id') || 'auto';
  let offlineAudioStream = null;
  let offlineAudioContext = null;
  let offlineAudioSource = null;
  let offlineProcessor = null;
  let offlineZeroGain = null;
  let offlineAudioChunks = [];
  let isOfflineRecording = false;
  let isStartingMic = false;
  let lastAudioVolumeTime = 0;
  let hasDetectedSpeech = false;
  let offlineFrameCount = 0;
  let offlineZeroFrames = 0;
  let offlineMaxTimer = null;
  let offlineAmbientRms = 0.002;
  let offlineSpeechStartMs = 0;

  async function populateMicDeviceSelect() {
    const micSelect = document.getElementById('voice-mic-select');
    if (!navigator.mediaDevices || !navigator.mediaDevices.enumerateDevices) return [];
    try {
      const devices = await navigator.mediaDevices.enumerateDevices();
      const inputs = devices.filter(d => d.kind === 'audioinput');
      if (micSelect) {
        const prev = selectedMicDeviceId || 'auto';
        micSelect.innerHTML = '<option value="auto">🎙️ Mic: Auto (Hardware)</option>';
        inputs.forEach((dev, idx) => {
          const opt = document.createElement('option');
          opt.value = dev.deviceId;
          opt.textContent = `🎙️ ${dev.label || ('Microphone ' + (idx + 1))}`;
          micSelect.appendChild(opt);
        });
        micSelect.value = Array.from(micSelect.options).some(o => o.value === prev) ? prev : 'auto';
      }
      return inputs;
    } catch (e) {
      return [];
    }
  }

  function findPreferredHardwareMic(inputs, currentLabel = '') {
    if (!inputs || !inputs.length) return null;
    const isVirtualLabel = (lbl) => /virtual|audiorelay|vb-audio|cable|voicemeeter|stereo mix/i.test(lbl || '');
    const realMics = inputs.filter(d => d.deviceId && d.deviceId !== 'default' && d.deviceId !== 'communications' && !isVirtualLabel(d.label));
    if (!realMics.length) return null;
    // Prefer Microphone Array / Realtek / USB / Headset over generic mappers
    const preferred = realMics.find(d => /microphone array|realtek|headset|usb|internal/i.test(d.label || '')) || realMics[0];
    if (preferred && (!currentLabel || isVirtualLabel(currentLabel))) {
      return preferred;
    }
    return preferred;
  }

  function encodeWAV(samples, sampleRate) {
    const targetSampleRate = 16000;
    let finalSamples = samples;

    // 1. Remove DC offset and trim excessive dead silence while keeping 250ms pre/post roll
    if (samples.length > 0) {
      let mean = 0;
      for (let i = 0; i < samples.length; i++) mean += samples[i];
      mean /= samples.length;
      const centered = new Float32Array(samples.length);
      let rawPeak = 0;
      for (let i = 0; i < samples.length; i++) {
        const v = samples[i] - mean;
        centered[i] = v;
        const av = v < 0 ? -v : v;
        if (av > rawPeak) rawPeak = av;
      }
      const trimThresh = Math.max(0.006, rawPeak * 0.04);
      let firstActive = -1;
      let lastActive = -1;
      for (let i = 0; i < centered.length; i++) {
        const av = centered[i] < 0 ? -centered[i] : centered[i];
        if (av > trimThresh) {
          if (firstActive === -1) firstActive = i;
          lastActive = i;
        }
      }
      if (firstActive !== -1 && lastActive >= firstActive) {
        const rollSamples = Math.floor(sampleRate * 0.25);
        const startIdx = Math.max(0, firstActive - rollSamples);
        const endIdx = Math.min(centered.length, lastActive + rollSamples);
        finalSamples = centered.subarray(startIdx, endIdx);
      } else {
        finalSamples = centered;
      }
    }

    // 2. Anti-aliased box-filter downsampling to 16kHz (preserves crisp cl/t/s/ch consonants)
    if (sampleRate > targetSampleRate && finalSamples.length > 0) {
      const ratio = sampleRate / targetSampleRate;
      const newLength = Math.max(1, Math.floor(finalSamples.length / ratio));
      const resampled = new Float32Array(newLength);
      for (let i = 0; i < newLength; i++) {
        const start = Math.floor(i * ratio);
        const end = Math.min(finalSamples.length, Math.max(start + 1, Math.floor((i + 1) * ratio)));
        let acc = 0;
        for (let j = start; j < end; j++) {
          acc += finalSamples[j];
        }
        resampled[i] = acc / (end - start);
      }
      finalSamples = resampled;
    } else if (sampleRate < targetSampleRate && finalSamples.length > 0) {
      const ratio = sampleRate / targetSampleRate;
      const newLength = Math.max(1, Math.round(finalSamples.length / ratio));
      const resampled = new Float32Array(newLength);
      for (let i = 0; i < newLength; i++) {
        const pos = i * ratio;
        const i0 = Math.min(Math.floor(pos), finalSamples.length - 1);
        const i1 = Math.min(i0 + 1, finalSamples.length - 1);
        const frac = pos - i0;
        resampled[i] = finalSamples[i0] * (1 - frac) + finalSamples[i1] * frac;
      }
      finalSamples = resampled;
    }

    // 3. Gentle RMS normalization (instead of aggressive 14x peak spike boost) + 200ms zero pad
    let sumSq = 0;
    for (let i = 0; i < finalSamples.length; i++) {
      sumSq += finalSamples[i] * finalSamples[i];
    }
    const rms = finalSamples.length > 0 ? Math.sqrt(sumSq / finalSamples.length) : 0;
    const padSamples = Math.floor(targetSampleRate * 0.20);
    const padded = new Float32Array(padSamples * 2 + finalSamples.length);
    const gain = (rms > 0.0005 && rms < 0.09) ? Math.min(6.0, 0.09 / rms) : 1.0;
    for (let i = 0; i < finalSamples.length; i++) {
      padded[padSamples + i] = Math.max(-0.95, Math.min(0.95, finalSamples[i] * gain));
    }
    finalSamples = padded;

    const buffer = new ArrayBuffer(44 + finalSamples.length * 2);
    const view = new DataView(buffer);

    function writeString(view, offset, string) {
      for (let i = 0; i < string.length; i++) {
        view.setUint8(offset + i, string.charCodeAt(i));
      }
    }

    writeString(view, 0, 'RIFF');
    view.setUint32(4, 36 + finalSamples.length * 2, true);
    writeString(view, 8, 'WAVE');
    writeString(view, 12, 'fmt ');
    view.setUint32(16, 16, true);
    view.setUint16(20, 1, true); // PCM format
    view.setUint16(22, 1, true); // Mono channel
    view.setUint32(24, targetSampleRate, true);
    view.setUint32(28, targetSampleRate * 2, true);
    view.setUint16(32, 2, true); // Block align
    view.setUint16(34, 16, true); // 16 bits per sample
    writeString(view, 36, 'data');
    view.setUint32(40, finalSamples.length * 2, true);

    let offset = 44;
    for (let i = 0; i < finalSamples.length; i++, offset += 2) {
      const s = Math.max(-1, Math.min(1, finalSamples[i]));
      view.setInt16(offset, s < 0 ? s * 0x8000 : s * 0x7FFF, true);
    }

    return new Blob([buffer], { type: 'audio/wav' });
  }

  async function startOfflineMicRecording(overrideDeviceId = null) {
    if (isStartingMic || isOfflineRecording || isAssistantSpeakingNow) return;
    isStartingMic = true;
    try {
      if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
        showVoiceToast('⚠️ Microphone access not supported by this browser.', 'error');
        return;
      }

      offlineAudioChunks = [];
      hasDetectedSpeech = false;
      offlineFrameCount = 0;
      offlineZeroFrames = 0;
      offlineAmbientRms = 0.002;
      offlineSpeechStartMs = 0;
      lastAudioVolumeTime = Date.now();
      if (offlineMaxTimer) {
        clearTimeout(offlineMaxTimer);
        offlineMaxTimer = null;
      }

      const targetDevice = overrideDeviceId || (selectedMicDeviceId && selectedMicDeviceId !== 'auto' ? selectedMicDeviceId : null);
      const audioConstraints = targetDevice
        ? { deviceId: { exact: targetDevice }, echoCancellation: true, noiseSuppression: true, autoGainControl: true }
        : { echoCancellation: true, noiseSuppression: true, autoGainControl: true };

      try {
        offlineAudioStream = await navigator.mediaDevices.getUserMedia({ audio: audioConstraints, video: false });
      } catch (constraintErr) {
        // Fallback to default device if exact saved device is unplugged
        offlineAudioStream = await navigator.mediaDevices.getUserMedia({ audio: true, video: false });
      }

      const activeTrack = offlineAudioStream.getAudioTracks()[0];
      const activeLabel = activeTrack ? (activeTrack.label || '') : '';
      const inputs = await populateMicDeviceSelect();

      // Auto-switch away from silent Virtual Mic (e.g. AudioRelay) to real hardware mic when in Auto mode
      if (!overrideDeviceId && (!selectedMicDeviceId || selectedMicDeviceId === 'auto')) {
        if (/virtual|audiorelay|vb-audio|cable|voicemeeter|stereo mix/i.test(activeLabel)) {
          const hwMic = findPreferredHardwareMic(inputs, activeLabel);
          if (hwMic) {
            try { offlineAudioStream.getTracks().forEach(t => t.stop()); } catch (e) {}
            offlineAudioStream = await navigator.mediaDevices.getUserMedia({
              audio: { deviceId: { exact: hwMic.deviceId }, echoCancellation: true, noiseSuppression: true, autoGainControl: true },
              video: false
            });
            logActivity('System', 'Mic Auto-Switch', `Switched from "${activeLabel}" to "${hwMic.label}"`);
            showVoiceToast(`🎙️ Using ${hwMic.label} (instead of Virtual Mic)`, 'info');
          }
        }
      }

      isOfflineRecording = true;
      isListening = true;

      const AudioContextClass = window.AudioContext || window.webkitAudioContext;
      offlineAudioContext = new AudioContextClass();
      if (offlineAudioContext.state === 'suspended') {
        await offlineAudioContext.resume();
      }

      offlineAudioSource = offlineAudioContext.createMediaStreamSource(offlineAudioStream);
      offlineProcessor = offlineAudioContext.createScriptProcessor(4096, 1, 1);
      offlineZeroGain = offlineAudioContext.createGain();
      offlineZeroGain.gain.value = 0;

      offlineProcessor.onaudioprocess = function (e) {
        if (!isOfflineRecording) return;
        const inputData = e.inputBuffer.getChannelData(0);
        offlineAudioChunks.push(new Float32Array(inputData));
        offlineFrameCount++;

        // RMS audio volume detection
        let sum = 0;
        let maxAbs = 0;
        for (let i = 0; i < inputData.length; i++) {
          const v = inputData[i];
          sum += v * v;
          const a = v < 0 ? -v : v;
          if (a > maxAbs) maxAbs = a;
        }
        const rms = Math.sqrt(sum / inputData.length);

        if (maxAbs < 0.00001) {
          offlineZeroFrames++;
          if (offlineZeroFrames === 12 && !overrideDeviceId && (!selectedMicDeviceId || selectedMicDeviceId === 'auto')) {
            const curTrack = offlineAudioStream && offlineAudioStream.getAudioTracks()[0];
            const curDevId = curTrack && curTrack.getSettings ? curTrack.getSettings().deviceId : '';
            populateMicDeviceSelect().then(function (devs) {
              const hwMic = findPreferredHardwareMic(devs, curTrack ? curTrack.label : '');
              if (hwMic && hwMic.deviceId && hwMic.deviceId !== curDevId && isOfflineRecording) {
                stopOfflineMicRecording(false).then(function () {
                  showVoiceToast(`🎙️ Default mic was silent — switching to ${hwMic.label}`, 'info');
                  startOfflineMicRecording(hwMic.deviceId);
                });
              }
            });
            return;
          }
        } else {
          offlineZeroFrames = 0;
        }

        // Calibrate baseline ambient room noise over initial frames so fan hum doesn't trigger early
        if (!hasDetectedSpeech) {
          if (offlineFrameCount <= 4) {
            offlineAmbientRms = Math.min(0.02, Math.max(0.001, (offlineAmbientRms * 0.6) + (rms * 0.4)));
          } else {
            offlineAmbientRms = Math.min(0.02, (offlineAmbientRms * 0.92) + (rms * 0.08));
          }
        }
        const speechThreshold = Math.max(0.008, offlineAmbientRms * 2.5);

        if (rms > speechThreshold) {
          if (!hasDetectedSpeech) {
            offlineSpeechStartMs = Date.now();
          }
          hasDetectedSpeech = true;
          lastAudioVolumeTime = Date.now();
          if (coreStatusText) coreStatusText.textContent = '[VOICE: DETECTING]';
          if (reactorEpicenter) {
            const scale = 1 + Math.min(rms * 3.2, 0.45);
            reactorEpicenter.style.transform = `translate(-50%, -50%) scale(${scale.toFixed(3)})`;
          }
          document.querySelectorAll('.voice-wave-ring').forEach((ring, idx) => {
            const rScale = 1 + Math.min(rms * (2.0 + idx * 0.4), 0.35);
            ring.style.transform = `scale(${rScale.toFixed(3)})`;
            ring.style.opacity = String(Math.min(0.95, 0.25 + rms * 5.0));
          });
          if (epicenterPlasmaCore) {
            const glow = Math.min(90, 24 + rms * 380);
            epicenterPlasmaCore.style.boxShadow = `0 0 ${glow.toFixed(0)}px rgba(0, 243, 255, 0.9), inset 0 0 22px rgba(0, 255, 170, 0.7)`;
          }
        } else {
          if (coreStatusText && isListening) coreStatusText.textContent = '[VOICE: LISTENING]';
          if (reactorEpicenter) {
            reactorEpicenter.style.transform = 'translate(-50%, -50%) scale(1)';
          }
          document.querySelectorAll('.voice-wave-ring').forEach(ring => {
            ring.style.transform = '';
            ring.style.opacity = '';
          });
          // Auto-transcribe cleanly after user pauses speaking for 1.15s (with minimum 0.45s speech)
          const speechSpanMs = offlineSpeechStartMs ? (Date.now() - offlineSpeechStartMs) : 0;
          if (hasDetectedSpeech && speechSpanMs > 450 && Date.now() - lastAudioVolumeTime > 1150) {
            stopOfflineMicRecording(true);
          }
        }
      };

      offlineAudioSource.connect(offlineProcessor);
      offlineProcessor.connect(offlineZeroGain);
      offlineZeroGain.connect(offlineAudioContext.destination);

      // Safety auto-stop after 18s max single utterance
      offlineMaxTimer = setTimeout(function () {
        if (isOfflineRecording) {
          stopOfflineMicRecording(true);
        }
      }, 18000);

      if (btnMic) btnMic.classList.add('listening');
      if (btnCentralMic) {
        btnCentralMic.classList.add('active');
        if (centralMicText) centralMicText.textContent = 'MIC ACTIVE';
      }
      const langBadge = activeVoiceLang === 'ta-IN' ? 'Tamil' : (activeVoiceLang === 'auto' ? 'Tamil + English' : activeVoiceLang);
      if (chatInput) chatInput.placeholder = `Listening (${langBadge})... Speak your command`;
      setVoicePipelineState('listening', `VOICE ACTIVE (${langBadge.toUpperCase()}) • LISTENING...`);
      if (userSpeechStatus) {
        userSpeechStatus.textContent = 'LISTENING';
        userSpeechStatus.className = 'speech-live-tag tag-listening';
      }
      playSciFiTone('activate');
      logActivity('User', 'Mic Active', `Listening (${langBadge})`);

    } catch (err) {
      console.error('[HUD] Mic access notice:', err);
      isOfflineRecording = false;
      isListening = false;
      if (btnMic) btnMic.classList.remove('listening');
      if (btnCentralMic) {
        btnCentralMic.classList.remove('active');
        if (centralMicText) centralMicText.textContent = 'MIC STANDBY';
      }
      setVoicePipelineState('idle');
      showVoiceToast('⚠️ Microphone blocked or unavailable! Allow mic permission in your browser address bar.', 'error');
    } finally {
      isStartingMic = false;
    }
  }

  async function stopOfflineMicRecording(autoTranscribe = true) {
    if (!isOfflineRecording && !isListening) return;
    isOfflineRecording = false;
    isListening = false;
    if (offlineMaxTimer) {
      clearTimeout(offlineMaxTimer);
      offlineMaxTimer = null;
    }

    if (btnMic) btnMic.classList.remove('listening');
    if (btnCentralMic) {
      btnCentralMic.classList.remove('active');
      if (centralMicText) centralMicText.textContent = 'MIC STANDBY';
    }
    if (chatInput) chatInput.placeholder = 'Directive or question...';

    const sampleRate = offlineAudioContext ? offlineAudioContext.sampleRate : 16000;

    if (offlineAudioSource) {
      try { offlineAudioSource.disconnect(); } catch (e) {}
      offlineAudioSource = null;
    }
    if (offlineProcessor) {
      try { offlineProcessor.disconnect(); } catch (e) {}
      offlineProcessor = null;
    }
    if (offlineZeroGain) {
      try { offlineZeroGain.disconnect(); } catch (e) {}
      offlineZeroGain = null;
    }
    if (offlineAudioContext) {
      try { offlineAudioContext.close(); } catch (e) {}
      offlineAudioContext = null;
    }
    if (offlineAudioStream) {
      try {
        offlineAudioStream.getTracks().forEach(t => t.stop());
      } catch (e) {}
      offlineAudioStream = null;
    }

    if (reactorEpicenter) {
      reactorEpicenter.style.transform = '';
    }
    if (epicenterPlasmaCore) {
      epicenterPlasmaCore.style.boxShadow = '';
    }
    document.querySelectorAll('.voice-wave-ring').forEach(ring => {
      ring.style.transform = '';
      ring.style.opacity = '';
    });

    if (!autoTranscribe || offlineAudioChunks.length === 0) {
      setVoicePipelineState('idle');
      if (userSpeechStatus) {
        userSpeechStatus.textContent = 'IDLE';
        userSpeechStatus.className = 'speech-live-tag';
      }
      return;
    }

    // Merge chunks
    const totalLength = offlineAudioChunks.reduce((acc, c) => acc + c.length, 0);
    const merged = new Float32Array(totalLength);
    let offset = 0;
    for (const chunk of offlineAudioChunks) {
      merged.set(chunk, offset);
      offset += chunk.length;
    }
    offlineAudioChunks = [];

    // If recording was less than 0.25s, discard as accidental click
    if (totalLength < sampleRate * 0.25) {
      setVoicePipelineState('idle');
      if (userSpeechStatus) {
        userSpeechStatus.textContent = 'READY';
        userSpeechStatus.className = 'speech-live-tag';
      }
      return;
    }

    setVoicePipelineState('processing', 'TRANSCRIBING SPEECH...');
    if (userSpeechStatus) {
      userSpeechStatus.textContent = 'TRANSCRIBING';
      userSpeechStatus.className = 'speech-live-tag tag-processing';
    }

    const wavBlob = encodeWAV(merged, sampleRate);
    const formData = new FormData();
    formData.append('audio', wavBlob, 'whisper_voice.wav');
    formData.append('lang', activeVoiceLang || localStorage.getItem('kiraht_voice_lang') || 'auto');

    try {
      const resp = await fetch('/api/voice/transcribe', {
        method: 'POST',
        body: formData,
      });
      const contentType = (resp.headers.get('content-type') || '').toLowerCase();
      const data = contentType.includes('application/json')
        ? await resp.json()
        : { status: 'error', message: (await resp.text()).trim() || `HTTP ${resp.status}` };

      if (!resp.ok) {
        throw new Error(data.message || `HTTP ${resp.status}`);
      }

      if (data.status === 'success' && data.text && data.text.trim()) {
        const spoken = data.text.trim();
        if (isLikelySelfEcho(spoken)) {
          logActivity('Voice', 'Echo Filtered', `Ignored KIRAHT TTS echo: "${spoken}"`);
          setVoicePipelineState('idle', 'SYSTEM IDLE & READY');
          if (userSpeechStatus) {
            userSpeechStatus.textContent = 'READY';
            userSpeechStatus.className = 'speech-live-tag';
          }
          return;
        }
        logActivity('User', 'Voice Transcribed', `[${data.language || activeVoiceLang}] ${spoken}`);

        if (voiceUserText) voiceUserText.textContent = `"${spoken}"`;
        if (chatInput) chatInput.value = spoken;
        if (userSpeechStatus) {
          userSpeechStatus.textContent = 'VERIFIED';
          userSpeechStatus.className = 'speech-live-tag';
        }

        if (isStopPhrase(spoken)) {
          triggerVoiceInterruption(spoken);
          return;
        }

        if (isVoiceAutoSendEnabled) {
          playSciFiTone('transmit');
          isVoiceTriggered = true;
          setVoicePipelineState('processing', 'COMMAND DISPATCHING');
          sendMessage();
        } else {
          setVoicePipelineState('idle', 'SPEECH RECOGNIZED • PRESS ➔ TO TRANSMIT');
          if (userSpeechStatus) {
            userSpeechStatus.textContent = 'READY TO TRANSMIT';
            userSpeechStatus.className = 'speech-live-tag tag-listening';
          }
          logActivity('Voice', 'Dictation Loaded (MANUAL)', `Spoken text placed into input bar: "${spoken}"`);
        }

      } else {
        const serverError = (data && data.status === 'error') ? (data.message || 'Voice transcription failed') : '';
        if (serverError) {
          throw new Error(serverError);
        }
        setVoicePipelineState('idle', 'NO SPEECH DETECTED');
        if (userSpeechStatus) {
          userSpeechStatus.textContent = 'READY';
          userSpeechStatus.className = 'speech-live-tag';
        }
        showVoiceToast('🎙️ No clear speech heard — try speaking again.', 'warning');
      }
    } catch (err) {
      console.error('[HUD] Transcribe error:', err);
      showVoiceToast('⚠️ Voice transcribe error: ' + err.message, 'error');
      setVoicePipelineState('idle');
      if (userSpeechStatus) {
        userSpeechStatus.textContent = 'READY';
        userSpeechStatus.className = 'speech-live-tag';
      }
    }
  }

  let isMicMutedByUser = false;

  // Web Speech Recognition Engine (Cloud Fallback)
  function initSpeechRecognition() {
    const SpeechRecognition = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (!SpeechRecognition) return null;

    const rec = new SpeechRecognition();
    rec.continuous = true;
    rec.interimResults = true;
    const currentLang = (activeVoiceLang === 'auto' || !activeVoiceLang) ? 'en-IN' : activeVoiceLang;
    rec.lang = currentLang;

    rec.onstart = function () {
      isListening = true;
      if (btnMic) btnMic.classList.add('listening');
      if (chatInput) chatInput.placeholder = 'KIRAHT Listening... Speak your command or say "Stop"';
      setVoicePipelineState('listening', 'MICROPHONE ACTIVE • LISTENING...');
      if (userSpeechStatus) {
        userSpeechStatus.textContent = 'LISTENING';
        userSpeechStatus.className = 'speech-live-tag tag-listening';
      }
      try {
        startMicAudioAnalysis();
      } catch (e) {}
      logActivity('User', 'Voice Input', 'Microphone active — audio analysis engaged');
    };

    rec.onresult = function (event) {
      if (!isListening || isMicMutedByUser) return;
      let interim = '';
      let final = '';
      for (let i = event.resultIndex; i < event.results.length; ++i) {
        if (event.results[i].isFinal) {
          final += event.results[i][0].transcript;
        } else {
          interim += event.results[i][0].transcript;
        }
      }

      const spoken = (final || interim).trim();
      if (!spoken) return;
      if (isLikelySelfEcho(spoken)) {
        logActivity('Voice', 'Echo Filtered', `Ignored KIRAHT TTS echo: "${spoken}"`);
        return;
      }

      isVoiceTriggered = true;

      if (voiceUserText) {
        voiceUserText.textContent = `"${spoken}"`;
      }
      if (userSpeechStatus) {
        if (final) {
          userSpeechStatus.textContent = 'VERIFIED';
          userSpeechStatus.className = 'speech-live-tag';
        } else {
          userSpeechStatus.textContent = 'STREAMING';
          userSpeechStatus.className = 'speech-live-tag tag-listening';
        }
      }

      const isAssistantSpeaking = window.speechSynthesis && window.speechSynthesis.speaking;
      const isBusy = isAssistantSpeaking || isGenerating;

      if (isStopPhrase(spoken)) {
        triggerVoiceInterruption(spoken);
        return;
      }

      if (isBusy && spoken.length > 2) {
        if (window.speechSynthesis) window.speechSynthesis.cancel();
        stopSpeakingModulation();
        if (isGenerating) cancelGeneration();
        logActivity('User', 'Barge-In', `Interrupting with new prompt: "${spoken}"`);
        playSciFiTone('interrupt');
        setVoicePipelineState('listening', 'BARGE-IN DETECTED');
      }

      if (chatInput) {
        chatInput.value = spoken;
      }

      if (final && final.trim()) {
        const finalText = final.trim();
        if (isStopPhrase(finalText)) return;

        if (isVoiceAutoSendEnabled) {
          // Guard: require at least 5 characters to avoid random classroom chatter
          if (finalText.length < 5) {
            logActivity('Voice', 'Filtered', `Ignored short background chatter: "${finalText}"`);
            return;
          }

          setVoicePipelineState('processing', 'COMMAND VERIFIED • DISPATCHING');
          if (userSpeechStatus) {
            userSpeechStatus.textContent = 'DISPATCHED';
            userSpeechStatus.className = 'speech-live-tag tag-processing';
          }

          if (speechDebounceTimer) clearTimeout(speechDebounceTimer);
          speechDebounceTimer = setTimeout(function () {
            if (chatInput && chatInput.value.trim()) {
              const promptToSend = chatInput.value.trim();
              if (!isStopPhrase(promptToSend)) {
                logActivity('User', 'Voice Transmit', promptToSend);
                playSciFiTone('transmit');
                isVoiceTriggered = true;
                sendMessage();
              }
            }
          }, 1200);
        } else {
          // Manual mode: Spoken words are safely loaded into textarea for user review (prevents classroom noise transmission)
          setVoicePipelineState('idle', 'SPEECH RECOGNIZED • PRESS ➔ TO TRANSMIT');
          if (userSpeechStatus) {
            userSpeechStatus.textContent = 'READY TO TRANSMIT';
            userSpeechStatus.className = 'speech-live-tag tag-listening';
          }
          logActivity('Voice', 'Dictation Loaded', `Spoken text placed into input bar: "${finalText}"`);
        }
      }
    };

    rec.onerror = function (event) {
      const err = event.error;
      console.warn('[HUD] SpeechRecognition error:', err);
      logActivity('System', 'Mic Notice', `Speech error: ${err}`);

      if (err === 'not-allowed') {
        isListening = false;
        stopWebSpeechListening();
        showVoiceToast('⚠️ Microphone blocked! Click the lock/camera icon in your address bar to Allow microphone.', 'error');
        setVoicePipelineState('idle', 'MIC BLOCKED • ALLOW ACCESS');
      } else if (err === 'service-not-allowed' || err === 'network') {
        // Brave browser blocks Google Speech API or offline -> Auto-switch to Local Offline Whisper!
        isListening = false;
        stopWebSpeechListening();
        showVoiceToast('⚠️ Brave/network blocked cloud speech. Switching automatically to 100% Local Offline Whisper...', 'warning');
        activeSpeechEngine = 'offline';
        localStorage.setItem('kiraht_speech_engine', 'offline');
        const engSelect = document.getElementById('voice-engine-select');
        if (engSelect) engSelect.value = 'offline';
        setTimeout(() => {
          startOfflineMicRecording();
        }, 400);
      } else if (err === 'audio-capture') {
        isListening = false;
        stopWebSpeechListening();
        showVoiceToast('⚠️ No microphone detected or microphone is in use by another application.', 'error');
        setVoicePipelineState('idle', 'NO MIC FOUND');
      } else if (err === 'no-speech') {
        // Normal silence timeout
      }
    };

    rec.onend = function () {
      if (isListening && !isMicMutedByUser && isVoiceModeEnabled && activeSpeechEngine === 'web_speech') {
        try {
          rec.start();
        } catch (e) {
          isListening = false;
          stopWebSpeechListening();
        }
      } else {
        stopWebSpeechListening();
      }
    };

    return rec;
  }

  function ensureRecognitionForBargeIn() {
    if (isMicMutedByUser) return;
    if (activeSpeechEngine === 'web_speech') {
      if (!recognition) recognition = initSpeechRecognition();
      if (recognition && !isListening) {
        try {
          isListening = true;
          recognition.start();
          if (btnMic) btnMic.classList.add('listening');
          try { startMicAudioAnalysis(); } catch (e) {}
        } catch (e) {}
      }
    }
  }

  function startWebSpeechListening() {
    if (!recognition) recognition = initSpeechRecognition();
    if (!recognition) {
      logActivity('System', 'Mic Notice', 'Web Speech not supported. Switching to Local Offline Whisper.');
      activeSpeechEngine = 'offline';
      localStorage.setItem('kiraht_speech_engine', 'offline');
      startOfflineMicRecording();
      return;
    }
    const rawLang = activeVoiceLang || localStorage.getItem('kiraht_voice_lang') || 'auto';
    recognition.lang = (rawLang === 'auto') ? 'en-IN' : rawLang;

    if (!isListening) {
      try {
        isListening = true;
        recognition.start();
        playSciFiTone('activate');
      } catch (e) {}
    }
  }

  function stopWebSpeechListening() {
    isListening = false;
    if (recognition) {
      try { recognition.abort(); } catch (e) {
        try { recognition.stop(); } catch (e2) {}
      }
    }
    if (btnMic) btnMic.classList.remove('listening');
    if (btnCentralMic) {
      btnCentralMic.classList.remove('active');
      if (centralMicText) centralMicText.textContent = 'MIC STANDBY';
    }
    try { stopMicAudioAnalysis(); } catch (e) {}
    if (!isGenerating && (!window.speechSynthesis || !window.speechSynthesis.speaking)) {
      setVoicePipelineState('idle');
    }
    if (chatInput) chatInput.placeholder = 'Directive or question...';
    if (userSpeechStatus) {
      userSpeechStatus.textContent = 'IDLE';
      userSpeechStatus.className = 'speech-live-tag';
    }
    if (!isGenerating) setReactorState('idle');
  }

  function startMicListening() {
    if (activeSpeechEngine === 'offline') {
      startOfflineMicRecording();
    } else {
      startWebSpeechListening();
    }
  }

  function stopMicListening() {
    if (activeSpeechEngine === 'offline') {
      stopOfflineMicRecording(false);
    } else {
      stopWebSpeechListening();
    }
  }

  function toggleMicListening() {
    if (isListening || isOfflineRecording) {
      isMicMutedByUser = true;
      if (activeSpeechEngine === 'offline') {
        stopOfflineMicRecording(true);
      } else {
        stopWebSpeechListening();
      }
      logActivity('User', 'Voice Paused', 'Microphone muted/deactivated');
    } else {
      isMicMutedByUser = false;
      startMicListening();
    }
  }

  if (btnMic) {
    btnMic.addEventListener('click', toggleMicListening);
  }

  if (btnCentralMic) {
    btnCentralMic.addEventListener('click', toggleMicListening);
  }

  if (btnCentralInterrupt) {
    btnCentralInterrupt.addEventListener('click', function () {
      triggerVoiceInterruption('Manual button halt');
    });
  }

  const btnVoiceTest = document.getElementById('btn-voice-test');
  if (btnVoiceTest) {
    btnVoiceTest.addEventListener('click', function () {
      showVoiceToast('🔊 Running Audio Test: Speaking diagnostic phrase...', 'info');
      speakAloud('KIRAHT AI voice engine is online and operational, Sir.');
      if (!isListening) {
        startMicListening();
        setTimeout(() => {
          if (!isVoiceModeEnabled) stopMicListening();
        }, 5000);
      }
    });
  }

  const voiceEngineSelect = document.getElementById('voice-engine-select');
  if (voiceEngineSelect) {
    voiceEngineSelect.value = activeSpeechEngine;
    voiceEngineSelect.addEventListener('change', function () {
      activeSpeechEngine = this.value;
      localStorage.setItem('kiraht_speech_engine', activeSpeechEngine);
      const label = activeSpeechEngine === 'offline' ? '⚡ 100% Local Offline Whisper' : '🌐 Cloud Web Speech';
      showVoiceToast(`Speech Engine set to: ${label}`, 'success');
      logActivity('User', 'Speech Engine', activeSpeechEngine);
      if (isListening || isOfflineRecording) {
        stopMicListening();
      }
    });
  }

  const voiceMicSelect = document.getElementById('voice-mic-select');
  if (voiceMicSelect) {
    populateMicDeviceSelect();
    voiceMicSelect.addEventListener('change', function () {
      selectedMicDeviceId = this.value || 'auto';
      localStorage.setItem('kiraht_mic_device_id', selectedMicDeviceId);
      const label = this.options[this.selectedIndex] ? this.options[this.selectedIndex].textContent : selectedMicDeviceId;
      showVoiceToast(`🎙️ Mic input set to: ${label}`, 'success');
      logActivity('User', 'Mic Device', label);
      if (isListening || isOfflineRecording) {
        stopMicListening();
      }
    });
  }

  const voiceLangSelect = document.getElementById('voice-lang-select');
  const btnVoiceLangChip = document.getElementById('btn-voice-lang-chip');
  const voiceLangLabel = document.getElementById('voice-lang-label');

  function syncVoiceLangUI(langVal) {
    activeVoiceLang = langVal || 'auto';
    localStorage.setItem('kiraht_voice_lang', activeVoiceLang);
    if (voiceLangSelect) {
      voiceLangSelect.value = activeVoiceLang;
    }
    if (voiceLangLabel) {
      if (activeVoiceLang === 'auto') {
        voiceLangLabel.textContent = 'EN+TA';
      } else if (activeVoiceLang.startsWith('ta')) {
        voiceLangLabel.textContent = 'TA 🇮🇳';
      } else {
        voiceLangLabel.textContent = 'EN 🇮🇳';
      }
    }
    if (recognition) {
      recognition.lang = (activeVoiceLang === 'auto') ? 'en-IN' : activeVoiceLang;
    }
  }

  if (voiceLangSelect) {
    syncVoiceLangUI(activeVoiceLang);
    voiceLangSelect.addEventListener('change', function () {
      syncVoiceLangUI(this.value);
      const labelMap = {
        'auto': 'AUTO (Tamil + English)',
        'en-IN': 'English (India / Tanglish)',
        'ta-IN': 'தமிழ் (Tamil - TA-IN)',
        'en-US': 'English (US)',
        'en-GB': 'English (UK)'
      };
      showVoiceToast(`🌐 Voice Recognition: ${labelMap[activeVoiceLang] || activeVoiceLang}`, 'success');
      logActivity('User', 'Voice Config', `Language set to ${activeVoiceLang}`);
    });
  }

  if (btnReturnChat) {
    btnReturnChat.addEventListener('click', function () {
      setHudMode('chat', false);
    });
  }

  if (tabBtnTranscript) {
    tabBtnTranscript.addEventListener('click', function () {
      switchRightTab('transcript');
    });
  }

  if (tabBtnActions) {
    tabBtnActions.addEventListener('click', function () {
      switchRightTab('actions');
    });
  }

  // Large Tactical Quick Action Tiles
  document.querySelectorAll('.tactical-action-tile').forEach(function (tile) {
    tile.addEventListener('click', function () {
      const action = this.getAttribute('data-action');
      if (!action) return;

      if (action === 'clear_chat') {
        if (confirm('Start fresh screen session, Sir? (Your chat_history.json will stay completely safe)')) {
          logActivity('User', 'Fresh Screen', 'Clearing active viewport');
          handleChatCleared();
        }
        return;
      }

      if (action === 'load_history') {
        displayLoadedHistory();
        return;
      }

      logActivity('User', 'Action Trigger', action.replace(/_/g, ' ').toUpperCase());
      sendWebSocket({ type: 'quick_action', action: action });
    });
  });

  // Suggestion Chips
  document.querySelectorAll('.chip').forEach(function (chip) {
    chip.addEventListener('click', function () {
      const cmd = this.getAttribute('data-cmd');
      if (cmd && chatInput) {
        logActivity('User', 'Suggestion', cmd);
        chatInput.value = cmd;
        sendMessage();
      }
    });
  });

  // =========================================================================
  // 8. HELPERS & FORMATTING
  // =========================================================================
  function updateStatus(state, detail) {
    if (statusState) {
      statusState.textContent = state || 'READY';
      if (state === 'PROCESSING' || state === 'SEARCHING' || state === 'USING TOOL') {
        statusState.style.color = 'var(--accent-amber)';
      } else {
        statusState.style.color = 'var(--accent-cyan)';
      }
    }
    if (statusDetail) {
      statusDetail.textContent = detail ? `— ${detail}` : '';
    }

    // Synchronize Voice Pipeline State with backend
    if (state === 'PROCESSING' || state === 'SEARCHING' || state === 'USING TOOL') {
      setVoicePipelineState('processing', detail ? `${state}: ${detail}` : 'SYNAPSE COMPUTING...');
    } else if (state === 'READY') {
      if (!isListening && (!window.speechSynthesis || !window.speechSynthesis.speaking)) {
        setVoicePipelineState('idle', 'STANDBY • READY');
      }
    }

    // 3D Arc Reactor dynamic speed controller
    if (reactorCore) {
      if (state === 'PROCESSING' || state === 'SEARCHING' || state === 'USING TOOL' || state === 'RESPONDING') {
        reactorCore.classList.add('active-pulse');
      } else {
        reactorCore.classList.remove('active-pulse');
      }
    }
  }

  // ChatGPT / Claude Style Smart Auto-Scroll & Floating Down-Arrow Button Handler (Triggers only when >= 10 messages scrolled)
  function updateScrollBottomButton() {
    if (!chatViewport || !btnScrollBottom) return;

    const scrollGap = chatViewport.scrollHeight - chatViewport.scrollTop - chatViewport.clientHeight;

    // If near bottom (within 40px), user is reading latest -> resume auto-scroll & hide button
    if (scrollGap <= 40) {
      isUserScrolledUp = false;
      btnScrollBottom.style.display = 'none';
      return;
    }

    // User is scrolled up
    isUserScrolledUp = true;

    // Count how many message cards are below current visible viewport bottom
    const cards = chatViewport.querySelectorAll('.message-card');
    const viewportBottom = chatViewport.scrollTop + chatViewport.clientHeight;
    let cardsBelow = 0;

    for (let i = cards.length - 1; i >= 0; i--) {
      if (cards[i].offsetTop > viewportBottom - 20) {
        cardsBelow++;
      } else {
        break; // Message cards are sequential top-to-bottom
      }
    }

    // Only show if user has scrolled past at least 10 messages (or large scrollGap >= 1200px)
    if (cardsBelow >= 10 || scrollGap >= 1200) {
      btnScrollBottom.style.display = 'flex';
    } else {
      btnScrollBottom.style.display = 'none';
    }
  }

  let lastChatScrollTop = 0;
  if (chatViewport) {
    chatViewport.addEventListener('wheel', function (e) {
      if (e.deltaY < 0) {
        // User scrolled UP: pause auto-scroll immediately so AI response won't drag them down
        isUserScrolledUp = true;
      }
    }, { passive: true });

    chatViewport.addEventListener('touchmove', function () {
      if (chatViewport.scrollTop < lastChatScrollTop) {
        isUserScrolledUp = true;
      }
    }, { passive: true });

    chatViewport.addEventListener('scroll', function () {
      if (chatViewport.scrollTop < lastChatScrollTop - 4) {
        // Detected user actively scrolling up
        isUserScrolledUp = true;
      }
      lastChatScrollTop = chatViewport.scrollTop;
      updateScrollBottomButton();
    }, { passive: true });
  }

  if (btnScrollBottom) {
    btnScrollBottom.addEventListener('click', function () {
      isUserScrolledUp = false;
      if (chatViewport) {
        chatViewport.scrollTo({ top: chatViewport.scrollHeight, behavior: 'smooth' });
      }
      btnScrollBottom.style.display = 'none';
    });
  }

  function scrollToBottom(force = false) {
    if (!chatViewport) return;
    if (isUserScrolledUp && !force) {
      // User is reading previous messages or top of long answer - check threshold
      updateScrollBottomButton();
      return;
    }
    chatViewport.scrollTop = chatViewport.scrollHeight;
  }

  function getCurrentTime(withSeconds = false) {
    const now = new Date();
    return now.toLocaleTimeString([], {
      hour: '2-digit',
      minute: '2-digit',
      second: withSeconds ? '2-digit' : undefined,
    });
  }

  function jsonParseSafe(str) {
    try {
      return JSON.parse(str);
    } catch (e) {
      return null;
    }
  }

  function formatMarkdown(raw) {
    if (!raw) return '';
    // Hide raw internal AI action tags while streaming so users see a clean status pill instead
    let sanitized = raw.replace(/```(?:SYS_CMD|TYPE_TEXT|WHATSAPP|FOLDER_CREATE|DELETE_TARGET):[\s\S]*?(?:```|$)/g, '\n> ⚡ *Executing KIRAHT action...*\n');
    let text = escapeHtml(sanitized);

    // 1. Tactical QR Code Preview Card: ![QR Code](url)
    text = text.replace(/!\[(?:QR Code|QR)\]\(([^)]+)\)/gi, function (match, url) {
      return `
        <div class="qr-preview-card">
          <div class="qr-title"><span>📱</span> TACTICAL QR CODE</div>
          <div class="qr-img-wrap">
            <img src="${url}" class="qr-img" alt="QR Code">
          </div>
          <div class="qr-action-row">
            <a href="${url}" target="_blank" class="qr-action-btn">⤢ Full View</a>
            <a href="${url}" download="kiraht_qr.png" class="qr-action-btn">⬇ Download</a>
          </div>
        </div>
      `;
    });

    // 2. Screenshot Previews: ![Screenshot](url)
    text = text.replace(/!\[Screenshot\]\(([^)]+)\)/gi, function (match, url) {
      return `<img src="${url}" class="chat-preview-img" alt="Screenshot" onclick="window.open('${url}', '_blank')">`;
    });

    // 3. Code blocks: ```language ... ```
    text = text.replace(/```([a-zA-Z0-9_\-\.]*)\n([\s\S]*?)```/g, function (match, lang, code) {
      return `<pre class="code-block"><div class="code-header">${lang || 'code'}</div><code>${code.trim()}</code></pre>`;
    });

    // 4. Inline code: `code`
    text = text.replace(/`([^`]+)`/g, '<code class="inline-code">$1</code>');

    // 5. Bold: **text**
    text = text.replace(/\*\*([^*]+)\*\*/g, '<strong>$1</strong>');

    // 6. Italic: *text*
    text = text.replace(/\*([^*]+)\*/g, '<em>$1</em>');

    // 7. General Markdown Images: ![alt](url)
    text = text.replace(/!\[([^\]]*)\]\(([^)]+)\)/g, '<img src="$2" class="chat-preview-img" alt="$1" onclick="window.open(\'$2\', \'_blank\')">');

    // 8. Line breaks
    text = text.replace(/\n/g, '<br>');

    return text;
  }

  function escapeHtml(str) {
    return str
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;')
      .replace(/'/g, '&#039;');
  }

  // Live HUD Clock, Calendar Date & Uptime Ticker (Monospace Tabular Numerics - No Jitter)
  const hudDate = document.getElementById('hud-date');
  const hudUptimeEl = document.getElementById('hud-uptime');
  let serverSessionStartTs = Date.now();

  function updateLiveClockAndDate() {
    const now = new Date();
    if (hudClock) {
      hudClock.textContent = getCurrentTime(true);
    }
    if (hudDate) {
      const d = String(now.getDate()).padStart(2, '0');
      const months = ['JAN', 'FEB', 'MAR', 'APR', 'MAY', 'JUN', 'JUL', 'AUG', 'SEP', 'OCT', 'NOV', 'DEC'];
      const m = months[now.getMonth()];
      const y = now.getFullYear();
      hudDate.textContent = `${d} ${m} ${y}`;
    }
    if (hudUptimeEl) {
      const elapsedSec = Math.max(0, Math.floor((Date.now() - serverSessionStartTs) / 1000));
      const hrs = Math.floor(elapsedSec / 3600);
      const mins = Math.floor((elapsedSec % 3600) / 60);
      const secs = elapsedSec % 60;
      hudUptimeEl.textContent = hrs > 0 
        ? `UP: ${String(hrs).padStart(2, '0')}h ${String(mins).padStart(2, '0')}m`
        : `UP: ${String(mins).padStart(2, '0')}m ${String(secs).padStart(2, '0')}s`;
    }
  }
  setInterval(updateLiveClockAndDate, 1000);
  updateLiveClockAndDate();

  // =========================================================================
  // INTERACTIVE TACTICAL DROPDOWN CALENDAR (FIGMA / PINTEREST HUD STYLE)
  // =========================================================================
  const btnToggleCalendar = document.getElementById('btn-toggle-calendar');
  const hudCalendarPopup = document.getElementById('hud-calendar-popup');
  const calMonthTitle = document.getElementById('cal-month-title');
  const calDaysGrid = document.getElementById('cal-days-grid');
  const calPrevMonth = document.getElementById('cal-prev-month');
  const calNextMonth = document.getElementById('cal-next-month');
  const calBtnToday = document.getElementById('cal-btn-today');
  const calTodayText = document.getElementById('cal-today-text');

  let calViewYear = new Date().getFullYear();
  let calViewMonth = new Date().getMonth();

  const CAL_MONTHS = [
    'JANUARY', 'FEBRUARY', 'MARCH', 'APRIL', 'MAY', 'JUNE',
    'JULY', 'AUGUST', 'SEPTEMBER', 'OCTOBER', 'NOVEMBER', 'DECEMBER'
  ];

  const HIJRI_MONTHS = [
    '', 'Muharram', 'Safar', "Rabi' al-Awwal", "Rabi' al-Thani",
    'Jumada al-Awwal', 'Jumada al-Thani', 'Rajab', "Sha'ban",
    'Ramadan', 'Shawwal', "Dhul-Qi'dah", 'Dhul-Hijjah'
  ];

  const INDIAN_FIXED_HOLIDAYS = {
    '01-01': [{ name: "New Year's Day", kind: 'holiday', icon: '🎉' }],
    '01-14': [{ name: 'Bhogi / Makar Sankranti', kind: 'holiday', icon: '🌾' }],
    '01-15': [{ name: 'Thai Pongal', kind: 'holiday', icon: '🍚' }],
    '01-16': [{ name: 'Thiruvalluvar Day / Mattu Pongal', kind: 'holiday', icon: '🐂' }],
    '01-26': [{ name: 'Republic Day', kind: 'holiday', icon: '🇮🇳' }],
    '04-14': [{ name: 'Tamil New Year / Ambedkar Jayanti', kind: 'holiday', icon: '🪔' }],
    '05-01': [{ name: 'May Day / Labour Day', kind: 'holiday', icon: '🛠️' }],
    '08-15': [{ name: 'Independence Day', kind: 'holiday', icon: '🇮🇳' }],
    '10-02': [{ name: 'Gandhi Jayanti', kind: 'holiday', icon: '🇮🇳' }],
    '12-25': [{ name: 'Christmas Day', kind: 'holiday', icon: '🎄' }]
  };

  const INDIAN_VARIABLE_HOLIDAYS = {
    // 2025
    '2025-02-11': [{ name: 'Thaipusam', kind: 'holiday', icon: '🛕' }],
    '2025-02-26': [{ name: 'Maha Shivaratri', kind: 'holiday', icon: '🕉️' }],
    '2025-03-14': [{ name: 'Holi', kind: 'holiday', icon: '🎨' }],
    '2025-03-31': [{ name: 'Eid-ul-Fitr (Ramzan)', kind: 'islamic', icon: '🕌' }],
    '2025-04-18': [{ name: 'Good Friday', kind: 'holiday', icon: '✝️' }],
    '2025-06-07': [{ name: 'Bakrid (Eid al-Adha)', kind: 'islamic', icon: '🕌' }],
    '2025-07-06': [{ name: 'Muharram (Ashura)', kind: 'islamic', icon: '🕌' }],
    '2025-08-27': [{ name: 'Vinayagar Chaturthi', kind: 'holiday', icon: '🐘' }],
    '2025-09-05': [{ name: 'Milad-un-Nabi (Mawlid)', kind: 'islamic', icon: '🕌' }],
    '2025-10-01': [{ name: 'Ayudha Pooja', kind: 'holiday', icon: '🪷' }],
    '2025-10-02': [{ name: 'Vijayadashami (Dussehra)', kind: 'holiday', icon: '🏹' }],
    '2025-10-20': [{ name: 'Deepavali (Diwali)', kind: 'holiday', icon: '🪔' }],
    '2025-12-04': [{ name: 'Karthigai Deepam', kind: 'holiday', icon: '🪔' }],
    // 2026
    '2026-02-01': [{ name: 'Thaipusam', kind: 'holiday', icon: '🛕' }],
    '2026-02-15': [{ name: 'Maha Shivaratri', kind: 'holiday', icon: '🕉️' }],
    '2026-03-04': [{ name: 'Holi', kind: 'holiday', icon: '🎨' }],
    '2026-03-19': [{ name: 'Ugadi / Telugu New Year', kind: 'holiday', icon: '🌼' }],
    '2026-03-21': [{ name: 'Eid-ul-Fitr (Ramzan)', kind: 'islamic', icon: '🕌' }],
    '2026-03-26': [{ name: 'Sri Rama Navami', kind: 'holiday', icon: '🛕' }],
    '2026-03-31': [{ name: 'Mahavir Jayanti', kind: 'holiday', icon: '☸️' }],
    '2026-04-03': [{ name: 'Good Friday', kind: 'holiday', icon: '✝️' }],
    '2026-05-01': [{ name: 'Buddha Purnima', kind: 'holiday', icon: '☸️' }],
    '2026-05-27': [{ name: 'Bakrid (Eid al-Adha)', kind: 'islamic', icon: '🕌' }],
    '2026-06-26': [{ name: 'Muharram (Ashura)', kind: 'islamic', icon: '🕌' }],
    '2026-08-26': [{ name: 'Milad-un-Nabi (Mawlid)', kind: 'islamic', icon: '🕌' }],
    '2026-08-28': [{ name: 'Raksha Bandhan', kind: 'holiday', icon: '🧵' }],
    '2026-09-04': [{ name: 'Krishna Jayanthi (Janmashtami)', kind: 'holiday', icon: '🦚' }],
    '2026-09-14': [{ name: 'Vinayagar Chaturthi', kind: 'holiday', icon: '🐘' }],
    '2026-10-19': [{ name: 'Ayudha Pooja (Saraswathi Pooja)', kind: 'holiday', icon: '🪷' }],
    '2026-10-20': [{ name: 'Vijayadashami (Dussehra)', kind: 'holiday', icon: '🏹' }],
    '2026-11-08': [{ name: 'Deepavali (Diwali)', kind: 'holiday', icon: '🪔' }],
    '2026-11-24': [{ name: 'Karthigai Deepam / Guru Nanak Jayanti', kind: 'holiday', icon: '🪔' }],
    // 2027
    '2027-01-22': [{ name: 'Thaipusam', kind: 'holiday', icon: '🛕' }],
    '2027-03-06': [{ name: 'Maha Shivaratri', kind: 'holiday', icon: '🕉️' }],
    '2027-03-10': [{ name: 'Eid-ul-Fitr (Ramzan)', kind: 'islamic', icon: '🕌' }],
    '2027-03-22': [{ name: 'Holi', kind: 'holiday', icon: '🎨' }],
    '2027-03-26': [{ name: 'Good Friday', kind: 'holiday', icon: '✝️' }],
    '2027-05-17': [{ name: 'Bakrid (Eid al-Adha)', kind: 'islamic', icon: '🕌' }],
    '2027-06-16': [{ name: 'Muharram (Ashura)', kind: 'islamic', icon: '🕌' }],
    '2027-08-15': [{ name: 'Milad-un-Nabi (Mawlid)', kind: 'islamic', icon: '🕌' }],
    '2027-09-04': [{ name: 'Vinayagar Chaturthi', kind: 'holiday', icon: '🐘' }],
    '2027-10-09': [{ name: 'Ayudha Pooja', kind: 'holiday', icon: '🪷' }],
    '2027-10-10': [{ name: 'Vijayadashami (Dussehra)', kind: 'holiday', icon: '🏹' }],
    '2027-10-29': [{ name: 'Deepavali (Diwali)', kind: 'holiday', icon: '🪔' }]
  };

  const ISLAMIC_HIJRI_OCCASIONS = {
    '1-1': { name: 'Islamic New Year (1 Muharram)', icon: '🌙' },
    '1-9': { name: "Tasu'a (9 Muharram)", icon: '🕌' },
    '1-10': { name: 'Day of Ashura (10 Muharram)', icon: '🕌' },
    '3-12': { name: 'Eid-e-Milad-un-Nabi (12 Rabi al-Awwal)', icon: '🕌' },
    '7-27': { name: 'Shab-e-Miraj (27 Rajab)', icon: '✨' },
    '8-15': { name: "Shab-e-Barat (15 Sha'ban)", icon: '🌙' },
    '9-1': { name: '1st Ramadan — Fasting Begins (Roza)', icon: '🌙' },
    '9-17': { name: 'Battle of Badr / Nuzul al-Quran', icon: '📖' },
    '9-21': { name: 'Ramadan Odd Night (21st Night)', icon: '✨' },
    '9-23': { name: 'Ramadan Odd Night (23rd Night)', icon: '✨' },
    '9-25': { name: 'Ramadan Odd Night (25th Night)', icon: '✨' },
    '9-27': { name: 'Laylatul Qadr / Shab-e-Qadr (27 Ramadan)', icon: '✨' },
    '9-29': { name: 'Ramadan Odd Night (29th Night)', icon: '✨' },
    '10-1': { name: 'Eid-ul-Fitr (1 Shawwal — Hijri)', icon: '🕌' },
    '12-9': { name: 'Day of Arafah (9 Dhul-Hijjah)', icon: '🕋' },
    '12-10': { name: 'Eid al-Adha / Bakrid (10 Dhul-Hijjah — Hijri)', icon: '🕌' }
  };

  let hijriNumFormatter = null;
  try {
    hijriNumFormatter = new Intl.DateTimeFormat('en-u-ca-islamic-umalqura', {
      day: 'numeric',
      month: 'numeric',
      year: 'numeric'
    });
  } catch (e) {}

  function getHijriInfo(year, monthZeroIdx, day) {
    if (!hijriNumFormatter) return null;
    try {
      const dObj = new Date(year, monthZeroIdx, day, 12, 0, 0);
      const parts = hijriNumFormatter.formatToParts(dObj);
      let hm = 0, hd = 0, hy = '';
      parts.forEach(p => {
        if (p.type === 'month') hm = parseInt(p.value, 10) || 0;
        if (p.type === 'day') hd = parseInt(p.value, 10) || 0;
        if (p.type === 'year') hy = p.value;
      });
      if (!hm || !hd) return null;
      const mName = HIJRI_MONTHS[hm] || `Month ${hm}`;
      return {
        day: hd,
        month: hm,
        year: hy,
        key: `${hm}-${hd}`,
        label: `${hd} ${mName} ${hy} AH`
      };
    } catch (e) {
      return null;
    }
  }

  function toYMD(year, monthZeroIdx, day) {
    return `${year}-${String(monthZeroIdx + 1).padStart(2, '0')}-${String(day).padStart(2, '0')}`;
  }

  let selectedCalYMD = toYMD(new Date().getFullYear(), new Date().getMonth(), new Date().getDate());

  const calSelDateLabel = document.getElementById('cal-sel-date-label');
  const calSelHijri = document.getElementById('cal-sel-hijri');
  const calSelEvents = document.getElementById('cal-sel-events');
  const calMonthHighlights = document.getElementById('cal-month-highlights');
  const memDateTitle = document.getElementById('mem-date-title');
  const memDateCategory = document.getElementById('mem-date-category');
  const memDateYearly = document.getElementById('mem-date-yearly');
  const btnAddMemDate = document.getElementById('btn-add-mem-date');

  const MEM_CAT_ICONS = {
    birthday: '🎂',
    anniversary: '💍',
    islamic: '🕌',
    special: '⭐'
  };

  function getEventsForDate(year, monthZeroIdx, day) {
    const ymd = toYMD(year, monthZeroIdx, day);
    const md = ymd.slice(5);
    const holidays = [];
    const islamic = [];
    const memorable = [];

    (INDIAN_FIXED_HOLIDAYS[md] || []).forEach(h => holidays.push({ ...h }));
    (INDIAN_VARIABLE_HOLIDAYS[ymd] || []).forEach(h => {
      if (h.kind === 'islamic') {
        islamic.push({ ...h });
      } else {
        holidays.push({ ...h });
      }
    });

    const hijri = getHijriInfo(year, monthZeroIdx, day);
    if (hijri && ISLAMIC_HIJRI_OCCASIONS[hijri.key]) {
      const occ = ISLAMIC_HIJRI_OCCASIONS[hijri.key];
      const alreadySameIslamic = islamic.some(x =>
        (occ.name.includes('Eid-ul-Fitr') && x.name.includes('Eid-ul-Fitr')) ||
        (occ.name.includes('Bakrid') && x.name.includes('Bakrid')) ||
        (occ.name.includes('Ashura') && x.name.includes('Ashura')) ||
        (occ.name.includes('Milad') && x.name.includes('Milad'))
      );
      if (!alreadySameIslamic) {
        islamic.push({ name: occ.name, kind: 'islamic', icon: occ.icon });
      }
    }

    const memList = (activeRemindersData && Array.isArray(activeRemindersData.memorable_dates))
      ? activeRemindersData.memorable_dates
      : [];
    memList.forEach(m => {
      if (!m || !m.date) return;
      const matches = m.yearly ? m.date.slice(5) === md : m.date === ymd;
      if (matches) {
        memorable.push({
          ...m,
          icon: MEM_CAT_ICONS[m.category] || '⭐'
        });
      }
    });

    const dow = new Date(year, monthZeroIdx, day).getDay();
    return { ymd, hijri, holidays, islamic, memorable, isSunday: dow === 0, isFriday: dow === 5 };
  }

  function renderSelectedDayPanel(year, monthZeroIdx, day) {
    const info = getEventsForDate(year, monthZeroIdx, day);
    selectedCalYMD = info.ymd;

    const dObj = new Date(year, monthZeroIdx, day);
    const days = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'];
    const months = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
    if (calSelDateLabel) {
      calSelDateLabel.textContent = `${days[dObj.getDay()]}, ${String(day).padStart(2, '0')} ${months[monthZeroIdx]} ${year}`;
    }
    if (calSelHijri) {
      calSelHijri.textContent = info.hijri ? `🌙 ${info.hijri.label}` : '';
    }
    if (!calSelEvents) return;
    calSelEvents.innerHTML = '';

    info.holidays.forEach(h => {
      const b = document.createElement('div');
      b.className = 'cal-event-badge holiday';
      b.innerHTML = `<span>${h.icon || '🇮🇳'} ${escapeHtml(h.name)}</span>`;
      calSelEvents.appendChild(b);
    });

    info.islamic.forEach(isl => {
      const b = document.createElement('div');
      b.className = 'cal-event-badge islamic';
      b.innerHTML = `<span>${isl.icon || '🕌'} ${escapeHtml(isl.name)}</span>`;
      calSelEvents.appendChild(b);
    });

    info.memorable.forEach(mem => {
      const b = document.createElement('div');
      b.className = 'cal-event-badge memorable';
      const yrTag = mem.yearly ? ' (Yearly)' : '';
      b.innerHTML = `
        <span>${mem.icon} ${escapeHtml(mem.title)}${yrTag}</span>
        <button class="btn-del-reminder" title="Delete memorable date" type="button">✕</button>
      `;
      const delBtn = b.querySelector('.btn-del-reminder');
      if (delBtn) {
        delBtn.addEventListener('click', function (e) {
          e.stopPropagation();
          deleteMemorableDate(mem.id);
        });
      }
      calSelEvents.appendChild(b);
    });

    if (info.isFriday) {
      const jb = document.createElement('div');
      jb.className = 'cal-event-badge jumuah';
      jb.innerHTML = `<span>🕌 Jumu'ah Mubarak (Friday Prayer)</span>`;
      calSelEvents.appendChild(jb);
    } else if (info.holidays.length === 0 && info.islamic.length === 0 && info.memorable.length === 0) {
      const emptyEl = document.createElement('div');
      emptyEl.style.cssText = 'font-size:10px; color:var(--text-muted); padding:2px 0;';
      emptyEl.textContent = info.isSunday ? '☀️ Sunday (Weekly Holiday) — Mention a memorable date below.' : 'No holidays on this date — mention a memorable date below.';
      calSelEvents.appendChild(emptyEl);
    }
  }

  function renderMonthHighlights(year, monthZeroIdx, daysInMonth) {
    if (!calMonthHighlights) return;
    calMonthHighlights.innerHTML = '';

    const items = [];
    for (let day = 1; day <= daysInMonth; day++) {
      const info = getEventsForDate(year, monthZeroIdx, day);
      info.holidays.forEach(h => items.push({ day, ymd: info.ymd, icon: h.icon || '🇮🇳', text: h.name, kind: 'holiday' }));
      info.islamic.forEach(isl => items.push({ day, ymd: info.ymd, icon: isl.icon || '🕌', text: isl.name, kind: 'islamic' }));
      info.memorable.forEach(m => items.push({ day, ymd: info.ymd, icon: m.icon || '⭐', text: m.title, kind: 'memorable' }));
    }

    if (items.length === 0) {
      calMonthHighlights.innerHTML = '<div style="font-size:10px; color:var(--text-muted); text-align:center; padding:4px 0;">No listed holidays or memorable dates this month.</div>';
      return;
    }

    items.forEach(it => {
      const row = document.createElement('div');
      row.className = 'cal-highlight-row';
      row.innerHTML = `
        <span class="cal-hl-day">${String(it.day).padStart(2, '0')}</span>
        <span>${it.icon}</span>
        <span class="cal-hl-text" title="${escapeHtml(it.text)}">${escapeHtml(it.text)}</span>
      `;
      row.addEventListener('click', function (e) {
        e.stopPropagation();
        selectedCalYMD = it.ymd;
        renderCalendar(year, monthZeroIdx);
      });
      calMonthHighlights.appendChild(row);
    });
  }

  async function addMemorableDate() {
    if (!memDateTitle) return;
    const title = memDateTitle.value.trim();
    if (!title) return;
    const category = (memDateCategory && memDateCategory.value) || 'special';
    const yearly = memDateYearly ? Boolean(memDateYearly.checked) : true;
    const targetDate = selectedCalYMD || toYMD(calViewYear, calViewMonth, new Date().getDate());

    try {
      const curList = (activeRemindersData && Array.isArray(activeRemindersData.memorable_dates))
        ? [...activeRemindersData.memorable_dates]
        : [];
      curList.push({
        id: `mem_${Date.now()}`,
        date: targetDate,
        title: title,
        category: category,
        yearly: yearly
      });
      const resp = await fetch('/api/reminders/save', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ memorable_dates: curList })
      });
      if (resp.ok) {
        const res = await resp.json();
        activeRemindersData = (res && res.data) ? res.data : { ...(activeRemindersData || {}), memorable_dates: curList };
        memDateTitle.value = '';
        renderCalendar(calViewYear, calViewMonth);
        logActivity('System', 'Memorable Date', `${title} on ${targetDate}`);
      }
    } catch (err) {
      console.warn('[HUD] Failed saving memorable date:', err);
    }
  }

  async function deleteMemorableDate(memId) {
    if (!activeRemindersData || !Array.isArray(activeRemindersData.memorable_dates)) return;
    const updated = activeRemindersData.memorable_dates.filter(m => m.id !== memId);
    try {
      const resp = await fetch('/api/reminders/save', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ memorable_dates: updated })
      });
      if (resp.ok) {
        const res = await resp.json();
        activeRemindersData = (res && res.data) ? res.data : { ...activeRemindersData, memorable_dates: updated };
        renderCalendar(calViewYear, calViewMonth);
      }
    } catch (err) {
      console.warn('[HUD] Failed deleting memorable date:', err);
    }
  }

  if (memDateTitle) {
    memDateTitle.addEventListener('keydown', function (e) {
      if (e.key === 'Enter') {
        e.preventDefault();
        addMemorableDate();
      }
    });
  }

  if (btnAddMemDate) {
    btnAddMemDate.addEventListener('click', function (e) {
      e.stopPropagation();
      addMemorableDate();
    });
  }

  function renderCalendar(year, month) {
    if (!calDaysGrid || !calMonthTitle) return;

    calMonthTitle.textContent = `${CAL_MONTHS[month]} ${year}`;

    const today = new Date();
    const isCurrentMonth = today.getFullYear() === year && today.getMonth() === month;
    const todayDate = today.getDate();

    if (calTodayText) {
      const days = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'];
      const months = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
      calTodayText.textContent = `${days[today.getDay()]}, ${today.getDate()} ${months[today.getMonth()]} ${today.getFullYear()}`;
    }

    calDaysGrid.innerHTML = '';

    // First day index (Monday as 0)
    const firstDay = new Date(year, month, 1).getDay();
    const startOffset = (firstDay + 6) % 7;

    const daysInMonth = new Date(year, month + 1, 0).getDate();
    const daysInPrevMonth = new Date(year, month, 0).getDate();

    // Previous month filler days
    for (let i = startOffset - 1; i >= 0; i--) {
      const cell = document.createElement('div');
      cell.className = 'cal-day-cell other-month';
      cell.textContent = daysInPrevMonth - i;
      calDaysGrid.appendChild(cell);
    }

    let selDayToRender = isCurrentMonth ? todayDate : 1;

    // Current month days
    for (let day = 1; day <= daysInMonth; day++) {
      const info = getEventsForDate(year, month, day);
      if (info.ymd === selectedCalYMD) {
        selDayToRender = day;
      }

      const cell = document.createElement('div');
      cell.className = 'cal-day-cell';
      if (info.isSunday) cell.classList.add('sunday-cell');
      if (info.holidays.length > 0) cell.classList.add('has-holiday');
      if (info.islamic.length > 0) cell.classList.add('has-islamic');
      if (info.memorable.length > 0) cell.classList.add('has-memorable');
      if (isCurrentMonth && day === todayDate) cell.classList.add('today');
      if (info.ymd === selectedCalYMD) cell.classList.add('selected');

      const tooltipParts = [];
      if (info.hijri) tooltipParts.push(info.hijri.label);
      info.holidays.forEach(h => tooltipParts.push(`${h.icon || ''} ${h.name}`.trim()));
      info.islamic.forEach(isl => tooltipParts.push(`${isl.icon || ''} ${isl.name}`.trim()));
      info.memorable.forEach(m => tooltipParts.push(`${m.icon || ''} ${m.title}`.trim()));
      if (tooltipParts.length > 0) {
        cell.title = tooltipParts.join(' | ');
      }

      const dotsHtml = [
        info.holidays.length > 0 ? '<i class="cal-dot cal-dot-holiday"></i>' : '',
        info.islamic.length > 0 ? '<i class="cal-dot cal-dot-islamic"></i>' : '',
        info.memorable.length > 0 ? '<i class="cal-dot cal-dot-memorable"></i>' : ''
      ].join('');

      cell.innerHTML = `<span class="cal-day-num">${day}</span><span class="cal-day-dots">${dotsHtml}</span>`;

      cell.addEventListener('click', function (e) {
        e.stopPropagation();
        calDaysGrid.querySelectorAll('.cal-day-cell').forEach(c => c.classList.remove('selected'));
        cell.classList.add('selected');
        renderSelectedDayPanel(year, month, day);
      });
      calDaysGrid.appendChild(cell);
    }

    // Next month filler days (fill to 35 or 42 grid cells)
    const totalFilled = startOffset + daysInMonth;
    const targetGridCount = totalFilled > 35 ? 42 : 35;
    const nextDaysNeeded = targetGridCount - totalFilled;
    for (let d = 1; d <= nextDaysNeeded; d++) {
      const cell = document.createElement('div');
      cell.className = 'cal-day-cell other-month';
      cell.textContent = d;
      calDaysGrid.appendChild(cell);
    }

    renderSelectedDayPanel(year, month, selDayToRender);
    renderMonthHighlights(year, month, daysInMonth);
  }

  function positionCalendarPopup() {
    if (!hudCalendarPopup) return;
    const anchor = document.getElementById('clock-date-pill') || btnToggleCalendar;
    if (!anchor) return;
    const rect = anchor.getBoundingClientRect();
    const popupWidth = 368;

    hudCalendarPopup.style.position = 'fixed';
    hudCalendarPopup.style.top = `${Math.round(rect.bottom + 8)}px`;

    let rightPos = Math.round(window.innerWidth - rect.right);
    if (rightPos < 12) rightPos = 12;
    if (window.innerWidth - rightPos - popupWidth < 12) {
      rightPos = Math.max(12, window.innerWidth - popupWidth - 12);
    }
    hudCalendarPopup.style.right = `${rightPos}px`;
    hudCalendarPopup.style.left = 'auto';
    hudCalendarPopup.style.zIndex = '999999';
  }

  const btnToggleTimeAlarm = document.getElementById('btn-toggle-time-alarm');
  const hudTimerBadge = document.getElementById('hud-timer-badge');
  let activePopupTab = 'calendar';

  function toggleCalendar(forceState, targetTab) {
    if (!hudCalendarPopup) return;
    const isVisible = hudCalendarPopup.style.display !== 'none';
    let targetState = forceState !== undefined ? forceState : !isVisible;

    // If popup is already open on a DIFFERENT tab and user clicked the other header pill, switch tab instead of closing
    if (forceState === undefined && isVisible && targetTab && activePopupTab !== targetTab) {
      targetState = true;
    }

    if (targetState) {
      calViewYear = new Date().getFullYear();
      calViewMonth = new Date().getMonth();
      renderCalendar(calViewYear, calViewMonth);
      loadAndRenderReminders();
      hudCalendarPopup.style.display = 'block';
      positionCalendarPopup();
      if (targetTab) {
        switchPopupTab(targetTab);
      } else {
        switchPopupTab(activePopupTab || 'calendar');
      }
    } else {
      hudCalendarPopup.style.display = 'none';
      if (btnToggleCalendar) btnToggleCalendar.classList.remove('active');
      if (btnToggleTimeAlarm) btnToggleTimeAlarm.classList.remove('active');
    }
  }

  if (btnToggleCalendar) {
    btnToggleCalendar.addEventListener('click', function (e) {
      e.stopPropagation();
      if (hudCalendarPopup && hudCalendarPopup.style.display !== 'none' && activePopupTab === 'calendar') {
        toggleCalendar(false);
      } else {
        toggleCalendar(true, 'calendar');
      }
    });
  }

  if (btnToggleTimeAlarm) {
    btnToggleTimeAlarm.addEventListener('click', function (e) {
      e.stopPropagation();
      const isTimeTab = activePopupTab === 'alarms' || activePopupTab === 'timer' || activePopupTab === 'reminders';
      if (hudCalendarPopup && hudCalendarPopup.style.display !== 'none' && isTimeTab) {
        toggleCalendar(false);
      } else {
        const preferredTab = (typeof timerRemainingSeconds !== 'undefined' && timerRemainingSeconds > 0) ? 'timer' : 'alarms';
        toggleCalendar(true, preferredTab);
      }
    });
  }

  if (calPrevMonth) {
    calPrevMonth.addEventListener('click', function (e) {
      e.stopPropagation();
      calViewMonth--;
      if (calViewMonth < 0) {
        calViewMonth = 11;
        calViewYear--;
      }
      renderCalendar(calViewYear, calViewMonth);
    });
  }

  if (calNextMonth) {
    calNextMonth.addEventListener('click', function (e) {
      e.stopPropagation();
      calViewMonth++;
      if (calViewMonth > 11) {
        calViewMonth = 0;
        calViewYear++;
      }
      renderCalendar(calViewYear, calViewMonth);
    });
  }

  if (calBtnToday) {
    calBtnToday.addEventListener('click', function (e) {
      e.stopPropagation();
      const t = new Date();
      calViewYear = t.getFullYear();
      calViewMonth = t.getMonth();
      selectedCalYMD = toYMD(calViewYear, calViewMonth, t.getDate());
      renderCalendar(calViewYear, calViewMonth);
    });
  }

  // =========================================================================
  // POPUP TABS: CALENDAR / ALARMS / TIMER & STOPWATCH / PRAYER SCHEDULE
  // =========================================================================
  const tabBtnCalendar = document.getElementById('tab-btn-calendar');
  const tabBtnAlarms = document.getElementById('tab-btn-alarms');
  const tabBtnTimer = document.getElementById('tab-btn-timer');
  const tabBtnReminders = document.getElementById('tab-btn-reminders');

  const tabContentCalendar = document.getElementById('tab-content-calendar');
  const tabContentAlarms = document.getElementById('tab-content-alarms');
  const tabContentTimer = document.getElementById('tab-content-timer');
  const tabContentReminders = document.getElementById('tab-content-reminders');

  const alarmsListEl = document.getElementById('alarms-list');
  const newAlarmTitle = document.getElementById('new-alarm-title');
  const newAlarmTime = document.getElementById('new-alarm-time');
  const newAlarmRepeat = document.getElementById('new-alarm-repeat');
  const btnAddAlarm = document.getElementById('btn-add-alarm');

  const prayerTimesList = document.getElementById('prayer-times-list');
  const customRemindersList = document.getElementById('custom-reminders-list');
  const btnSavePrayers = document.getElementById('btn-save-prayers');
  const btnSyncPrayers = document.getElementById('btn-sync-prayers');
  const prayerPreAlert = document.getElementById('prayer-pre-alert');
  const btnAddReminder = document.getElementById('btn-add-reminder');
  const newRemTitle = document.getElementById('new-rem-title');
  const newRemTime = document.getElementById('new-rem-time');

  let activeRemindersData = null;

  function switchPopupTab(tabName) {
    activePopupTab = tabName || 'calendar';
    const tabMap = {
      calendar: { btn: tabBtnCalendar, content: tabContentCalendar },
      alarms: { btn: tabBtnAlarms, content: tabContentAlarms },
      timer: { btn: tabBtnTimer, content: tabContentTimer },
      reminders: { btn: tabBtnReminders, content: tabContentReminders }
    };
    Object.keys(tabMap).forEach(key => {
      const entry = tabMap[key];
      const isAct = key === activePopupTab;
      if (entry.btn) entry.btn.classList.toggle('active', isAct);
      if (entry.content) entry.content.classList.toggle('active', isAct);
    });

    if (btnToggleCalendar) btnToggleCalendar.classList.toggle('active', activePopupTab === 'calendar');
    if (btnToggleTimeAlarm) btnToggleTimeAlarm.classList.toggle('active', activePopupTab !== 'calendar');

    if (activePopupTab === 'alarms' || activePopupTab === 'reminders') {
      loadAndRenderReminders();
    }
  }

  if (tabBtnCalendar) tabBtnCalendar.addEventListener('click', e => { e.stopPropagation(); switchPopupTab('calendar'); });
  if (tabBtnAlarms) tabBtnAlarms.addEventListener('click', e => { e.stopPropagation(); switchPopupTab('alarms'); });
  if (tabBtnTimer) tabBtnTimer.addEventListener('click', e => { e.stopPropagation(); switchPopupTab('timer'); });
  if (tabBtnReminders) tabBtnReminders.addEventListener('click', e => { e.stopPropagation(); switchPopupTab('reminders'); });

  async function loadAndRenderReminders() {
    try {
      const resp = await fetch('/api/reminders');
      if (!resp.ok) return;
      const data = await resp.json();
      activeRemindersData = data;
      renderAlarms(data.alarms || []);
      renderPrayerTimes(data.prayer_times || {}, data.settings || {});
      renderCustomReminders(data.custom_reminders || []);
      renderCalendar(calViewYear, calViewMonth);
    } catch (err) {
      console.warn('[HUD] Failed loading reminders:', err);
    }
  }

  const PRAYER_ICONS = {
    fajr: '🌅',
    dhuhr: '☀️',
    asr: '🌤️',
    maghrib: '🌇',
    isha: '🌙'
  };

  function renderAlarms(alarmsList) {
    if (!alarmsListEl) return;
    alarmsListEl.innerHTML = '';

    if (!alarmsList || alarmsList.length === 0) {
      alarmsListEl.innerHTML = '<div style="font-size:10px; color:var(--text-muted); text-align:center; padding:6px 0;">No alarms configured</div>';
      return;
    }

    alarmsList.forEach(alarm => {
      const item = document.createElement('div');
      item.className = `alarm-item${alarm.enabled === false ? ' disabled' : ''}`;
      item.innerHTML = `
        <div class="alarm-item-main">
          <span class="alarm-item-title" title="${escapeHtml(alarm.title || 'Alarm')}">⏰ ${escapeHtml(alarm.title || 'Alarm')}</span>
          <div class="alarm-item-meta">
            <span class="alarm-item-time">${escapeHtml(alarm.time || '07:00')}</span>
            <span class="alarm-repeat-badge">${escapeHtml(alarm.repeat || 'daily')}</span>
          </div>
        </div>
        <div class="alarm-item-controls">
          <input type="checkbox" class="prayer-toggle alarm-toggle" ${alarm.enabled !== false ? 'checked' : ''} title="Enable/Disable Alarm">
          <button class="btn-del-reminder" title="Delete alarm" type="button">✕</button>
        </div>
      `;
      const tog = item.querySelector('.alarm-toggle');
      if (tog) {
        tog.addEventListener('change', async function (e) {
          e.stopPropagation();
          await toggleAlarmEnabled(alarm.id, tog.checked);
        });
      }
      const delBtn = item.querySelector('.btn-del-reminder');
      if (delBtn) {
        delBtn.addEventListener('click', async function (e) {
          e.stopPropagation();
          await deleteAlarmItem(alarm.id);
        });
      }
      alarmsListEl.appendChild(item);
    });
  }

  async function addAlarmItem() {
    if (!newAlarmTime) return;
    const title = (newAlarmTitle && newAlarmTitle.value.trim()) || 'Alarm';
    const time = newAlarmTime.value;
    const repeat = (newAlarmRepeat && newAlarmRepeat.value) || 'daily';
    if (!time) return;

    try {
      const curList = (activeRemindersData && Array.isArray(activeRemindersData.alarms))
        ? [...activeRemindersData.alarms]
        : [];
      curList.push({
        id: `alarm_${Date.now()}`,
        title: title,
        time: time,
        repeat: repeat,
        enabled: true,
        snooze_until: null,
        last_fired_date: null
      });
      const resp = await fetch('/api/reminders/save', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ alarms: curList })
      });
      if (resp.ok) {
        const res = await resp.json();
        activeRemindersData = (res && res.data) ? res.data : { ...(activeRemindersData || {}), alarms: curList };
        renderAlarms(activeRemindersData.alarms || curList);
        if (newAlarmTitle) newAlarmTitle.value = '';
        logActivity('System', 'Alarm Set', `${title} at ${time} (${repeat})`);
      }
    } catch (err) {
      console.warn('[HUD] Failed adding alarm:', err);
    }
  }

  async function toggleAlarmEnabled(alarmId, isEnabled) {
    if (!activeRemindersData || !Array.isArray(activeRemindersData.alarms)) return;
    const updated = activeRemindersData.alarms.map(a =>
      a.id === alarmId ? { ...a, enabled: isEnabled, snooze_until: isEnabled ? a.snooze_until : null } : a
    );
    try {
      const resp = await fetch('/api/reminders/save', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ alarms: updated })
      });
      if (resp.ok) {
        const res = await resp.json();
        activeRemindersData = (res && res.data) ? res.data : { ...activeRemindersData, alarms: updated };
        renderAlarms(activeRemindersData.alarms || updated);
      }
    } catch (err) {
      console.warn('[HUD] Failed toggling alarm:', err);
    }
  }

  async function deleteAlarmItem(alarmId) {
    if (!activeRemindersData || !Array.isArray(activeRemindersData.alarms)) return;
    const updated = activeRemindersData.alarms.filter(a => a.id !== alarmId);
    try {
      const resp = await fetch('/api/reminders/save', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ alarms: updated })
      });
      if (resp.ok) {
        const res = await resp.json();
        activeRemindersData = (res && res.data) ? res.data : { ...activeRemindersData, alarms: updated };
        renderAlarms(activeRemindersData.alarms || updated);
      }
    } catch (err) {
      console.warn('[HUD] Failed deleting alarm:', err);
    }
  }

  if (btnAddAlarm) {
    btnAddAlarm.addEventListener('click', function (e) {
      e.stopPropagation();
      addAlarmItem();
    });
  }

  function renderPrayerTimes(prayers, settingsObj) {
    if (prayerPreAlert && settingsObj && settingsObj.pre_prayer_minutes !== undefined) {
      prayerPreAlert.value = String(settingsObj.pre_prayer_minutes);
    }
    if (!prayerTimesList) return;
    prayerTimesList.innerHTML = '';

    const order = ['fajr', 'dhuhr', 'asr', 'maghrib', 'isha'];
    order.forEach(key => {
      const p = prayers[key] || { name: key.toUpperCase(), time: '12:00', enabled: true };
      const icon = PRAYER_ICONS[key] || '🕌';

      const row = document.createElement('div');
      row.className = 'prayer-row';
      row.innerHTML = `
        <div class="prayer-info">
          <span class="prayer-icon">${icon}</span>
          <span class="prayer-name">${escapeHtml(p.name || key.toUpperCase())}</span>
        </div>
        <div class="prayer-controls">
          <input type="time" class="prayer-time-input" data-prayer="${key}" value="${p.time || '12:00'}">
          <input type="checkbox" class="prayer-toggle" data-prayer="${key}" ${p.enabled !== false ? 'checked' : ''} title="Toggle reminder">
        </div>
      `;
      prayerTimesList.appendChild(row);
    });
  }

  function renderCustomReminders(customList) {
    if (!customRemindersList) return;
    customRemindersList.innerHTML = '';

    if (!customList || customList.length === 0) {
      customRemindersList.innerHTML = '<div style="font-size:10px; color:var(--text-muted); text-align:center; padding:6px 0;">No active custom events</div>';
      return;
    }

    customList.forEach(rem => {
      const item = document.createElement('div');
      item.className = 'custom-rem-item';
      item.innerHTML = `
        <span class="custom-rem-text" title="${escapeHtml(rem.title)}">${escapeHtml(rem.title)}</span>
        <span class="custom-rem-time">${escapeHtml(rem.time)}</span>
        <button class="btn-del-reminder" title="Remove reminder" type="button">✕</button>
      `;
      const btnDel = item.querySelector('.btn-del-reminder');
      if (btnDel) {
        btnDel.addEventListener('click', async function (e) {
          e.stopPropagation();
          await deleteReminderItem(rem.id);
        });
      }
      customRemindersList.appendChild(item);
    });
  }

  async function savePrayerSchedule() {
    if (!prayerTimesList) return;
    const inputs = prayerTimesList.querySelectorAll('.prayer-time-input');
    const toggles = prayerTimesList.querySelectorAll('.prayer-toggle');

    const updatedPrayers = (activeRemindersData && activeRemindersData.prayer_times) ? { ...activeRemindersData.prayer_times } : {};
    const updatedSettings = (activeRemindersData && activeRemindersData.settings) ? { ...activeRemindersData.settings } : {};
    if (prayerPreAlert) {
      updatedSettings.pre_prayer_minutes = parseInt(prayerPreAlert.value || '0', 10) || 0;
    }

    inputs.forEach(inp => {
      const pKey = inp.getAttribute('data-prayer');
      if (pKey && updatedPrayers[pKey]) {
        updatedPrayers[pKey].time = inp.value;
      }
    });

    toggles.forEach(tog => {
      const pKey = tog.getAttribute('data-prayer');
      if (pKey && updatedPrayers[pKey]) {
        updatedPrayers[pKey].enabled = tog.checked;
      }
    });

    try {
      if (btnSavePrayers) {
        btnSavePrayers.textContent = 'SAVING...';
        btnSavePrayers.disabled = true;
      }
      const resp = await fetch('/api/reminders/save', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ prayer_times: updatedPrayers, settings: updatedSettings })
      });
      if (resp.ok) {
        const res = await resp.json();
        if (res && res.data) {
          activeRemindersData = res.data;
        }
        if (btnSavePrayers) {
          btnSavePrayers.textContent = '✅ SAVED SUCCESSFULLY';
          btnSavePrayers.style.background = 'rgba(0, 255, 136, 0.25)';
          btnSavePrayers.style.borderColor = '#00ff88';
        }
        logActivity('System', 'Prayer Times', 'Updated prayer schedule');
        setTimeout(() => {
          if (btnSavePrayers) {
            btnSavePrayers.textContent = '💾 SAVE PRAYER SCHEDULE';
            btnSavePrayers.style.background = '';
            btnSavePrayers.style.borderColor = '';
            btnSavePrayers.disabled = false;
          }
        }, 2000);
      }
    } catch (err) {
      console.warn('[HUD] Failed saving prayer times:', err);
      if (btnSavePrayers) {
        btnSavePrayers.textContent = 'ERROR SAVING';
        btnSavePrayers.disabled = false;
      }
    }
  }

  if (btnSavePrayers) {
    btnSavePrayers.addEventListener('click', function (e) {
      e.stopPropagation();
      savePrayerSchedule();
    });
  }

  if (btnSyncPrayers) {
    btnSyncPrayers.addEventListener('click', async function (e) {
      e.stopPropagation();
      btnSyncPrayers.disabled = true;
      btnSyncPrayers.textContent = '⏳ SYNCING...';
      try {
        const resp = await fetch('/api/reminders/sync-prayers', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ city: 'Coimbatore', country: 'India' })
        });
        const res = await resp.json();
        if (res && res.status === 'success' && res.data) {
          activeRemindersData = res.data;
          renderPrayerTimes(res.data.prayer_times || {}, res.data.settings || {});
          btnSyncPrayers.textContent = '✅ SYNCED';
          logActivity('System', 'Prayer Sync', res.message || 'Coimbatore prayer times updated');
        } else {
          btnSyncPrayers.textContent = '⚠️ FAILED';
        }
      } catch (err) {
        btnSyncPrayers.textContent = '⚠️ ERROR';
      } finally {
        setTimeout(() => {
          btnSyncPrayers.textContent = '🔄 AUTO-SYNC';
          btnSyncPrayers.disabled = false;
        }, 2200);
      }
    });
  }

  // =========================================================================
  // COUNTDOWN TIMER, POMODORO, STOPWATCH & LOOPING ALARM RINGTONE OVERLAY
  // =========================================================================
  const popupTimerDisplay = document.getElementById('popup-timer-display');
  const popupTimerLabel = document.getElementById('popup-timer-label');
  const customTimerMins = document.getElementById('custom-timer-mins');
  const customTimerSecs = document.getElementById('custom-timer-secs');
  const customTimerLabel = document.getElementById('custom-timer-label');
  const btnStartCustomTimer = document.getElementById('btn-start-custom-timer');
  const btnTimerPause = document.getElementById('btn-timer-pause');
  const btnTimerReset = document.getElementById('btn-timer-reset');
  const timerPresetBtns = document.querySelectorAll('.timer-preset-btn');

  let timerRemainingSeconds = 0;
  let timerPaused = false;
  let timerLabel = 'READY';
  let timerIntervalId = null;

  function formatCountdown(secs) {
    const s = Math.max(0, Math.floor(secs));
    const h = Math.floor(s / 3600);
    const m = Math.floor((s % 3600) / 60);
    const rem = s % 60;
    if (h > 0) {
      return `${String(h).padStart(2, '0')}:${String(m).padStart(2, '0')}:${String(rem).padStart(2, '0')}`;
    }
    return `${String(m).padStart(2, '0')}:${String(rem).padStart(2, '0')}`;
  }

  function updateTimerUI() {
    const formatted = formatCountdown(timerRemainingSeconds);
    if (popupTimerDisplay) popupTimerDisplay.textContent = formatted;
    if (popupTimerLabel) popupTimerLabel.textContent = timerRemainingSeconds > 0 ? timerLabel : 'READY';
    if (btnTimerPause) {
      btnTimerPause.disabled = timerRemainingSeconds <= 0;
      btnTimerPause.textContent = timerPaused ? '▶ RESUME' : '⏸ PAUSE';
    }
    if (hudTimerBadge) {
      if (timerRemainingSeconds > 0) {
        hudTimerBadge.style.display = 'inline-block';
        hudTimerBadge.textContent = `⏳ ${formatted}`;
      } else {
        hudTimerBadge.style.display = 'none';
      }
    }
  }

  function startCountdownTimer(seconds, label) {
    const total = Math.max(1, parseInt(seconds || 60, 10));
    timerRemainingSeconds = total;
    timerLabel = (label || 'Timer').trim();
    timerPaused = false;
    if (timerIntervalId) clearInterval(timerIntervalId);
    updateTimerUI();

    timerIntervalId = setInterval(function () {
      if (timerPaused) return;
      timerRemainingSeconds--;
      if (timerRemainingSeconds <= 0) {
        timerRemainingSeconds = 0;
        clearInterval(timerIntervalId);
        timerIntervalId = null;
        const doneLabel = timerLabel;
        timerLabel = 'COMPLETED';
        updateTimerUI();
        logActivity('System', 'Timer Complete', `${doneLabel} finished!`);
        showAlarmRingBanner({
          id: `timer_${Date.now()}`,
          category: 'timer',
          title: `⏳ ${doneLabel} Complete`,
          message: `Sir, your '${doneLabel}' countdown has finished.`,
          icon: '⏳',
          ring: true
        });
        if (typeof speakAloud === 'function') {
          speakAloud(`Sir, your ${doneLabel} timer is complete.`);
        }
      } else {
        updateTimerUI();
      }
    }, 1000);
  }

  timerPresetBtns.forEach(btn => {
    btn.addEventListener('click', function (e) {
      e.stopPropagation();
      const mins = parseInt(btn.getAttribute('data-mins') || '5', 10);
      const lbl = btn.getAttribute('data-label') || `${mins}m Timer`;
      startCountdownTimer(mins * 60, lbl);
    });
  });

  if (btnStartCustomTimer) {
    btnStartCustomTimer.addEventListener('click', function (e) {
      e.stopPropagation();
      const m = Math.max(0, parseInt((customTimerMins && customTimerMins.value) || '0', 10));
      const s = Math.max(0, parseInt((customTimerSecs && customTimerSecs.value) || '0', 10));
      const total = m * 60 + s;
      if (total <= 0) return;
      const lbl = (customTimerLabel && customTimerLabel.value.trim()) || `${m}m ${s}s Timer`;
      startCountdownTimer(total, lbl);
    });
  }

  if (btnTimerPause) {
    btnTimerPause.addEventListener('click', function (e) {
      e.stopPropagation();
      if (timerRemainingSeconds <= 0) return;
      timerPaused = !timerPaused;
      updateTimerUI();
    });
  }

  if (btnTimerReset) {
    btnTimerReset.addEventListener('click', function (e) {
      e.stopPropagation();
      if (timerIntervalId) {
        clearInterval(timerIntervalId);
        timerIntervalId = null;
      }
      timerRemainingSeconds = 0;
      timerPaused = false;
      timerLabel = 'READY';
      updateTimerUI();
    });
  }

  // Tactical Stopwatch
  const popupSwDisplay = document.getElementById('popup-stopwatch-display');
  const btnSwToggle = document.getElementById('btn-sw-toggle');
  const btnSwLap = document.getElementById('btn-sw-lap');
  const btnSwReset = document.getElementById('btn-sw-reset');
  const swLapsContainer = document.getElementById('stopwatch-laps');
  let swRunning = false;
  let swElapsedMs = 0;
  let swLastStartTs = 0;
  let swIntervalId = null;
  let swLapCount = 0;

  function formatStopwatch(ms) {
    const tenths = Math.floor((ms % 1000) / 100);
    const totalSec = Math.floor(ms / 1000);
    const m = Math.floor(totalSec / 60);
    const s = totalSec % 60;
    return `${String(m).padStart(2, '0')}:${String(s).padStart(2, '0')}.${tenths}`;
  }

  function updateStopwatchDisplay() {
    const curMs = swRunning ? swElapsedMs + (Date.now() - swLastStartTs) : swElapsedMs;
    if (popupSwDisplay) popupSwDisplay.textContent = formatStopwatch(curMs);
  }

  if (btnSwToggle) {
    btnSwToggle.addEventListener('click', function (e) {
      e.stopPropagation();
      if (!swRunning) {
        swRunning = true;
        swLastStartTs = Date.now();
        btnSwToggle.textContent = '⏸ PAUSE';
        if (btnSwLap) btnSwLap.disabled = false;
        swIntervalId = setInterval(updateStopwatchDisplay, 100);
      } else {
        swElapsedMs += Date.now() - swLastStartTs;
        swRunning = false;
        btnSwToggle.textContent = '▶ START';
        if (swIntervalId) { clearInterval(swIntervalId); swIntervalId = null; }
        updateStopwatchDisplay();
      }
    });
  }

  if (btnSwLap) {
    btnSwLap.addEventListener('click', function (e) {
      e.stopPropagation();
      if (!swLapsContainer) return;
      const curMs = swRunning ? swElapsedMs + (Date.now() - swLastStartTs) : swElapsedMs;
      swLapCount++;
      const row = document.createElement('div');
      row.className = 'stopwatch-lap-row';
      row.innerHTML = `<span>Lap #${swLapCount}</span><span>${formatStopwatch(curMs)}</span>`;
      swLapsContainer.prepend(row);
    });
  }

  if (btnSwReset) {
    btnSwReset.addEventListener('click', function (e) {
      e.stopPropagation();
      swRunning = false;
      swElapsedMs = 0;
      swLapCount = 0;
      if (swIntervalId) { clearInterval(swIntervalId); swIntervalId = null; }
      if (btnSwToggle) btnSwToggle.textContent = '▶ START';
      if (btnSwLap) btnSwLap.disabled = true;
      if (swLapsContainer) swLapsContainer.innerHTML = '';
      updateStopwatchDisplay();
    });
  }

  // Looping Web Audio Sci-Fi Alarm Ringtone & Floating Alert Banner
  const alarmRingOverlay = document.getElementById('alarm-ring-overlay');
  const alarmRingIcon = document.getElementById('alarm-ring-icon');
  const alarmRingTitle = document.getElementById('alarm-ring-title');
  const alarmRingMsg = document.getElementById('alarm-ring-msg');
  const btnAlarmRingStop = document.getElementById('btn-alarm-ring-stop');
  const btnAlarmRingSnooze5 = document.getElementById('btn-alarm-ring-snooze5');
  const btnAlarmRingSnooze10 = document.getElementById('btn-alarm-ring-snooze10');

  let alarmRingInterval = null;
  let alarmAutoStopTimeout = null;
  let activeRingingReminder = null;

  function playAlarmChimePulse() {
    try {
      const Ctx = window.AudioContext || window.webkitAudioContext;
      if (!Ctx) return;
      if (!audioCtx) audioCtx = new Ctx();
      if (audioCtx.state === 'suspended') audioCtx.resume().catch(() => {});

      const now = audioCtx.currentTime;
      [880, 1174.66, 1318.51].forEach((freq, idx) => {
        const osc = audioCtx.createOscillator();
        const gain = audioCtx.createGain();
        osc.type = 'sine';
        osc.frequency.setValueAtTime(freq, now + idx * 0.14);
        gain.gain.setValueAtTime(0.001, now + idx * 0.14);
        gain.gain.exponentialRampToValueAtTime(0.16, now + idx * 0.14 + 0.03);
        gain.gain.exponentialRampToValueAtTime(0.001, now + idx * 0.14 + 0.24);
        osc.connect(gain);
        gain.connect(audioCtx.destination);
        osc.start(now + idx * 0.14);
        osc.stop(now + idx * 0.14 + 0.26);
      });
    } catch (e) {}
  }

  function startAlarmRingtone() {
    stopAlarmRingtone();
    playAlarmChimePulse();
    alarmRingInterval = setInterval(playAlarmChimePulse, 1800);
    alarmAutoStopTimeout = setTimeout(stopAlarmRingtone, 45000);
  }

  function stopAlarmRingtone() {
    if (alarmRingInterval) {
      clearInterval(alarmRingInterval);
      alarmRingInterval = null;
    }
    if (alarmAutoStopTimeout) {
      clearTimeout(alarmAutoStopTimeout);
      alarmAutoStopTimeout = null;
    }
  }

  function showAlarmRingBanner(reminder) {
    if (!reminder) return;
    activeRingingReminder = reminder;
    if (alarmRingIcon) alarmRingIcon.textContent = reminder.icon || '⏰';
    if (alarmRingTitle) alarmRingTitle.textContent = reminder.title || 'ALARM TRIGGERED';
    if (alarmRingMsg) alarmRingMsg.textContent = reminder.message || 'Scheduled alert reached, Sir.';
    if (alarmRingOverlay) alarmRingOverlay.style.display = 'flex';
    if (btnAlarmRingSnooze5) btnAlarmRingSnooze5.style.display = reminder.category === 'timer' ? 'none' : '';
    if (btnAlarmRingSnooze10) btnAlarmRingSnooze10.style.display = reminder.category === 'timer' ? 'none' : '';
    if (reminder.ring !== false) {
      startAlarmRingtone();
    }
  }

  function hideAlarmRingBanner(reminderId) {
    if (reminderId && activeRingingReminder && activeRingingReminder.id && activeRingingReminder.id !== reminderId) {
      return;
    }
    stopAlarmRingtone();
    activeRingingReminder = null;
    if (alarmRingOverlay) alarmRingOverlay.style.display = 'none';
  }

  function handleOverlayAlarmButton(action, snoozeMins) {
    const rem = activeRingingReminder;
    const remId = (rem && rem.id) || 'latest';
    const isTimer = rem && rem.category === 'timer';
    hideAlarmRingBanner();
    if (!isTimer) {
      const payload = { type: 'reminder_action', id: remId, action: action };
      if (snoozeMins) payload.snooze_minutes = snoozeMins;
      if (!sendWebSocket(payload)) {
        fetch('/api/reminders/action', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ id: remId, action: action, snooze_minutes: snoozeMins || null })
        }).catch(() => {});
      }
    }
  }

  if (btnAlarmRingStop) btnAlarmRingStop.addEventListener('click', () => handleOverlayAlarmButton('accept'));
  if (btnAlarmRingSnooze5) btnAlarmRingSnooze5.addEventListener('click', () => handleOverlayAlarmButton('deny', 5));
  if (btnAlarmRingSnooze10) btnAlarmRingSnooze10.addEventListener('click', () => handleOverlayAlarmButton('deny', 10));

  async function addCustomReminderEvent() {
    if (!newRemTitle || !newRemTime) return;
    const title = newRemTitle.value.trim();
    const time = newRemTime.value;
    if (!title || !time) return;

    try {
      const curList = (activeRemindersData && activeRemindersData.custom_reminders) ? [...activeRemindersData.custom_reminders] : [];
      const newRem = {
        id: `rem_${Date.now()}`,
        title: title,
        time: time,
        enabled: true,
        days: ['daily']
      };
      curList.push(newRem);

      const resp = await fetch('/api/reminders/save', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ custom_reminders: curList })
      });
      if (resp.ok) {
        const res = await resp.json();
        if (res && res.data) {
          activeRemindersData = res.data;
        } else if (activeRemindersData) {
          activeRemindersData.custom_reminders = curList;
        }
        renderCustomReminders((activeRemindersData && activeRemindersData.custom_reminders) || curList);
        newRemTitle.value = '';
        logActivity('System', 'New Reminder', `${title} at ${time}`);
      }
    } catch (err) {
      console.warn('[HUD] Failed adding reminder:', err);
    }
  }

  if (btnAddReminder) {
    btnAddReminder.addEventListener('click', function (e) {
      e.stopPropagation();
      addCustomReminderEvent();
    });
  }

  async function deleteReminderItem(remId) {
    if (!activeRemindersData || !activeRemindersData.custom_reminders) return;
    const updated = activeRemindersData.custom_reminders.filter(r => r.id !== remId);
    try {
      const resp = await fetch('/api/reminders/save', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ custom_reminders: updated })
      });
      if (resp.ok) {
        const res = await resp.json();
        if (res && res.data) {
          activeRemindersData = res.data;
        } else if (activeRemindersData) {
          activeRemindersData.custom_reminders = updated;
        }
        renderCustomReminders((activeRemindersData && activeRemindersData.custom_reminders) || updated);
      }
    } catch (err) {
      console.warn('[HUD] Failed deleting reminder:', err);
    }
  }

  // Close calendar when clicking outside or pressing Escape
  document.addEventListener('click', function (e) {
    if (hudCalendarPopup && hudCalendarPopup.style.display !== 'none') {
      const clickedCalBtn = btnToggleCalendar && btnToggleCalendar.contains(e.target);
      const clickedTimeBtn = btnToggleTimeAlarm && btnToggleTimeAlarm.contains(e.target);
      if (!hudCalendarPopup.contains(e.target) && !clickedCalBtn && !clickedTimeBtn) {
        toggleCalendar(false);
      }
    }
  });

  window.addEventListener('keydown', function (e) {
    if (e.key === 'Escape' && hudCalendarPopup && hudCalendarPopup.style.display !== 'none') {
      toggleCalendar(false);
    }
  });

  window.addEventListener('resize', function () {
    if (hudCalendarPopup && hudCalendarPopup.style.display !== 'none') {
      positionCalendarPopup();
    }
  });

  // Wire Top Nav History Controls (+50 and -50)
  const btnLoadHistory = document.getElementById('btn-load-history');
  if (btnLoadHistory) {
    btnLoadHistory.addEventListener('click', function (e) {
      e.preventDefault();
      displayLoadedHistory();
    });
  }
  const btnCollapseHistory = document.getElementById('btn-collapse-history');
  if (btnCollapseHistory) {
    btnCollapseHistory.addEventListener('click', function (e) {
      e.preventDefault();
      collapseHistoryBatch();
    });
  }

  // Wire Voice Language & Auto-Send Safeguard Chips
  const btnAutoSendChip = document.getElementById('btn-auto-send-chip');
  const autoSendLabel = document.getElementById('auto-send-label');

  if (btnVoiceLangChip) {
    syncVoiceLangUI(activeVoiceLang);
    btnVoiceLangChip.addEventListener('click', function (e) {
      e.preventDefault();
      if (activeVoiceLang === 'auto') {
        syncVoiceLangUI('en-IN');
        showVoiceToast('🌐 Recognition Language: English (India - EN-IN)', 'info');
      } else if (activeVoiceLang.startsWith('en')) {
        syncVoiceLangUI('ta-IN');
        showVoiceToast('🌐 Recognition Language: தமிழ் (Tamil - TA-IN)', 'info');
      } else {
        syncVoiceLangUI('auto');
        showVoiceToast('🌐 Recognition Language: AUTO (Tamil + English)', 'info');
      }
      logActivity('User', 'Voice Config', `Language set to ${activeVoiceLang}`);
    });
  }

  function updateAutoSendChipUI() {
    if (!btnAutoSendChip) return;
    if (isVoiceAutoSendEnabled) {
      btnAutoSendChip.classList.remove('chip-off');
      btnAutoSendChip.classList.add('chip-on');
      if (autoSendLabel) autoSendLabel.textContent = 'AUTO';
      btnAutoSendChip.title = 'Voice Auto-Transmit: AUTO (Sends automatically upon speech completion)';
    } else {
      btnAutoSendChip.classList.remove('chip-on');
      btnAutoSendChip.classList.add('chip-off');
      if (autoSendLabel) autoSendLabel.textContent = 'MANUAL';
      btnAutoSendChip.title = 'Voice Auto-Transmit: MANUAL (Dictates text to input bar • Click ➔ to send)';
    }
  }

  if (btnAutoSendChip) {
    updateAutoSendChipUI();
    btnAutoSendChip.addEventListener('click', function (e) {
      e.preventDefault();
      isVoiceAutoSendEnabled = !isVoiceAutoSendEnabled;
      localStorage.setItem('kiraht_voice_auto_send', isVoiceAutoSendEnabled ? 'true' : 'false');
      updateAutoSendChipUI();
      if (isVoiceAutoSendEnabled) {
        showVoiceToast('⚡ Voice Auto-Transmit: AUTO (Sends automatically upon speech completion)', 'warning');
      } else {
        showVoiceToast('🛡️ Voice Auto-Transmit: MANUAL (Loads text to input bar • Click ➔ to send)', 'info');
      }
    });
  }

  // =========================================================================
  // 6. RESIZE & COLLAPSE CONTROLLER FOR SIDEBARS & HALF-SCREEN
  // =========================================================================
  function initPanelResizersAndCollapsing() {
    const hudMain = document.getElementById('hud-main');
    const telemetryPanel = document.getElementById('telemetry-panel');
    const resizerLeft = document.getElementById('resizer-left');
    const btnCollapseTelemetry = document.getElementById('btn-collapse-telemetry');
    const toggleTelemetryBtn = document.getElementById('toggle-telemetry-btn');

    if (!hudMain) return;

    // Restore saved custom panel widths if any
    const savedTelemWidth = localStorage.getItem('kiraht_telemetry_width');
    if (savedTelemWidth) {
      hudMain.style.setProperty('--telemetry-width', savedTelemWidth + 'px');
    }

    // Toggle Telemetry Panel
    function toggleTelemetry(forceState) {
      if (!telemetryPanel) return;
      const isCurrentlyCollapsed = telemetryPanel.classList.contains('collapsed');
      const targetCollapsed = forceState !== undefined ? !forceState : !isCurrentlyCollapsed;

      if (!targetCollapsed) {
        telemetryPanel.classList.remove('collapsed');
        if (btnCollapseTelemetry) {
          btnCollapseTelemetry.textContent = '◀';
          btnCollapseTelemetry.title = 'Collapse Stats (Alt+T)';
        }
        if (toggleTelemetryBtn) toggleTelemetryBtn.classList.add('active');
        if (resizerLeft) resizerLeft.style.display = '';
      } else {
        telemetryPanel.classList.add('collapsed');
        if (btnCollapseTelemetry) {
          btnCollapseTelemetry.textContent = '▶';
          btnCollapseTelemetry.title = 'Expand Stats (Alt+T)';
        }
        if (toggleTelemetryBtn) toggleTelemetryBtn.classList.remove('active');
        if (resizerLeft) resizerLeft.style.display = 'none';
      }
    }

    if (btnCollapseTelemetry) {
      btnCollapseTelemetry.addEventListener('click', function (e) {
        e.stopPropagation();
        toggleTelemetry();
      });
    }
    if (toggleTelemetryBtn) {
      toggleTelemetryBtn.addEventListener('click', function (e) {
        e.stopPropagation();
        toggleTelemetry();
      });
    }

    // Shortcuts Modal Controls (F1 to toggle, Esc or click outside to hide)
    function showShortcutsModal() {
      if (shortcutsModal) shortcutsModal.style.display = 'flex';
    }

    function hideShortcutsModal() {
      if (shortcutsModal) shortcutsModal.style.display = 'none';
    }

    function toggleShortcutsModal() {
      if (!shortcutsModal) return;
      if (shortcutsModal.style.display === 'flex') {
        hideShortcutsModal();
      } else {
        showShortcutsModal();
      }
    }

    if (btnShortcutsModal) {
      btnShortcutsModal.addEventListener('click', toggleShortcutsModal);
    }
    if (btnCloseShortcuts) {
      btnCloseShortcuts.addEventListener('click', hideShortcutsModal);
    }
    if (shortcutsModal) {
      shortcutsModal.addEventListener('click', function (e) {
        if (e.target === shortcutsModal) {
          hideShortcutsModal();
        }
      });
    }

    // Comprehensive Keyboard Shortcuts: F1, F11, Esc, Ctrl+K, Ctrl+Shift+S, Ctrl+L, Alt+1..5, Alt+M, Alt+T, Alt+Q
    // Use capture phase so browser shortcuts (e.g. Ctrl+K omnibox search) never steal focus from KIRAHT HUD
    window.addEventListener('keydown', function (e) {
      // 1. F1: Toggle Shortcuts Modal
      if (e.key === 'F1') {
        e.preventDefault();
        toggleShortcutsModal();
        return;
      }

      // 1.1 F11: Toggle War Room Fullscreen Mode
      if (e.key === 'F11') {
        e.preventDefault();
        if (typeof toggleWarRoomFullscreen === 'function') {
          toggleWarRoomFullscreen();
        }
        return;
      }

      // 2. Esc: Close modal if open, exit war room, cancel speech/generation, or blur chat input
      if (e.key === 'Escape') {
        if (shortcutsModal && shortcutsModal.style.display === 'flex') {
          e.preventDefault();
          hideShortcutsModal();
          return;
        }
        if (document.body.classList.contains('war-room-active') || (hudMain && hudMain.classList.contains('war-room-fullscreen'))) {
          e.preventDefault();
          if (typeof toggleWarRoomFullscreen === 'function') {
            toggleWarRoomFullscreen();
          }
          return;
        }
        if (isGenerating || (window.speechSynthesis && window.speechSynthesis.speaking)) {
          e.preventDefault();
          triggerVoiceInterruption('Escape key');
          return;
        }
        if (chatInput && document.activeElement === chatInput) {
          chatInput.blur();
          return;
        }
      }

      // 3. Ctrl + K: Quick Focus Chat Input (opens chat panel/tab if hidden or in Voice Mode)
      if ((e.ctrlKey || e.metaKey) && !e.altKey && (e.key === 'k' || e.key === 'K' || e.code === 'KeyK')) {
        e.preventDefault();
        e.stopPropagation();
        if (shortcutsModal && shortcutsModal.style.display === 'flex') hideShortcutsModal();
        if (notesModal && notesModal.style.display !== 'none') notesModal.style.display = 'none';
        if (agModelPopover && agModelPopover.style.display !== 'none') agModelPopover.style.display = 'none';
        if (typeof currentHudMode !== 'undefined' && currentHudMode === 'voice' && typeof setHudMode === 'function') {
          setHudMode('chat', false);
        }
        const rp = document.getElementById('right-panel');
        if (rp && rp.classList.contains('collapsed')) {
          rp.classList.remove('collapsed');
        }
        const chatTabBtn = document.getElementById('tab-btn-chat');
        if (chatTabBtn && !chatTabBtn.classList.contains('active')) {
          chatTabBtn.click();
        }
        if (chatInput) {
          chatInput.focus();
          if (chatInput.value) chatInput.select();
        }
        return;
      }

      // 4. Ctrl + Shift + S: Instant Screenshot
      if (e.ctrlKey && e.shiftKey && (e.key === 's' || e.key === 'S')) {
        e.preventDefault();
        logActivity('User', 'Shortcut 📸', 'Instant Screenshot Capture');
        sendWebSocket({ type: 'quick_action', action: 'screenshot' });
        return;
      }

      // 5. Ctrl + L: Fresh Screen View (Safe: Never deletes chat_history.json)
      if (e.ctrlKey && (e.key === 'l' || e.key === 'L')) {
        e.preventDefault();
        if (confirm('Start fresh screen session, Sir? (chat_history.json stays completely safe)')) {
          logActivity('User', 'Fresh Screen', 'Clearing active viewport');
          handleChatCleared();
        }
        return;
      }

      // 6. Alt + 1 .. Alt + 6: Quick Action Tiles
      if (e.altKey && !e.ctrlKey && !e.shiftKey) {
        const quickMap = {
          '1': 'open_chrome',
          '2': 'open_brave',
          '3': 'open_antigravity',
          '4': 'open_vscode',
          '5': 'screenshot',
          '6': 'system_status',
        };
        if (quickMap[e.key]) {
          e.preventDefault();
          const act = quickMap[e.key];
          logActivity('User', 'Shortcut Tile', act.replace(/_/g, ' ').toUpperCase());
          sendWebSocket({ type: 'quick_action', action: act });
          return;
        }
      }

      // 7. Alt + M: Cycle Bottom Log Console Height (MIN / MID / MAX)
      if (e.altKey && (e.key === 'm' || e.key === 'M')) {
        e.preventDefault();
        const minBtn = document.getElementById('btn-log-min');
        const midBtn = document.getElementById('btn-log-mid');
        const maxBtn = document.getElementById('btn-log-max');
        if (midBtn && midBtn.classList.contains('active')) {
          if (maxBtn) maxBtn.click();
        } else if (maxBtn && maxBtn.classList.contains('active')) {
          if (minBtn) minBtn.click();
        } else {
          if (midBtn) midBtn.click();
        }
        return;
      }

      // 8. Alt + H (Load History), Alt + T (Telemetry), Alt + Q (Actions), Alt + V (Voice Mic), Alt + S (Voice Mode)
      if (e.altKey && (e.key === 'h' || e.key === 'H')) {
        e.preventDefault();
        displayLoadedHistory();
      } else if (e.altKey && (e.key === 't' || e.key === 'T')) {
        e.preventDefault();
        toggleTelemetry();
      } else if (e.altKey && (e.key === 'v' || e.key === 'V')) {
        e.preventDefault();
        toggleMicListening();
      } else if (e.altKey && (e.key === 's' || e.key === 'S')) {
        e.preventDefault();
        toggleVoiceMode();
      }
    }, true);

    // 1. Drag Resizer: Left (Telemetry)
    if (resizerLeft) {
      let isDraggingLeft = false;

      resizerLeft.addEventListener('mousedown', function (e) {
        isDraggingLeft = true;
        resizerLeft.classList.add('is-dragging');
        if (hudMain) hudMain.classList.add('is-resizing');
        if (telemetryPanel) telemetryPanel.style.transition = 'none';
        document.body.style.cursor = 'col-resize';
        document.body.style.userSelect = 'none';
        e.preventDefault();
      });

      resizerLeft.addEventListener('dblclick', function () {
        hudMain.style.setProperty('--telemetry-width', '215px');
        localStorage.removeItem('kiraht_telemetry_width');
      });

      window.addEventListener('mousemove', function (e) {
        if (!isDraggingLeft) return;
        const mainRect = hudMain.getBoundingClientRect();
        let newWidth = e.clientX - mainRect.left;
        newWidth = Math.max(160, Math.min(380, newWidth));
        hudMain.style.setProperty('--telemetry-width', newWidth + 'px');
      });

      window.addEventListener('mouseup', function () {
        if (isDraggingLeft) {
          isDraggingLeft = false;
          resizerLeft.classList.remove('is-dragging');
          if (hudMain) hudMain.classList.remove('is-resizing');
          if (telemetryPanel) telemetryPanel.style.transition = '';
          document.body.style.cursor = '';
          document.body.style.userSelect = '';
          const currentWidth = parseInt(getComputedStyle(hudMain).getPropertyValue('--telemetry-width'), 10);
          if (currentWidth) localStorage.setItem('kiraht_telemetry_width', currentWidth);
        }
      });
    }

    // 2. Drag Resizer: Right (Dedicated Chat Terminal Panel)
    const resizerRight = document.getElementById('resizer-right');
    const rightPanel = document.getElementById('right-panel');

    // Restore saved custom right panel width if any
    const savedChatWidth = localStorage.getItem('kiraht_chat_panel_width');
    if (savedChatWidth && hudMain) {
      hudMain.style.setProperty('--chat-panel-width', savedChatWidth + 'px');
    }

    if (resizerRight) {
      let isDraggingRight = false;

      resizerRight.addEventListener('mousedown', function (e) {
        isDraggingRight = true;
        resizerRight.classList.add('is-dragging');
        if (hudMain) hudMain.classList.add('is-resizing');
        if (rightPanel) rightPanel.style.transition = 'none';
        document.body.style.cursor = 'col-resize';
        document.body.style.userSelect = 'none';
        e.preventDefault();
      });

      resizerRight.addEventListener('dblclick', function () {
        hudMain.style.setProperty('--chat-panel-width', '440px');
        localStorage.removeItem('kiraht_chat_panel_width');
      });

      window.addEventListener('mousemove', function (e) {
        if (!isDraggingRight) return;
        const mainRect = hudMain.getBoundingClientRect();
        let newWidth = mainRect.right - e.clientX;
        newWidth = Math.max(320, Math.min(700, newWidth));
        hudMain.style.setProperty('--chat-panel-width', newWidth + 'px');
      });

      window.addEventListener('mouseup', function () {
        if (isDraggingRight) {
          isDraggingRight = false;
          resizerRight.classList.remove('is-dragging');
          if (hudMain) hudMain.classList.remove('is-resizing');
          if (rightPanel) rightPanel.style.transition = '';
          document.body.style.cursor = '';
          document.body.style.userSelect = '';
          const currentWidth = parseInt(getComputedStyle(hudMain).getPropertyValue('--chat-panel-width'), 10);
          if (currentWidth) localStorage.setItem('kiraht_chat_panel_width', currentWidth);
        }
      });
    }

    // Right Panel Terminal Tab Switcher (Chat Directives vs Tools & Activity Logs)
    const tabBtnChat = document.getElementById('tab-btn-chat');
    const tabBtnActivity = document.getElementById('tab-btn-activity');
    const paneChat = document.getElementById('pane-chat');
    const paneActivity = document.getElementById('pane-activity');
    const activityTabBadge = document.getElementById('activity-tab-badge');

    function switchTerminalTab(tab) {
      if (tab === 'chat') {
        if (tabBtnChat) tabBtnChat.classList.add('active');
        if (tabBtnActivity) tabBtnActivity.classList.remove('active');
        if (paneChat) paneChat.classList.add('active');
        if (paneActivity) paneActivity.classList.remove('active');
      } else if (tab === 'activity') {
        if (tabBtnActivity) tabBtnActivity.classList.add('active');
        if (tabBtnChat) tabBtnChat.classList.remove('active');
        if (paneActivity) paneActivity.classList.add('active');
        if (paneChat) paneChat.classList.remove('active');
        if (activityTabBadge) activityTabBadge.textContent = '0';
      }
    }

    if (tabBtnChat) tabBtnChat.addEventListener('click', function () { switchTerminalTab('chat'); });
    if (tabBtnActivity) tabBtnActivity.addEventListener('click', function () { switchTerminalTab('activity'); });

    // War Room True Fullscreen Mode Toggle (3D Arc Reactor Hero Expands 100%, headers/tabs hidden, voice active)
    const btnWarRoomFullscreen = document.getElementById('btn-war-room-fullscreen');
    const btnFullscreenToggle = document.getElementById('btn-fullscreen-toggle');

    function toggleWarRoomFullscreen() {
      const isFullscreen = document.body.classList.toggle('war-room-active');
      if (hudMain) hudMain.classList.toggle('war-room-fullscreen', isFullscreen);

      if (btnWarRoomFullscreen) {
        btnWarRoomFullscreen.classList.toggle('active', isFullscreen);
        btnWarRoomFullscreen.setAttribute('title', isFullscreen ? 'Exit Fullscreen (Esc / F11)' : 'Toggle Fullscreen 3D Core View (F11)');
        btnWarRoomFullscreen.innerHTML = isFullscreen ? '✕' : '⛶';
      }
      if (btnFullscreenToggle) {
        btnFullscreenToggle.classList.toggle('active', isFullscreen);
      }

      // Automatically engage Voice Mode when entering fullscreen: "voice active la irukanum"
      if (isFullscreen) {
        if (!isListening && typeof startMicListening === 'function') {
          startMicListening();
          showVoiceToast('🎙️ Fullscreen Engaged: Voice Mode Online', 'success');
        }
        try {
          if (!document.fullscreenElement && document.documentElement.requestFullscreen) {
            document.documentElement.requestFullscreen().catch(() => {});
          }
        } catch (e) {}
      } else {
        try {
          if (document.fullscreenElement && document.exitFullscreen) {
            document.exitFullscreen().catch(() => {});
          }
        } catch (e) {}
      }

      logActivity('System', 'War Room', isFullscreen ? 'Engaged 100% Fullscreen Holographic Reactor Stage (Voice Online)' : 'Restored Standard 3-Zone HUD');
    }

    if (btnWarRoomFullscreen) {
      btnWarRoomFullscreen.addEventListener('click', toggleWarRoomFullscreen);
    }
    if (btnFullscreenToggle) {
      btnFullscreenToggle.addEventListener('click', toggleWarRoomFullscreen);
    }

    // Sync state when native browser fullscreen is exited (e.g., via Esc)
    document.addEventListener('fullscreenchange', function () {
      if (!document.fullscreenElement && document.body.classList.contains('war-room-active')) {
        toggleWarRoomFullscreen();
      }
    });

    // Sound Effects (SFX) Audio Mute Toggle (Simple 🔊 / 🔇)
    const btnSfxToggle = document.getElementById('btn-sfx-toggle');
    const sfxIcon = document.getElementById('sfx-icon');

    function updateSfxButtonState() {
      if (sfxIcon) {
        sfxIcon.textContent = isSfxEnabled ? '🔊' : '🔇';
      }
      if (btnSfxToggle) {
        btnSfxToggle.classList.toggle('sfx-muted', !isSfxEnabled);
        btnSfxToggle.title = isSfxEnabled ? 'Audio Sound Effects: Enabled (Click to Mute 🔇)' : 'Audio Sound Effects: Muted (Click to Enable 🔊)';
      }
    }

    if (btnSfxToggle) {
      updateSfxButtonState();
      btnSfxToggle.addEventListener('click', function (e) {
        e.preventDefault();
        isSfxEnabled = !isSfxEnabled;
        localStorage.setItem('kiraht_sfx_enabled', isSfxEnabled);
        updateSfxButtonState();
        showVoiceToast(isSfxEnabled ? '🔊 Audio SFX: Enabled' : '🔇 Audio SFX: Muted', 'info');
      });
    }

    // Arc Reactor Interactive Click-to-Voice
    if (reactorEpicenter) {
      reactorEpicenter.addEventListener('click', function (e) {
        e.stopPropagation();
        toggleMicListening();
      });
    }

    // 3. Drag Resizer: Bottom (Activity Telemetry Footer Console)
    const resizerBottom = document.getElementById('resizer-bottom');
    const hudContainer = document.querySelector('.hud-container');
    const btnLogClear = document.getElementById('btn-log-clear');
    const btnLogMin = document.getElementById('btn-log-min');
    const btnLogMid = document.getElementById('btn-log-mid');
    const btnLogMax = document.getElementById('btn-log-max');

    function updateFooterPresetButtons(height) {
      if (!btnLogMin || !btnLogMid || !btnLogMax) return;
      btnLogMin.classList.remove('active');
      btnLogMid.classList.remove('active');
      btnLogMax.classList.remove('active');
      if (height <= 85) {
        btnLogMin.classList.add('active');
      } else if (height <= 180) {
        btnLogMid.classList.add('active');
      } else {
        btnLogMax.classList.add('active');
      }
    }

    function setFooterHeight(heightPx, saveToStorage = true) {
      const clamped = Math.max(55, Math.min(420, heightPx));
      if (hudContainer) {
        hudContainer.style.setProperty('--footer-height', clamped + 'px');
      }
      if (saveToStorage) {
        localStorage.setItem('kiraht_footer_height', clamped);
      }
      updateFooterPresetButtons(clamped);
    }

    // Restore saved custom footer height if any
    const savedFooterHeight = localStorage.getItem('kiraht_footer_height');
    if (savedFooterHeight && hudContainer) {
      setFooterHeight(parseInt(savedFooterHeight, 10), false);
    } else {
      setFooterHeight(130, false);
    }

    if (btnLogClear) {
      btnLogClear.addEventListener('click', function () {
        if (activityLogStream) {
          activityLogStream.innerHTML = '';
          logActivity('System', 'Log Cleared', 'Console reset by user');
        }
      });
    }

    if (btnLogMin) {
      btnLogMin.addEventListener('click', function () {
        setFooterHeight(65);
      });
    }

    if (btnLogMid) {
      btnLogMid.addEventListener('click', function () {
        setFooterHeight(130);
      });
    }

    if (btnLogMax) {
      btnLogMax.addEventListener('click', function () {
        setFooterHeight(240);
      });
    }

    if (resizerBottom) {
      let isDraggingBottom = false;
      const hudFooter = document.querySelector('.hud-footer');

      resizerBottom.addEventListener('mousedown', function (e) {
        isDraggingBottom = true;
        resizerBottom.classList.add('is-dragging');
        if (hudFooter) hudFooter.classList.add('is-resizing');
        document.body.style.cursor = 'row-resize';
        document.body.style.userSelect = 'none';
        e.preventDefault();
      });

      resizerBottom.addEventListener('dblclick', function () {
        setFooterHeight(130);
        localStorage.removeItem('kiraht_footer_height');
      });

      window.addEventListener('mousemove', function (e) {
        if (!isDraggingBottom) return;
        const containerRect = hudContainer ? hudContainer.getBoundingClientRect() : document.body.getBoundingClientRect();
        const newHeight = containerRect.bottom - e.clientY;
        setFooterHeight(newHeight, false);
      });

      window.addEventListener('mouseup', function () {
        if (isDraggingBottom) {
          isDraggingBottom = false;
          resizerBottom.classList.remove('is-dragging');
          if (hudFooter) hudFooter.classList.remove('is-resizing');
          document.body.style.cursor = '';
          document.body.style.userSelect = '';
          const currentHeight = parseInt(getComputedStyle(hudContainer).getPropertyValue('--footer-height'), 10) || 130;
          localStorage.setItem('kiraht_footer_height', currentHeight);
          updateFooterPresetButtons(currentHeight);
        }
      });
    }
  }

  // =========================================================================
  // PHASE 1: PERSISTENT NOTES MODAL (US-007) & MODEL SWITCHER (US-009)
  // =========================================================================
  const btnNotesModal = document.getElementById('btn-notes-modal');
  const btnLaunchOrb = document.getElementById('btn-launch-orb');
  const welcomeChipNotes = document.getElementById('welcome-chip-notes');
  const notesModal = document.getElementById('notes-modal');
  const btnCloseNotes = document.getElementById('btn-close-notes');
  const noteTitleInput = document.getElementById('note-title-input');
  const noteContentInput = document.getElementById('note-content-input');
  const noteSearchInput = document.getElementById('note-search-input');
  const btnSaveNote = document.getElementById('btn-save-note');
  const notesModalList = document.getElementById('notes-modal-list');

  const notesPinCount = document.getElementById('notes-pin-count');
  let cachedNotes = [];
  const PIN_THEMES = ['pin-cyan', 'pin-purple', 'pin-amber', 'pin-emerald', 'pin-pink'];

  function renderNotesList(filterText) {
    if (!notesModalList) return;
    const kw = (filterText || '').trim().toLowerCase();
    const filtered = kw
      ? cachedNotes.filter(n =>
          (n.title || '').toLowerCase().includes(kw) ||
          (n.content || '').toLowerCase().includes(kw)
        )
      : cachedNotes;

    if (notesPinCount) {
      notesPinCount.textContent = `${cachedNotes.length} ${cachedNotes.length === 1 ? 'PIN' : 'PINS'}`;
    }

    notesModalList.innerHTML = '';
    if (!filtered.length) {
      notesModalList.innerHTML = '<div class="notes-empty-state">📌 No pinned notes yet. Add a quick note above to pin it to your board.</div>';
      return;
    }

    filtered.slice().reverse().forEach((note, idx) => {
      const card = document.createElement('div');
      const themeClass = PIN_THEMES[idx % PIN_THEMES.length];
      card.className = `note-card-item ${themeClass}`;
      const ts = (note.timestamp || '').slice(0, 16).replace('T', ' ');
      card.innerHTML = `
        <div class="note-card-head">
          <span class="note-card-title">📌 ${escapeHtml(note.title || 'Pinned Note')}</span>
          <button class="btn-del-reminder" title="Unpin note" type="button">✕</button>
        </div>
        <div class="note-card-content">${escapeHtml(note.content || '')}</div>
        <div class="note-card-foot">
          <span class="note-pin-badge">PINNED</span>
          <span class="note-card-time">${escapeHtml(ts)}</span>
        </div>
      `;
      const delBtn = card.querySelector('.btn-del-reminder');
      if (delBtn) {
        delBtn.addEventListener('click', async function () {
          try {
            const resp = await fetch(`/api/notes/${encodeURIComponent(note.id)}`, { method: 'DELETE' });
            const res = await resp.json();
            if (res && Array.isArray(res.notes)) {
              cachedNotes = res.notes;
              renderNotesList(noteSearchInput ? noteSearchInput.value : '');
            }
          } catch (e) {}
        });
      }
      notesModalList.appendChild(card);
    });
  }

  async function openNotesModal() {
    if (!notesModal) return;
    notesModal.style.display = 'flex';
    try {
      const resp = await fetch('/api/notes');
      const res = await resp.json();
      cachedNotes = (res && Array.isArray(res.notes)) ? res.notes : [];
      renderNotesList(noteSearchInput ? noteSearchInput.value : '');
    } catch (e) {}
  }

  if (btnNotesModal) btnNotesModal.addEventListener('click', openNotesModal);
  if (btnLaunchOrb) {
    btnLaunchOrb.addEventListener('click', async function () {
      try {
        await fetch('/api/orb/launch', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ expanded: true })
        });
        showVoiceToast('🛸 Floating Pill activated on desktop (Alt+Space)', 'info');
      } catch (e) {}
    });
  }
  if (welcomeChipNotes) welcomeChipNotes.addEventListener('click', openNotesModal);

  // AI Mind Space Memory Vault Modal
  const btnMindSpaceModal = document.getElementById('btn-mindspace-modal');
  const mindSpaceModal = document.getElementById('mindspace-modal');
  const btnCloseMindSpace = document.getElementById('btn-close-mindspace');
  const mindSpaceInput = document.getElementById('mindspace-input');
  const btnSaveMindSpace = document.getElementById('btn-save-mindspace');
  const mindSpaceList = document.getElementById('mindspace-modal-list');
  const mindSpaceCount = document.getElementById('mindspace-count');

  function renderMindSpace(facts, events) {
    if (!mindSpaceList) return;
    const all = [
      ...(Array.isArray(events) ? events : []).map(e => ({ ...e, kind: 'event' })),
      ...(Array.isArray(facts) ? facts : []).map(f => ({ ...f, kind: 'fact' })),
    ];
    if (mindSpaceCount) mindSpaceCount.textContent = `${all.length} ITEM${all.length === 1 ? '' : 'S'}`;
    if (!all.length) {
      mindSpaceList.innerHTML = '<div class="notes-empty-state">No saved facts or events yet. Add one above or say "remember that ..."</div>';
      return;
    }
    mindSpaceList.innerHTML = all.slice().reverse().map(item => `
      <div class="note-card" style="padding:10px 12px; display:flex; align-items:center; justify-content:space-between; gap:10px;">
        <div style="min-width:0; flex:1;">
          <div style="font-size:10px; color:${item.kind === 'event' ? '#fbbf24' : '#38bdf8'}; font-weight:700; margin-bottom:2px;">
            ${item.kind === 'event' ? '📅 EVENT' : '🧠 FACT'} ${item.saved_at ? '• ' + escapeHtml(item.saved_at) : ''}
          </div>
          <div style="font-size:12.5px; color:#f1f5f9; word-break:break-word;">${escapeHtml(item.text || '')}</div>
        </div>
        <button type="button" class="btn-note-delete" data-ms-id="${escapeHtml(item.id || '')}" title="Forget">🗑️</button>
      </div>
    `).join('');
    mindSpaceList.querySelectorAll('[data-ms-id]').forEach(btn => {
      btn.addEventListener('click', async () => {
        const id = btn.getAttribute('data-ms-id');
        if (!id) return;
        const r = await fetch(`/api/mindspace/${encodeURIComponent(id)}`, { method: 'DELETE' });
        const d = await r.json();
        renderMindSpace(d.facts, d.events);
        showVoiceToast('🧠 Forgot item from AI Mind Space', 'info');
      });
    });
  }

  async function openMindSpaceModal() {
    if (!mindSpaceModal) return;
    mindSpaceModal.style.display = 'flex';
    try {
      const r = await fetch('/api/mindspace');
      const d = await r.json();
      renderMindSpace(d.facts, d.events);
    } catch (e) {
      if (mindSpaceList) mindSpaceList.innerHTML = '<div class="notes-empty-state">Failed to load AI Mind Space.</div>';
    }
    if (mindSpaceInput) setTimeout(() => mindSpaceInput.focus(), 50);
  }

  async function saveMindSpaceEntry() {
    const txt = (mindSpaceInput && mindSpaceInput.value || '').trim();
    if (!txt) return;
    try {
      const r = await fetch('/api/mindspace', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ text: txt }),
      });
      const d = await r.json();
      if (mindSpaceInput) mindSpaceInput.value = '';
      renderMindSpace(d.facts, d.events);
      showVoiceToast('🧠 Saved to AI Mind Space', 'success');
    } catch (e) {
      showVoiceToast('⚠️ Could not save memory', 'error');
    }
  }

  if (btnMindSpaceModal) btnMindSpaceModal.addEventListener('click', openMindSpaceModal);
  if (btnCloseMindSpace) btnCloseMindSpace.addEventListener('click', () => { if (mindSpaceModal) mindSpaceModal.style.display = 'none'; });
  if (mindSpaceModal) {
    mindSpaceModal.addEventListener('click', e => { if (e.target === mindSpaceModal) mindSpaceModal.style.display = 'none'; });
    window.addEventListener('keydown', e => { if (e.key === 'Escape' && mindSpaceModal.style.display !== 'none') mindSpaceModal.style.display = 'none'; });
  }
  if (btnSaveMindSpace) btnSaveMindSpace.addEventListener('click', saveMindSpaceEntry);
  if (mindSpaceInput) mindSpaceInput.addEventListener('keydown', e => { if (e.key === 'Enter') saveMindSpaceEntry(); });

  // Dynamic Island Allowed Apps Picker Modal
  const btnIslandAppsModal = document.getElementById('btn-island-apps-modal');
  const islandAppsModal = document.getElementById('island-apps-modal');
  const btnCloseIslandApps = document.getElementById('btn-close-island-apps');
  const islandAppsGrid = document.getElementById('island-apps-grid');
  const btnSaveIslandApps = document.getElementById('btn-save-island-apps');
  const islandCustomAppInput = document.getElementById('island-custom-app-input');
  const btnAddCustomIslandApp = document.getElementById('btn-add-custom-island-app');
  const btnIslandSelectAll = document.getElementById('btn-island-select-all');
  const btnIslandClearAll = document.getElementById('btn-island-clear-all');
  const DEFAULT_ISLAND_APPS = ['whatsapp', 'instagram', 'telegram', 'discord', 'outlook', 'gmail', 'mail', 'messages', 'phone link', 'teams', 'slack'];
  let availableIslandApps = [...DEFAULT_ISLAND_APPS];
  let selectedIslandApps = new Set(DEFAULT_ISLAND_APPS);

  function renderIslandAppChips(available, active) {
    if (!islandAppsGrid) return;
    availableIslandApps = Array.from(new Set([...(available || DEFAULT_ISLAND_APPS).map(a => String(a).toLowerCase()), ...(active || []).map(a => String(a).toLowerCase())]));
    selectedIslandApps = new Set((active || []).map(a => String(a).toLowerCase()));
    islandAppsGrid.innerHTML = availableIslandApps.map(app => {
      const low = String(app).toLowerCase();
      const on = selectedIslandApps.has(low);
      return `<button type="button" class="hud-nav-toggle-btn" data-island-app="${escapeHtml(low)}" style="padding:6px 12px; cursor:pointer; border-color:${on ? '#22d3ee' : 'rgba(148,163,184,0.35)'}; background:${on ? 'rgba(34,211,238,0.22)' : 'rgba(15,23,42,0.75)'}; color:${on ? '#f0f9ff' : '#94a3b8'};">${on ? '☑ ' : '☐ '}${escapeHtml(app.toUpperCase())}</button>`;
    }).join('');
    islandAppsGrid.querySelectorAll('[data-island-app]').forEach(btn => {
      btn.addEventListener('click', () => {
        const key = btn.getAttribute('data-island-app');
        if (selectedIslandApps.has(key)) selectedIslandApps.delete(key);
        else selectedIslandApps.add(key);
        renderIslandAppChips(availableIslandApps, Array.from(selectedIslandApps));
      });
    });
  }

  async function openIslandAppsModal() {
    if (!islandAppsModal) return;
    islandAppsModal.style.display = 'flex';
    // Render defaults immediately so selection options are ALWAYS visible even if backend is stale
    renderIslandAppChips(DEFAULT_ISLAND_APPS, Array.from(selectedIslandApps));
    try {
      const r = await fetch('/api/island/apps');
      if (r.ok) {
        const d = await r.json();
        if (Array.isArray(d.available_apps) && d.available_apps.length) {
          renderIslandAppChips(d.available_apps, d.allowed_apps || d.available_apps);
        }
      }
    } catch (e) {}
  }

  if (btnAddCustomIslandApp && islandCustomAppInput) {
    const addCustom = () => {
      const val = islandCustomAppInput.value.trim().toLowerCase();
      if (!val) return;
      if (!availableIslandApps.includes(val)) availableIslandApps.push(val);
      selectedIslandApps.add(val);
      islandCustomAppInput.value = '';
      renderIslandAppChips(availableIslandApps, Array.from(selectedIslandApps));
    };
    btnAddCustomIslandApp.addEventListener('click', addCustom);
    islandCustomAppInput.addEventListener('keydown', e => { if (e.key === 'Enter') addCustom(); });
  }
  if (btnIslandSelectAll) btnIslandSelectAll.addEventListener('click', () => renderIslandAppChips(availableIslandApps, availableIslandApps));
  if (btnIslandClearAll) btnIslandClearAll.addEventListener('click', () => renderIslandAppChips(availableIslandApps, []));

  if (btnIslandAppsModal) btnIslandAppsModal.addEventListener('click', openIslandAppsModal);
  if (btnCloseIslandApps) btnCloseIslandApps.addEventListener('click', () => { if (islandAppsModal) islandAppsModal.style.display = 'none'; });
  if (islandAppsModal) {
    islandAppsModal.addEventListener('click', e => { if (e.target === islandAppsModal) islandAppsModal.style.display = 'none'; });
    window.addEventListener('keydown', e => { if (e.key === 'Escape' && islandAppsModal.style.display !== 'none') islandAppsModal.style.display = 'none'; });
  }
  if (btnSaveIslandApps) {
    btnSaveIslandApps.addEventListener('click', async () => {
      try {
        await fetch('/api/island/apps', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ allowed_apps: Array.from(selectedIslandApps) }),
        });
        if (islandAppsModal) islandAppsModal.style.display = 'none';
        showVoiceToast('🔔 Dynamic Island app filter saved!', 'success');
      } catch (e) {
        showVoiceToast('⚠️ Could not save app filter', 'error');
      }
    });
  }

  if (btnCloseNotes) btnCloseNotes.addEventListener('click', () => { if (notesModal) notesModal.style.display = 'none'; });
  if (notesModal) {
    notesModal.addEventListener('click', function (e) {
      if (e.target === notesModal) notesModal.style.display = 'none';
    });
    window.addEventListener('keydown', function (e) {
      if (e.key === 'Escape' && notesModal.style.display !== 'none') {
        notesModal.style.display = 'none';
      }
    });
  }
  if (noteSearchInput) {
    noteSearchInput.addEventListener('input', () => renderNotesList(noteSearchInput.value));
  }
  if (btnSaveNote) {
    btnSaveNote.addEventListener('click', async function () {
      const title = noteTitleInput ? noteTitleInput.value.trim() : '';
      const content = noteContentInput ? noteContentInput.value.trim() : '';
      if (!content && !title) return;
      btnSaveNote.disabled = true;
      try {
        const resp = await fetch('/api/notes', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ title: title, content: content || title })
        });
        const res = await resp.json();
        if (res && Array.isArray(res.notes)) {
          cachedNotes = res.notes;
          if (noteTitleInput) noteTitleInput.value = '';
          if (noteContentInput) noteContentInput.value = '';
          renderNotesList(noteSearchInput ? noteSearchInput.value : '');
          logActivity('System', 'Note Saved', title || content.slice(0, 40));
        }
      } finally {
        btnSaveNote.disabled = false;
      }
    });
  }

  function getModelMetaTag(modelName) {
    const low = (modelName || '').toLowerCase();
    if (low.includes('flash-lite') && low.includes('3.1')) return { provider: 'cloud', sub: 'Fastest Cloud Reasoning' };
    if (low.includes('flash-lite') && low.includes('3.5')) return { provider: 'cloud', sub: 'Next-Gen Flash Lite' };
    if (low.includes('flash-preview') || low.includes('pro')) return { provider: 'cloud', sub: 'High-Capability Cloud' };
    if (low.startsWith('gemini')) return { provider: 'cloud', sub: 'Google Gemini Cloud' };
    return { provider: 'local', sub: 'Local Offline Privacy (Ollama)' };
  }

  function syncAntigravitySwitcherUI(modelsData) {
    if (!modelsData) return;
    const eng = modelsData.engine || 'auto';
    const active = modelsData.active_model
      || (eng === 'ollama' ? (modelsData.ollama_model || 'qwen2.5:3b') : (modelsData.gemini_model || 'gemini-3.1-flash-lite'));

    if (coreModelName) {
      coreModelName.textContent = active;
      if (agModelTrigger) agModelTrigger.title = `Engine: ${eng.toUpperCase()} • Model: ${active} (Click to switch)`;
    }
    if (agEngineBadge) {
      agEngineBadge.textContent = eng === 'ollama' ? 'LOCAL' : (eng === 'gemini' ? 'CLOUD' : 'AUTO');
      agEngineBadge.className = `ag-engine-badge mode-${eng}`;
    }
    if (agEngineTabs) {
      agEngineTabs.querySelectorAll('.ag-eng-tab').forEach(btn => {
        btn.classList.toggle('active', btn.dataset.engine === eng);
      });
    }
    if (agModelList) {
      const cleanOllama = (modelsData.ollama_models || []).filter(m => m && !m.toLowerCase().startsWith('gemini'));
      const ollamaList = cleanOllama.length ? cleanOllama : ['qwen2.5:3b'];
      const geminiList = (modelsData.gemini_models && modelsData.gemini_models.length)
        ? modelsData.gemini_models
        : ['gemini-3.1-flash-lite', 'gemini-3.5-flash-lite', 'gemini-3-flash-preview'];

      const items = eng === 'ollama'
        ? ollamaList
        : eng === 'gemini'
          ? geminiList
          : [...new Set([...geminiList, ...ollamaList])];

      agModelList.innerHTML = '';
      items.forEach(m => {
        const meta = getModelMetaTag(m);
        const isSelected = m === active;
        const btn = document.createElement('button');
        btn.type = 'button';
        btn.className = `ag-model-item${isSelected ? ' selected' : ''}`;
        btn.innerHTML = `
          <div class="ag-model-item-main">
            <span class="ag-model-item-name">${escapeHtml(m)}</span>
            <span class="ag-model-item-sub">${meta.sub}</span>
          </div>
          <div class="ag-model-item-right">
            <span class="ag-provider-tag ${meta.provider}">${meta.provider === 'cloud' ? 'CLOUD' : 'LOCAL'}</span>
            ${isSelected ? '<span class="ag-check-mark">✓</span>' : ''}
          </div>
        `;
        btn.addEventListener('click', () => {
          const isGemini = m.toLowerCase().startsWith('gemini');
          const nextEng = isGemini ? (eng === 'ollama' ? 'gemini' : eng) : 'ollama';
          applyEngineSelection(nextEng, m);
          if (agModelPopover) agModelPopover.style.display = 'none';
          if (agModelTrigger) agModelTrigger.classList.remove('open');
        });
        agModelList.appendChild(btn);
      });
    }
  }

  async function refreshAvailableModels() {
    try {
      const resp = await fetch('/api/models');
      if (!resp.ok) return;
      const data = await resp.json();
      latestModelsCache = data;
      syncAntigravitySwitcherUI(data);
    } catch (e) {}
  }

  async function applyEngineSelection(engineVal, modelVal) {
    try {
      const resp = await fetch('/api/engine', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ engine: engineVal, model: modelVal || '' })
      });
      const res = await resp.json();
      if (res && res.data) {
        latestModelsCache = res.data;
        syncAntigravitySwitcherUI(res.data);
        if (headerEngineText) {
          const dispEng = res.data.engine === 'ollama' ? 'LOCAL OLLAMA' : (res.data.engine === 'gemini' ? 'GEMINI CLOUD' : 'HYBRID');
          headerEngineText.textContent = `AI: ${dispEng}`;
        }
      }
      logActivity('System', 'AI Engine Switch', `${engineVal.toUpperCase()} (${modelVal || 'default'})`);
    } catch (e) {}
  }

  if (agModelTrigger && agModelPopover) {
    agModelTrigger.addEventListener('click', function (e) {
      e.stopPropagation();
      const willOpen = agModelPopover.style.display === 'none';
      if (willOpen) {
        const rect = agModelTrigger.getBoundingClientRect();
        agModelPopover.style.display = 'block';
        agModelTrigger.classList.add('open');
        const leftPos = Math.min(window.innerWidth - 295, Math.max(10, rect.left));
        const topPos = Math.min(window.innerHeight - 310, Math.max(12, rect.bottom + 6));
        agModelPopover.style.left = `${leftPos}px`;
        agModelPopover.style.top = `${topPos}px`;
        refreshAvailableModels();
      } else {
        agModelPopover.style.display = 'none';
        agModelTrigger.classList.remove('open');
      }
    });
    if (agEngineTabs) {
      agEngineTabs.querySelectorAll('.ag-eng-tab').forEach(tab => {
        tab.addEventListener('click', function () {
          const eng = this.dataset.engine || 'auto';
          const cache = latestModelsCache || {
            ollama_models: ['qwen2.5:3b'],
            gemini_models: ['gemini-3.1-flash-lite', 'gemini-3.5-flash-lite', 'gemini-3-flash-preview'],
            ollama_model: 'qwen2.5:3b',
            gemini_model: 'gemini-3.1-flash-lite'
          };
          const chosen = eng === 'ollama' ? (cache.ollama_model || 'qwen2.5:3b') : (cache.gemini_model || 'gemini-3.1-flash-lite');
          syncAntigravitySwitcherUI({ ...cache, engine: eng, active_model: chosen });
          applyEngineSelection(eng, chosen);
        });
      });
    }
    document.addEventListener('click', function (e) {
      if (agModelPopover.style.display !== 'none' && !agModelPopover.contains(e.target) && !agModelTrigger.contains(e.target)) {
        agModelPopover.style.display = 'none';
        agModelTrigger.classList.remove('open');
      }
    });
    window.addEventListener('keydown', function (e) {
      if (e.key === 'Escape' && agModelPopover.style.display !== 'none') {
        agModelPopover.style.display = 'none';
        agModelTrigger.classList.remove('open');
      }
    });
  }

  // Initialize Web HUD on load
  window.addEventListener('DOMContentLoaded', function () {
    if (hudClock) hudClock.textContent = getCurrentTime(true);
    fetch('/api/telemetry')
      .then(function (r) { return r.json(); })
      .then(function (data) { updateTelemetry(data); })
      .catch(function () {});
    refreshAvailableModels();

    initWebSocket();
    initPanelResizersAndCollapsing();

    // Restore Saved HUD Mode (Chat vs Voice Mode)
    if (currentHudMode === 'voice') {
      setHudMode('voice', false);
    } else {
      setHudMode('chat', false);
    }

    if (reactorCore) {
      reactorCore.classList.remove('boot-spin-in');
      void reactorCore.offsetWidth; // Force CSS reflow
      reactorCore.classList.add('boot-spin-in');
    }

    const initialWelcomeHero = document.getElementById('tactical-welcome-hero');
    if (initialWelcomeHero && initialWelcomeHero.classList.contains('delayed-boot')) {
      initialWelcomeHero.classList.remove('delayed-boot');
      void initialWelcomeHero.offsetWidth; // Force CSS reflow
      initialWelcomeHero.classList.add('delayed-boot');
    }

    // Ensure -50 collapse button is hidden on startup until +50 history is loaded
    const collapseBtn = document.getElementById('btn-collapse-history');
    if (collapseBtn) collapseBtn.style.display = 'none';

    // Initialize Tactical Welcome Hero
    initWelcomeHero();

    // Initialize Phase 4 Computer-Use State Pill & Msg Confirm Toggle
    initComputerUseHud();

    // Auto-shutdown beacon when browser window / tab is closed
    window.addEventListener('pagehide', function () {
      try {
        if (navigator.sendBeacon) {
          navigator.sendBeacon('/api/system/client-exit');
        }
      } catch (e) {}
    });
  });

  function applyComputerUseState(stateName, detailText) {
    const pill = document.getElementById('cu-state-pill');
    const label = document.getElementById('cu-state-text');
    if (!pill || !label) return;
    const raw = String(stateName || 'IDLE').toUpperCase();
    const allowed = ['IDLE', 'LISTENING', 'THINKING', 'ACTING', 'VERIFYING', 'COMPLETED', 'FAILED'];
    const st = allowed.indexOf(raw) >= 0 ? raw : 'IDLE';
    allowed.forEach(function (k) {
      pill.classList.remove('cu-state-' + k.toLowerCase());
    });
    pill.classList.add('cu-state-' + st.toLowerCase());
    label.textContent = st;
    if (detailText) {
      pill.title = st + ': ' + detailText;
    } else {
      pill.title = 'KIRAHT state: ' + st;
    }
  }

  function applyConfirmSendToggle(enabled) {
    const btn = document.getElementById('cu-confirm-send-toggle');
    if (!btn) return;
    const on = Boolean(enabled);
    btn.classList.toggle('is-on', on);
    btn.setAttribute('aria-pressed', on ? 'true' : 'false');
    btn.textContent = on ? 'ON' : 'OFF';
  }

  function initComputerUseHud() {
    const btn = document.getElementById('cu-confirm-send-toggle');
    let currentConfirm = true;

    async function refreshConfig() {
      try {
        const res = await fetch('/api/computer-use/config');
        if (!res.ok) return;
        const data = await res.json();
        if (data && data.status === 'success') {
          currentConfirm = Boolean(data.confirm_send_messages);
          applyConfirmSendToggle(currentConfirm);
          if (data.state && data.state.state) {
            applyComputerUseState(data.state.state, data.state.detail || '');
          }
        }
      } catch (e) {}
    }

    if (btn) {
      btn.addEventListener('click', async function () {
        const nextVal = !currentConfirm;
        btn.disabled = true;
        try {
          const res = await fetch('/api/computer-use/config', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ confirm_send_messages: nextVal }),
          });
          if (res.ok) {
            const data = await res.json();
            if (data && data.status === 'success') {
              currentConfirm = Boolean(data.confirm_send_messages);
              applyConfirmSendToggle(currentConfirm);
            }
          }
        } catch (e) {} finally {
          btn.disabled = false;
        }
      });
    }

    window.setKirahtActionState = applyComputerUseState;
    refreshConfig();
    setInterval(refreshConfig, 2500);
  }
})();
