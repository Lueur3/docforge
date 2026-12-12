/**
 * DocForge Web Desktop Frontend (pywebview bridge)
 */

(function () {
  'use strict';

  // Application State
  const state = {
    activeTab: 'markitdown',
    language: 'ru',
    theme: 'dark',
    translations: {},
    formats: [],
    highlightStyles: [],
    presets: {},
    builtinPresetNames: [],
    components: {checking: true},
    checkError: '',
    closing: false,
    installation: {active: false, status: 'idle'},
    installStarting: false,
    installCancelling: false,
    recent: { markitdown: [], pandoc: [], images: [] },
    logFile: '',
    runningTab: null,
    queue: null,
    showingQueue: false,
    starting: false,
    cancelling: false,
    initialized: false,
    inputExtensions: {},

    // Tab-specific states
    tabs: {
      markitdown: {
        inputs: [],
        extractImages: true,
      },
      pandoc: {
        inputs: [],
        format: 'md',
        toc: false,
        numberSections: false,
        highlight: '',
        engine: 'chromium',
        margin: '2cm',
        activePreset: '',
      },
      images: {
        inputs: [],
      },
    },
  };

  // ------------------------------------------------------------- I18n helper

  function t(key, params = {}) {
    let str = key;
    if (state.language === 'ru' && state.translations[key]) {
      str = state.translations[key];
    }
    for (const [k, v] of Object.entries(params)) {
      str = str.replace(new RegExp(`\\{${k}\\}`, 'g'), v);
    }
    return str;
  }

  function applyTranslations() {
    document.querySelectorAll('[data-i18n]').forEach((el) => {
      const key = el.getAttribute('data-i18n');
      if (el !== dom.statusText && el !== dom.btnOpenResultText) el.textContent = t(key);
    });
    document.querySelectorAll('[data-tooltip]').forEach((el) => {
      const key = el.getAttribute('data-tooltip');
      el.title = t(key);
      if (el.classList.contains('btn-icon')) el.setAttribute('aria-label', el.title);
    });
    document.querySelectorAll('[data-i18n-placeholder]').forEach((el) => {
      const key = el.getAttribute('data-i18n-placeholder');
      el.placeholder = t(key);
    });
    renderFormats();
    renderHighlightStyles();
    renderPresets();
    updateRecentMenus();
    for (const tab of Object.keys(forms)) renderSources(tab);
    renderComponents();
    renderInstallation();
    applyTheme(state.theme);

    if (dom.btnToggleLogArrow) {
      dom.btnToggleLogArrow.textContent = dom.logConsoleWrap.classList.contains('hidden') ? '▾' : '▴';
    }
    renderBatchButtons();
    if (state.queue) {
      state.queue.jobs.forEach(renderJob);
      renderQueueSummary();
    }
  }

  // ----------------------------------------------------------- DOM Selectors

  for (const picker of document.querySelectorAll('.source-picker')) {
    picker.append(document.getElementById('sourcePicker').content.cloneNode(true));
    for (const el of picker.querySelectorAll('[data-control]')) {
      el.id = picker.dataset.prefix + el.dataset.control;
    }
  }

  const dom = {
    modalAudio: document.getElementById('modalAudio'),
    // Nav
    navTabs: document.getElementById('navTabs'),
    panes: {
      markitdown: document.getElementById('pane-markitdown'),
      pandoc: document.getElementById('pane-pandoc'),
      images: document.getElementById('pane-images'),
      components: document.getElementById('pane-components'),
      integration: document.getElementById('pane-integration'),
    },
    appVersion: document.getElementById('appVersion'),
    langBtn: document.getElementById('langBtn'),
    langMenu: document.getElementById('langMenu'),
    themeButtons: document.querySelectorAll('[data-set-theme]'),
    pageTitle: document.getElementById('pageTitle'),
    componentsIndicator: document.getElementById('componentsIndicator'),
    btnComponents: document.getElementById('btnComponents'),
    btnIntegration: document.getElementById('btnIntegration'),

    // MarkItDown
    midOutput: document.getElementById('midOutput'),
    midOutputLabel: document.getElementById('midOutputLabel'),
    midBrowseOutput: document.getElementById('midBrowseOutput'),
    midExtractImages: document.getElementById('midExtractImages'),
    midConvertBtn: document.getElementById('midConvertBtn'),

    // Pandoc
    panFormatSelect: document.getElementById('panFormatSelect'),
    panOutput: document.getElementById('panOutput'),
    panOutputLabel: document.getElementById('panOutputLabel'),
    panBrowseOutput: document.getElementById('panBrowseOutput'),
    panSettingsCard: document.getElementById('panSettingsCard'),
    panSettingsToggle: document.getElementById('panSettingsToggle'),
    panActivePresetName: document.getElementById('panActivePresetName'),
    panPresetSelect: document.getElementById('panPresetSelect'),
    panSavePresetBtn: document.getElementById('panSavePresetBtn'),
    panDeletePresetBtn: document.getElementById('panDeletePresetBtn'),
    panToc: document.getElementById('panToc'),
    panNumberSections: document.getElementById('panNumberSections'),
    panHighlightSelect: document.getElementById('panHighlightSelect'),
    panPdfOptions: document.getElementById('panPdfOptions'),
    panEngineSelect: document.getElementById('panEngineSelect'),
    panMargin: document.getElementById('panMargin'),
    panConvertBtn: document.getElementById('panConvertBtn'),

    // Images
    imgDest: document.getElementById('imgDest'),
    imgDestLabel: document.getElementById('imgDestLabel'),
    imgBrowseDest: document.getElementById('imgBrowseDest'),
    imgExtractBtn: document.getElementById('imgExtractBtn'),

    queue: document.getElementById('queue'),
    queueTitle: document.getElementById('queueTitle'),
    queueList: document.getElementById('queueList'),
    queueDirectory: document.getElementById('queueDirectory'),
    queueNote: document.getElementById('queueNote'),
    btnQueueBack: document.getElementById('btnQueueBack'),
    btnShowQueue: document.getElementById('btnShowQueue'),

    // Status Card & Logs
    progressWrap: document.getElementById('progressWrap'),
    progressBar: document.getElementById('progressBar'),
    progressCount: document.getElementById('progressCount'),
    statusText: document.getElementById('statusText'),
    statusCard: document.getElementById('statusCard'),
    statusDot: document.querySelector('.status-dot'),
    btnToggleLog: document.getElementById('btnToggleLog'),
    btnToggleLogText: document.getElementById('btnToggleLogText'),
    btnToggleLogArrow: document.getElementById('btnToggleLogArrow'),
    btnOpenResult: document.getElementById('btnOpenResult'),
    btnOpenResultText: document.getElementById('btnOpenResultText'),
    logConsoleWrap: document.getElementById('logConsoleWrap'),
    logConsole: document.getElementById('logConsole'),

    // Footer
    btnOpenLogFolder: document.getElementById('btnOpenLogFolder'),
    logFileName: document.getElementById('logFileName'),

    // Overlay
    dropOverlay: document.getElementById('dropOverlay'),

    // Modals
    modalConflict: document.getElementById('modalConflict'),
    conflictMessageText: document.getElementById('conflictMessageText'),
    btnConflictCancel: document.getElementById('btnConflictCancel'),
    btnConflictOverwrite: document.getElementById('btnConflictOverwrite'),
    btnConflictRename: document.getElementById('btnConflictRename'),

    btnCheckComponents: document.getElementById('btnCheckComponents'),
    btnCancelInstall: document.getElementById('btnCancelInstall'),
    setupProgressBox: document.getElementById('setupProgressBox'),
    setupStatusText: document.getElementById('setupStatusText'),

    btnDismissIntegration: document.getElementById('btnDismissIntegration'),
    btnApplyIntegration: document.getElementById('btnApplyIntegration'),
    chkContextMenu: document.getElementById('chkContextMenu'),
    chkSendTo: document.getElementById('chkSendTo'),

    modalSavePreset: document.getElementById('modalSavePreset'),
    btnCloseSavePreset: document.getElementById('btnCloseSavePreset'),
    btnDismissSavePreset: document.getElementById('btnDismissSavePreset'),
    btnConfirmSavePreset: document.getElementById('btnConfirmSavePreset'),
    presetNameInput: document.getElementById('presetNameInput'),
  };

  // ------------------------------------------------------------- Initial Setup

  async function init() {
    if (typeof window.pywebview?.api?.get_initial_state !== 'function') {
      setTimeout(init, 50);
      return;
    }

    try {
      const data = await window.pywebview.api.get_initial_state();
      dom.appVersion.textContent = 'v' + data.version;
      state.language = data.language || 'ru';
      state.translations = data.translations || {};
      state.formats = data.formats || [];
      state.inputExtensions = data.input_extensions || {};
      state.highlightStyles = data.highlight_styles || [];
      state.presets = data.presets || {};
      state.builtinPresetNames = data.builtin_preset_names || [];
      state.recent = data.recent || { markitdown: [], pandoc: [], images: [] };
      state.components = data.components || {checking: true};
      state.platform = data.platform || 'win32';
      state.logFile = data.log_file || '';

      if (state.platform !== 'win32' && dom.btnIntegration) {
        dom.btnIntegration.classList.add('hidden');
      }

      // Populate UI with saved settings
      if (data.settings) {
        state.tabs.markitdown.extractImages = data.settings['markitdown/extract_images'] ?? true;
        state.tabs.pandoc.format = data.settings['pandoc/format'] || 'md';
        state.tabs.pandoc.toc = data.settings['pandoc/toc'] ?? false;
        state.tabs.pandoc.numberSections = data.settings['pandoc/number_sections'] ?? false;
        state.tabs.pandoc.highlight = data.settings['pandoc/highlight'] || '';
        state.tabs.pandoc.engine = data.settings['pandoc/engine'] || 'chromium';
        state.tabs.pandoc.margin = data.settings['pandoc/margin'] || '2cm';
        state.tabs.pandoc.activePreset = data.settings['pandoc/last_preset'] || '';
      }

      dom.midExtractImages.checked = state.tabs.markitdown.extractImages;
      dom.panToc.checked = state.tabs.pandoc.toc;
      dom.panNumberSections.checked = state.tabs.pandoc.numberSections;
      dom.panMargin.value = state.tabs.pandoc.margin;
      dom.panEngineSelect.value = state.tabs.pandoc.engine === 'xelatex' ? 'latex' : state.tabs.pandoc.engine;

      if (state.logFile) {
        dom.logFileName.textContent = state.logFile.split(/[\\/]/).pop();
      }

      renderFormats();
      renderHighlightStyles();
      renderPresets();
      updateComponentsBadge();
      updateRecentMenus();
      applyLanguage(state.language);
      state.theme = (data.settings && data.settings['ui/theme']) || 'dark';
      applyTheme(state.theme);
      setStatus(() => t('Ready'));
      if (data.batch?.tab) {
        state.runningTab = data.batch.tab;
        state.cancelling = data.batch.status === 'cancelling' || data.batch.status === 'closing';
        renderBatchButtons();
      }

      state.initialized = true;
      await receiveIncomingFiles();
      refreshComponents();
    } catch (e) {
      console.error('Initialization error:', e);
      setStatus(() => t('Could not initialize the application. Restart it and check the log.'), 'error');
    }
  }

  // ----------------------------------------------------- Language & Formatters

  function applyLanguage(lang) {
    state.language = lang;
    document.documentElement.lang = lang;
    dom.langBtn.textContent = lang.toUpperCase();
    applyTranslations();
    renderStatus();
  }

  function applyTheme(theme) {
    state.theme = theme;
    document.documentElement.setAttribute('data-theme', theme);
    for (const button of dom.themeButtons) {
      button.setAttribute('aria-pressed', button.dataset.setTheme === theme);
    }
  }

  function summarizePaths(paths) {
    if (!paths || paths.length === 0) return '';
    if (paths.length === 1) return paths[0];
    const names = paths.slice(0, 3).map((p) => p.split(/[\\/]/).pop()).join(', ');
    const tail = paths.length > 3 ? ', ...' : '';
    return t('{n} files: ', { n: paths.length }) + names + tail;
  }

  function showProposedName(el, name) {
    el.textContent = name || '';
    el.title = t('Suggested name before conflict resolution') + '\n' + el.textContent;
  }

  function extensionLabel(name) {
    return name.includes('.') ? name.split('.').pop().toUpperCase().slice(0, 4) : '';
  }

  function renderSources(tab) {
    const { picker, list, files, label, singleLabel, batchLabel } = forms[tab];
    const { inputs, names } = state.tabs[tab];
    const single = inputs.length === 1;
    const batch = inputs.length > 1;
    picker.classList.toggle('single', single);
    picker.classList.toggle('batch', batch);
    const title = t(single ? 'Source file' : 'Source files');
    picker.querySelector('h2').textContent = title;
    list.setAttribute('aria-label', title);
    picker.querySelector('.source-count').textContent = inputs.length;
    picker.querySelector('small').textContent = (state.inputExtensions[tab] || []).join('\u00a0· ').toUpperCase();
    files.querySelector('span').textContent = t(single ? 'Browse' : 'Files');
    files.title = t(batch ? 'Add files' : 'Select files');
    label.textContent = t(batch ? batchLabel : singleLabel);
    if (tab === 'markitdown') {
      document.getElementById('midPdfNote').classList.toggle('hidden', !inputs.some(p => /\.pdf$/i.test(p)));
    }

    const rows = document.createDocumentFragment();
    const filenames = inputs.map(fileName);
    const duplicates = duplicateNames(filenames);
    inputs.forEach((path, index) => {
      const row = document.getElementById('sourceRow').content.firstElementChild.cloneNode(true);
      const name = filenames[index];
      row.querySelector('.paper').textContent = extensionLabel(name);
      row.querySelector('.source-name').textContent = name;
      row.querySelector('.source-info').title = path;
      if (single || duplicates.has(name)) {
        row.querySelector('.source-dir').textContent = path.slice(0, -name.length).replace(/[\\/]$/, '');
      }
      if (batch) {
        showProposedName(row.querySelector('.proposed span'), names?.[index]);
      }
      const remove = row.querySelector('.remove-source');
      remove.title = t('Remove from selection') + ' · ' + path;
      remove.setAttribute('aria-label', remove.title);
      remove.disabled = state.runningTab === tab;
      remove.onclick = () => {
        setInputs(tab, inputs.filter((_, i) => i !== index), { keepFolder: true });
        const next = list.children[Math.min(index, list.children.length - 1)];
        (next?.querySelector('.remove-source') || files).focus();
      };
      rows.append(row);
    });
    list.replaceChildren(rows);
  }

  function fileName(path) {
    return path.split(/[\\/]/).pop();
  }

  function duplicateNames(filenames) {
    const seen = new Set();
    const duplicates = new Set();
    for (const name of filenames) {
      if (seen.has(name)) duplicates.add(name);
      seen.add(name);
    }
    return duplicates;
  }

  function renderFormats() {
    const currentVal = dom.panFormatSelect.value || state.tabs.pandoc.format;
    dom.panFormatSelect.innerHTML = '';
    state.formats.forEach((fmt) => {
      const opt = document.createElement('option');
      opt.value = fmt.ext;
      const displayLabel = fmt.raw_label ? t(fmt.raw_label) : fmt.label;
      opt.textContent = `${displayLabel}  (.${fmt.ext})`;
      if (fmt.ext === currentVal) {
        opt.selected = true;
      }
      dom.panFormatSelect.appendChild(opt);
    });
    togglePdfOptions(dom.panFormatSelect.value === 'pdf');
  }

  function renderHighlightStyles() {
    const currentVal = dom.panHighlightSelect.options.length ? dom.panHighlightSelect.value : state.tabs.pandoc.highlight;
    dom.panHighlightSelect.innerHTML = '';
    state.highlightStyles.forEach((st) => {
      const opt = document.createElement('option');
      opt.value = st.value;
      opt.textContent = st.value === '' ? t('Default') : (st.value === '--no-highlight' ? t('No highlighting') : st.label);
      if (st.value === currentVal) {
        opt.selected = true;
      }
      dom.panHighlightSelect.appendChild(opt);
    });
  }

  function renderPresets() {
    const currentVal = dom.panPresetSelect.options.length ? dom.panPresetSelect.value : state.tabs.pandoc.activePreset;
    dom.panPresetSelect.innerHTML = '';
    const placeholder = document.createElement('option');
    placeholder.value = '';
    placeholder.textContent = t('— Select preset —');
    dom.panPresetSelect.appendChild(placeholder);

    for (const [name, p] of Object.entries(state.presets)) {
      const opt = document.createElement('option');
      opt.value = name;
      const isBuiltin = state.builtinPresetNames.includes(name);
      opt.textContent = isBuiltin ? t(name) : name;
      if (name === currentVal) {
        opt.selected = true;
      }
      dom.panPresetSelect.appendChild(opt);
    }
    updatePresetButtons();
  }

  function updatePresetButtons() {
    const name = dom.panPresetSelect.value;
    const isBuiltin = state.builtinPresetNames.includes(name);
    dom.panDeletePresetBtn.disabled = !name || isBuiltin;
    dom.panActivePresetName.textContent = isBuiltin ? t(name) : name;
    dom.panActivePresetName.title = dom.panActivePresetName.textContent;
  }

  function togglePdfOptions(show) {
    if (show) {
      dom.panPdfOptions.classList.remove('hidden');
    } else {
      dom.panPdfOptions.classList.add('hidden');
    }
    updatePandocOptions();
  }

  function updatePandocOptions() {
    const format = dom.panFormatSelect.value;
    const supported = state.formats.find(f => f.ext === format)?.options || {};
    const inputs = state.tabs.pandoc.inputs;
    const htmlPdf = format === 'pdf' && dom.panEngineSelect.value === 'chromium'
      && inputs.some(p => /\.html?$/i.test(p));
    const onlyHtml = htmlPdf && inputs.every(p => /\.html?$/i.test(p));
    dom.panToc.disabled = !supported.toc || onlyHtml;
    dom.panNumberSections.disabled = !supported.number_sections || onlyHtml;
    dom.panHighlightSelect.disabled = !supported.highlight || onlyHtml;
    let note = '';
    if (htmlPdf) note = t('HTML is printed with its original layout; TOC, section numbering and code highlighting are not applied.');
    else if (['docx', 'odt', 'rst'].includes(format)) note = t('The table of contents is generated or refreshed by the document editor.');
    else if (!supported.number_sections || !supported.highlight) note = t('Some document options are not supported by this output format and are ignored.');
    document.getElementById('panOptionsNote').textContent = note;
  }

  function serviceStatus(id, message, kind = '') {
    const label = document.getElementById(id);
    label.textContent = message;
    label.title = message;
    label.previousElementSibling.className = 'status-dot ' + kind;
  }

  function updateComponentsBadge() {
    const c = state.components;
    const busy = state.installStarting || state.installation.active;
    const checking = c.checking && !state.checkError;
    const ready = !!c.core && !checking && !state.checkError;
    dom.componentsIndicator.className = 'status-indicator' + (ready ? ' ready' : '');
    dom.btnCheckComponents.disabled = !!checking || busy;
    dom.btnCheckComponents.classList.toggle('hidden', !!state.installation.active);
    const message = busy ? 'Installing component...' : checking ? 'Checking local operations...'
      : ready ? 'Conversion core ready' : 'Check the conversion core';
    serviceStatus('componentsCheckStatus', state.checkError || t(message),
      busy || checking ? 'active' : ready ? 'success' : 'warning');

    for (const button of document.querySelectorAll('.component-install')) {
      const name = button.dataset.component;
      const option = c.install_options?.[name];
      const show = !checking && !state.checkError && !c[name] && option?.available;
      button.classList.toggle('hidden', !show);
      button.disabled = !show || busy || !!state.runningTab || state.starting;
      const label = {ffmpeg: 'Install ffmpeg', chromium: 'Install Chromium', miktex: 'Install separate MiKTeX'};
      button.setAttribute('aria-label', t(label[name]));
      button.title = t(state.runningTab ? 'Wait for the conversion to finish before installing components.' : label[name]);
      button.previousElementSibling.classList.toggle('hidden', !!show);
    }
  }

  function renderComponents() {
    const c = state.components;
    const details = c.details || {};
    const groups = {
      Core: ['markitdown', 'pandoc', 'pymupdf'],
      Chromium: ['chromium'], Miktex: ['miktex'], Ffmpeg: ['ffmpeg'],
    };
    for (const [group, names] of Object.entries(groups)) {
      const items = names.map(name => details[name]).filter(Boolean);
      const badge = document.getElementById('badge' + group);
      const ready = c[group.toLowerCase()];
      const bundled = group === 'Core' && items.every(item => item.ownership === 'bundled');
      const broken = items.some(item => item.status === 'broken');
      badge.className = 'badge';
      if (state.checkError || c.checking) {
        badge.textContent = t(state.checkError ? 'Check failed' : 'Checking...');
      } else {
        badge.classList.add(ready ? 'success' : 'warning');
        badge.textContent = t(ready ? (bundled ? 'Built in' : 'Ready') : (broken ? 'Needs attention' : 'Not found'));
      }
      renderComponentDetails('component' + group + 'Details', items);
    }
    updateComponentsBadge();
  }

  function renderComponentDetails(id, items) {
    const container = document.getElementById(id);
    container.replaceChildren();
    const owners = {bundled: 'Included with DocForge', managed: 'Installed by DocForge',
      system: 'Existing shared installation', unknown: 'Ownership not confirmed'};
    const statuses = {ready: 'Ready', missing: 'Not found', broken: 'Needs attention', checking: 'Checking...'};
    for (const item of items) {
      const entry = document.createElement('div');
      const title = document.createElement('strong');
      title.textContent = [item.id, item.version, t(statuses[item.status])].filter(Boolean).join(' · ');
      entry.append(title);
      const option = state.components.install_options?.[item.id];
      const lines = [
        [null, item.status === 'ready' || item.status === 'broken' ? t(owners[item.ownership]) : ''],
        ['Location', item.path], ['Source', t(item.source)],
      ];
      if (option && item.status !== 'ready') {
        lines.push(['Download', option.source], ['Install to', option.destination], [null, t(option.reason)]);
      }
      for (const [label, value] of lines) {
        if (!value) continue;
        const line = document.createElement('div');
        line.textContent = label ? t(label) + ': ' + value : value;
        entry.append(line);
      }
      if (item.detail) {
        const error = document.createElement('div');
        error.className = 'component-error';
        error.textContent = t(item.detail);
        entry.append(error);
      }
      container.append(entry);
    }
  }

  function updateRecentMenus() {
    for (const [tab, form] of Object.entries(forms)) {
      renderRecentMenu(form.menu, state.recent[tab], paths => {
        setInputs(tab, paths);
        form.recent.focus();
      });
    }
  }

  function renderRecentMenu(container, recentList, onSelect) {
    container.innerHTML = '';
    if (!recentList || recentList.length === 0) {
      const item = document.createElement('div');
      item.className = 'dropdown-item';
      item.textContent = t('No recent files');
      container.appendChild(item);
      return;
    }
    recentList.forEach((paths) => {
      const btn = document.createElement('button');
      btn.className = 'dropdown-item';
      btn.textContent = summarizePaths(paths);
      btn.title = paths.join('\n');
      btn.onclick = () => {
        container.classList.remove('show');
        onSelect(paths);
      };
      container.appendChild(btn);
    });
  }

  // ------------------------------------------------------------- Input Actions

  const forms = {
    markitdown: { field: dom.midOutput, browse: dom.midBrowseOutput, label: dom.midOutputLabel,
      singleLabel: 'Markdown file', batchLabel: 'Markdown folder' },
    pandoc: { field: dom.panOutput, browse: dom.panBrowseOutput, label: dom.panOutputLabel,
      singleLabel: 'Output file', batchLabel: 'Output folder' },
    images: { field: dom.imgDest, browse: dom.imgBrowseDest, label: dom.imgDestLabel,
      singleLabel: 'Image folder', batchLabel: 'Image folder' },
  };

  function outputExtension(tab) {
    if (tab === 'pandoc') return state.tabs.pandoc.format;
    return tab === 'images' ? '' : 'md';
  }

  async function setInputs(tab, paths, { keepFolder = false, remember = true } = {}) {
    const form = forms[tab];
    const selection = state.tabs[tab];
    const folder = keepFolder && selection.inputs.length > 1 ? form.field.value.trim() : '';
    const revision = ++form.revision;
    form.edited = false;
    selection.inputs = paths;
    selection.names = [];
    // A replacement selection invalidates any previous consent or overwrite choice.
    if (dom.modalAudio.open) dom.modalAudio.close('cancel');
    if (dom.modalConflict.open) dom.modalConflict.close();
    setOutput(form.field, paths.length > 1 ? folder : '');
    if (tab === 'pandoc') updatePandocOptions();
    renderSources(tab);
    if (!keepFolder) form.list.scrollTop = 0;
    if (!paths.length) return;
    if (remember) {
      window.pywebview.api.remember_inputs(tab, paths).then(recent => {
        if (selection.inputs !== paths) return;
        state.recent[tab] = recent;
        updateRecentMenus();
      }).catch(e => setStatus(String(e), 'error'));
    }
    try {
      const result = await window.pywebview.api.compute_output_path(paths, tab, outputExtension(tab), folder);
      if (form.revision !== revision) return;
      selection.names = result.names;
      if (paths.length > 1) {
        form.list.querySelectorAll('.proposed span').forEach((el, i) => {
          showProposedName(el, result.names[i]);
        });
      }
      if (!form.edited) setOutput(form.field, result.path);
    } catch (e) {
      if (form.revision === revision) setStatus(String(e), 'error');
    }
  }

  function handleIncomingFiles(paths, tabHint) {
    if (!paths || paths.length === 0) return;
    let targetTab = tabHint;
    const ext = paths[0].split('.').pop().toLowerCase();
    if (state.activeTab === 'images' && state.inputExtensions.images?.includes(ext)) targetTab = 'images';
    switchTab(targetTab, false);
    return setInputs(targetTab, paths);
  }

  // Serialize notifications so rapid second launches cannot overtake one another.
  let incomingUpdates = Promise.resolve();
  function receiveIncomingFiles() {
    if (!state.initialized) return incomingUpdates;
    incomingUpdates = incomingUpdates.then(async () => {
      const data = await window.pywebview.api.take_incoming_files();
      if (data.paths.length) await handleIncomingFiles(data.paths, data.tab);
    }).catch(e => setStatus(String(e), 'error'));
    return incomingUpdates;
  }

  function switchTab(tabId, showQueue = state.queue?.tab === tabId && !state.queue.result) {
    const titles = {
      markitdown: 'Convert to Markdown',
      pandoc: 'Conversion',
      images: 'Image extraction',
      components: 'Components',
      integration: 'Windows integration',
    };
    closeRecentMenus();
    if (state.activeTab !== tabId || state.showingQueue !== showQueue) {
      document.querySelector('.main-content').scrollTop = 0;
    }
    state.showingQueue = showQueue;
    dom.queue.classList.toggle('hidden', !showQueue);
    state.activeTab = tabId;
    dom.statusCard.classList.toggle('hidden', !forms[tabId]);
    document.querySelector('.footer-right').classList.toggle('hidden', !forms[tabId]);
    document.getElementById('componentActions').classList.toggle('hidden', tabId !== 'components');
    document.getElementById('integrationActions').classList.toggle('hidden', tabId !== 'integration');
    dom.pageTitle.dataset.i18n = showQueue ? 'Document processing' : titles[tabId];
    dom.pageTitle.textContent = t(dom.pageTitle.dataset.i18n);
    document.querySelectorAll('.nav-tab').forEach((btn) => {
      const selected = btn.dataset.tab === tabId;
      btn.classList.toggle('active', selected);
      btn.setAttribute('aria-pressed', selected);
    });
    for (const [key, pane] of Object.entries(dom.panes)) {
      pane.classList.toggle('active', !showQueue && key === tabId);
    }
    renderBatchButtons();
  }

  // The queue is a snapshot of the launched batch. Incoming files may change a form
  // while that batch is running, so never match events against the current selection.
  const jobStates = {
    queued: ['Queued', 'M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0ZM12 6v6l4 3'],
    running: ['In progress', 'M3 11a9 9 0 1 1 5 9M3 5v6h6'],
    done: ['Done', 'M3 12l6 6L21 6'],
    failed: ['Failed', 'M12 3 2 21h20L12 3Zm0 6v5m0 3v.2'],
    skipped: ['Skipped', 'M4 12h13m-6-6 6 6-6 6M21 5v14'],
    cancelled: ['Cancelled', 'M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0ZM8 8l8 8m0-8-8 8'],
  };

  function renderJob(job) {
    const row = dom.queueList.children[job.job_id];
    const [label, icon] = jobStates[job.status];
    row.dataset.status = job.status;
    row.querySelector('.queue-state span').textContent = t(label);
    row.querySelector('path').setAttribute('d', icon);
    const open = row.querySelector('.queue-open');
    const detail = row.querySelector('.queue-detail');
    const path = job.output_path || '';
    const name = fileName(path);
    const empty = state.queue.tab === 'images' && job.images === 0;
    const available = job.status === 'done' && !empty;
    open.classList.toggle('hidden', !available);
    detail.classList.toggle('hidden', available);
    if (available) {
      open.textContent = name;
      open.title = path;
      open.setAttribute('aria-label', t(state.queue.tab === 'images' ? 'Open folder' : 'Open file') + ' · ' + path);
      open.onclick = () => openResult(path);
    } else {
      let text = name;
      if (empty) text = t('No embedded images found');
      if (job.status === 'failed') text = t('Could not process this file');
      if (job.status === 'skipped') {
        text = t(job.reason === 'missing' ? 'Source file unavailable' : 'Protected source file');
      }
      detail.textContent = text;
      detail.title = job.message || path;
    }
  }

  function renderQueueSummary() {
    const { jobs, result, processed } = state.queue;
    const total = jobs.length;
    const waiting = !result && total === 1;
    const percent = Math.floor(processed * 100 / total);
    dom.progressBar.classList.toggle('indeterminate', waiting);
    dom.progressBar.style.width = waiting ? '' : percent + '%';
    if (waiting) dom.progressWrap.removeAttribute('aria-valuenow');
    else dom.progressWrap.setAttribute('aria-valuenow', percent);

    let title = waiting ? t('Processing file') : t('Processed {n} of {total}', {n: processed, total});
    let count = waiting ? '' : percent + '%';
    let note = '';
    if (result) {
      const { ok, failed, cancelled, skipped_count } = result;
      title = t('Processing complete');
      if (cancelled) {
        title = t('Processing cancelled');
        note = t('Files interrupted during processing may be incomplete.');
      } else if (failed) {
        title = t(ok ? 'Completed with errors' : 'Processing failed');
        note = t('Check the errors in Details. Go back to change the selection and retry.');
      } else if (skipped_count) {
        title = t(ok ? 'Completed with skips' : 'All files skipped');
        note = t('Check the source files and destination. Source files are protected.');
      } else if (!result.result_path) {
        title = t('No embedded images found');
      }
      count = t('Successful — {ok} of {total}', {ok, total});
    } else if (state.cancelling) {
      title = t('Cancelling');
    }
    dom.queueTitle.textContent = title;
    dom.progressCount.textContent = count;
    dom.queueNote.classList.toggle('hidden', !note);
    dom.queueNote.querySelector('span').textContent = note;
  }

  function displayQueue(plan, result = null) {
    const { jobs, directory, tab } = plan;
    state.queue = { ...plan, result, processed: jobs.filter(j => j.status === 'skipped').length };
    dom.queueDirectory.textContent = directory;
    dom.queueDirectory.title = directory;
    dom.queueDirectory.parentElement.classList.toggle('hidden', !directory);
    const rows = document.createDocumentFragment();
    const duplicates = duplicateNames(jobs.map(j => fileName(j.input_path)));
    for (const job of jobs) {
      const row = document.getElementById('queueItem').content.firstElementChild.cloneNode(true);
      const name = fileName(job.input_path);
      row.querySelector('.paper').textContent = extensionLabel(name);
      const parent = job.input_path.split(/[\\/]/).at(-2);
      row.querySelector('.source-name').textContent = duplicates.has(name) && parent ? name + ' · ' + parent : name;
      row.querySelector('.source-name').title = job.input_path;
      rows.append(row);
    }
    dom.queueList.replaceChildren(rows);
    jobs.forEach(renderJob);
    renderQueueSummary();
    switchTab(state.activeTab, state.activeTab === tab);
  }

  function finishQueue(result) {
    const { tab, ok, failed, result_path, cancelled, cancelled_count, extra } = result;
    const q = state.queue;
    if (q && q.batch_id !== result.batch_id) return;
    if (q) {
      q.jobs = result.jobs;
      q.result = result;
      q.processed = result.jobs.length - cancelled_count;
      q.jobs.forEach(renderJob);
      renderQueueSummary();
    }
    setButtonRunning(tab, false);
    if (cancelled) {
      setStatus(() => t('Cancelled: {n}. Completed: {ok}; failed: {failed}. Partial results may remain.',
        { n: cancelled_count, ok, failed }), 'warning');
    } else if (failed || result.skipped_count) {
      setStatus(() => dom.queueTitle.textContent, ok ? 'warning' : 'error');
    } else if (!result_path) {
      setStatus(() => t('No embedded images found'), 'warning');
    } else {
      setStatus(() => t('Done'), 'success');
    }
    if (result_path) appendLog(t('✓ Done: {ok} files → {path}', { ok, path: result_path }));
    if (extra.extracted_images) appendLog(t('ℹ Images extracted: {n}', { n: extra.extracted_images }));
  }

  // ------------------------------------------------------- Conversion Commands

  async function startConversion(conflictMode = 'ask') {
    const tab = state.activeTab;
    if (!forms[tab]) return;
    const revision = forms[tab].revision;
    const tState = state.tabs[tab];

    if (state.starting || state.cancelling) return;
    if (state.runningTab) {
      if (state.runningTab === tab) {
        state.cancelling = true;
        renderBatchButtons();
        setStatus(() => t('ℹ Cancelling — waiting for the files in progress...'));
        try {
          await window.pywebview.api.cancel_batch();
        } catch (e) {
          state.cancelling = false;
          renderBatchButtons();
          setStatus(String(e), 'error');
        }
      } else {
        setStatus(() => t('A conversion is already running. Return to its tab to cancel it.'), 'warning');
      }
      return;
    }

    if (state.showingQueue) return;
    if (!tState.inputs || tState.inputs.length === 0) {
      setStatus(() => t('Select an input file.'), 'warning');
      return;
    }

    const target = forms[tab].field.value.trim();
    if (!target) {
      setStatus(() => t('Specify where to save the result.'), 'warning');
      return;
    }

    if (tab !== 'pandoc' && conflictMode === 'ask' &&
        tState.inputs.some(path => /\.(mp3|wav|m4a|mp4|zip)$/i.test(path))) {
      const dialog = dom.modalAudio;
      const selection = tState.inputs;
      dialog.returnValue = 'cancel';
      dialog.showModal();
      await new Promise(resolve => dialog.addEventListener('close', resolve, { once: true }));
      if (dialog.returnValue !== 'continue' || selection !== tState.inputs || state.activeTab !== tab) return;
    }

    state.starting = true;
    resetStatus();
    setButtonRunning(tab, true);

    let res = null;
    try {
      if (tab === 'markitdown') {
        res = await window.pywebview.api.start_markitdown(
          tState.inputs,
          target,
          dom.midExtractImages.checked,
          conflictMode
        );
      } else if (tab === 'pandoc') {
        const options = {
          toc: !dom.panToc.disabled && dom.panToc.checked,
          number_sections: !dom.panNumberSections.disabled && dom.panNumberSections.checked,
          highlight: dom.panHighlightSelect.disabled ? '' : dom.panHighlightSelect.value,
          engine: dom.panEngineSelect.value,
          margin: dom.panMargin.value.trim() || '2cm',
        };
        res = await window.pywebview.api.start_pandoc(
          tState.inputs,
          state.tabs.pandoc.format,
          target,
          options,
          conflictMode
        );
      } else if (tab === 'images') {
        res = await window.pywebview.api.start_images(
          tState.inputs,
          target,
          conflictMode
        );
      }

      for (const skipped of res?.skipped || []) {
        appendLog(skipped.message);
      }
      if (res && res.status === 'busy') {
        state.runningTab = res.batch.tab;
        state.cancelling = res.batch.status === 'cancelling';
        renderBatchButtons();
        setStatus(() => t('A conversion is already running. Return to its tab to cancel it.'), 'warning');
      } else if (res && res.status === 'conflict') {
        setButtonRunning(tab, false);
        if (state.activeTab === tab && forms[tab].revision === revision) showConflictModal(res);
      } else if (res && res.status === 'error') {
        setButtonRunning(tab, false);
        if (res.skipped?.length === tState.inputs.length && forms[tab].revision === revision) {
          const jobs = res.skipped.map(item => ({ ...item, status: 'skipped' }))
            .sort((a, b) => a.job_id - b.job_id);
          displayQueue({ tab, jobs, directory: '' }, { ok: 0, failed: 0, skipped_count: jobs.length });
        }
        setStatus(res.message, 'error');
        appendLog(`✗ ${res.message}`);
      }
    } catch (e) {
      setButtonRunning(tab, false);
      setStatus(String(e), 'error');
      appendLog(`✗ ${e}`);
    } finally {
      state.starting = false;
      renderBatchButtons();
    }
  }

  function setButtonRunning(tab, running) {
    state.runningTab = running ? tab : null;
    if (!running) state.cancelling = false;
    renderBatchButtons();
  }

  function renderBatchButtons() {
    document.body.classList.toggle('converting', !!state.runningTab);
    updateComponentsBadge();
    renderIntegration();
    const result = state.queue?.result;
    const finished = state.showingQueue && !!result;
    dom.btnShowQueue.classList.toggle('hidden', !state.queue || state.showingQueue);
    dom.btnShowQueue.textContent = t(result ? 'Results' : 'Queue');
    dom.btnQueueBack.classList.toggle('hidden', !finished);
    dom.btnOpenResult.classList.toggle('hidden', !finished || !result.result_path || result.cancelled);
    dom.btnOpenResultText.textContent = t(result?.result_is_dir ? 'Open folder' : 'Open file');
    dom.btnOpenResult.title = result?.result_path || '';
    for (const [tab, btn] of Object.entries({markitdown: dom.midConvertBtn, pandoc: dom.panConvertBtn, images: dom.imgExtractBtn})) {
      const active = state.runningTab === tab;
      forms[tab].list.querySelectorAll('.remove-source').forEach(button => { button.disabled = active; });
      btn.classList.toggle('hidden', finished || state.activeTab !== tab);
      btn.classList.toggle('cancel', active);
      btn.disabled = state.starting || state.cancelling;
      btn.querySelector('span').textContent = active
        ? t(state.cancelling ? 'Cancelling — waiting for current files...' : 'Cancel')
        : t(tab === 'images' ? 'Extract images' : 'Convert');
    }
  }

  // Translate UI messages again on language changes. Keep raw backend errors intact.
  let statusMessage = '';
  function setStatus(message, type = 'normal') {
    statusMessage = message;
    dom.statusDot.className = 'status-dot ' + type;
    renderStatus();
  }

  function renderStatus() {
    const text = typeof statusMessage === 'function' ? statusMessage() : statusMessage;
    dom.statusText.textContent = text;
    dom.statusText.title = text;
  }

  function resetStatus() {
    dom.logConsole.textContent = '';
    state.queue = null;
    setStatus(() => t('Processing'), 'active');
  }

  function appendLog(line) {
    const lines = dom.logConsole.textContent ? dom.logConsole.textContent.split('\n') : [];
    lines.push(line);
    if (lines.length > 500) {
      lines.splice(0, lines.length - 500);
    }
    dom.logConsole.textContent = lines.join('\n');
    dom.logConsole.scrollTop = dom.logConsole.scrollHeight;
  }

  // ------------------------------------------------------------- Modal Handlers

  function showConflictModal(conflictData) {
    dom.conflictMessageText.textContent = t(
      'Conflicting results: {n} of {total}.\nSave alongside or overwrite existing results? Jobs with the same target will receive distinct names. Source files are always protected.',
      { n: conflictData.existing_count, total: conflictData.total_count }
    );
    setStatus(() => t('Path conflict'), 'warning');
    dom.modalConflict.showModal();
  }

  dom.btnConflictCancel.onclick = () => {
    dom.modalConflict.close();
    setStatus(() => t('ℹ Conversion cancelled.'), 'normal');
  };

  dom.btnConflictOverwrite.onclick = () => {
    dom.modalConflict.close();
    startConversion('overwrite');
  };

  dom.btnConflictRename.onclick = () => {
    dom.modalConflict.close();
    startConversion('rename');
  };

  // ----------------------------------------------------------- Event Listeners

  // Tab switching
  dom.navTabs.addEventListener('click', (e) => {
    const btn = e.target.closest('.nav-tab');
    if (btn) {
      switchTab(btn.getAttribute('data-tab'));
    }
  });

  for (const button of dom.themeButtons) {
    button.onclick = async () => {
      const theme = button.dataset.setTheme;
      if (theme === state.theme) return;
      try {
        await window.pywebview.api.save_setting('ui/theme', theme);
        applyTheme(theme);
      } catch (e) { setStatus(String(e), 'error'); }
    };
  }

  // Language Menu
  function setLanguageMenu(open) {
    dom.langMenu.classList.toggle('show', open);
    dom.langBtn.setAttribute('aria-expanded', open);
  }

  dom.langBtn.onclick = (e) => {
    e.stopPropagation();
    closeRecentMenus();
    setLanguageMenu(!dom.langMenu.classList.contains('show'));
  };

  document.addEventListener('click', () => {
    setLanguageMenu(false);
    closeRecentMenus();
  });

  dom.langMenu.addEventListener('click', async (e) => {
    const btn = e.target.closest('.dropdown-item');
    if (btn) {
      const lang = btn.getAttribute('data-lang');
      try {
        const res = await window.pywebview.api.set_language(lang);
        if (res.status === 'ok') applyLanguage(lang);
      } catch (e) { setStatus(String(e), 'error'); }
    }
  });

  function setOutput(field, path) {
    field.value = path;
    field.title = path;
  }

  function closeRecentMenus() {
    for (const { recent, menu } of Object.values(forms)) {
      if (menu.contains(document.activeElement)) recent.focus();
      recent.setAttribute('aria-expanded', 'false');
      menu.classList.remove('show');
    }
  }

  for (const [tab, form] of Object.entries(forms)) {
    const picker = dom.panes[tab].querySelector('.source-picker');
    const control = name => picker.querySelector('[data-control="' + name + '"]');
    const files = control('BrowseFiles');
    const recent = control('RecentBtn');
    const menu = control('RecentMenu');
    Object.assign(form, { picker, files, recent, menu, list: control('Inputs'), revision: 0 });
    recent.setAttribute('aria-controls', menu.id);
    recent.onclick = e => {
      e.stopPropagation();
      const open = !menu.classList.contains('show');
      setLanguageMenu(false);
      closeRecentMenus();
      recent.setAttribute('aria-expanded', open);
      menu.classList.toggle('show', open);
    };
    picker.querySelector('.source-empty').onclick = () => files.click();
    files.onclick = async () => {
      const paths = await window.pywebview.api.browse_files(tab);
      if (!paths.length) return;
      const inputs = state.tabs[tab].inputs;
      if (inputs.length > 1) {
        setInputs(tab, [...new Set([...inputs, ...paths])], { keepFolder: true });
      } else {
        setInputs(tab, paths);
      }
    };
    control('BrowseFolder').onclick = async () => {
      const result = await window.pywebview.api.browse_folder(tab);
      if (result?.files?.length) setInputs(tab, result.files);
      else if (result?.folder) setStatus(() => t('No supported files found in this folder.'), 'warning');
    };
    form.browse.onclick = async () => {
      const revision = form.revision;
      const directory = tab === 'images' || state.tabs[tab].inputs.length > 1;
      const result = await window.pywebview.api.browse_output(form.field.value, directory, outputExtension(tab));
      if (result && revision === form.revision) {
        form.edited = true;
        setOutput(form.field, result);
      }
    };
    form.field.oninput = () => {
      form.edited = true;
      form.field.title = form.field.value;
    };
  }

  dom.midConvertBtn.onclick = () => startConversion('ask');
  dom.imgExtractBtn.onclick = () => startConversion('ask');

  // Pandoc Controls
  dom.panFormatSelect.onchange = (e) => {
    const ext = e.target.value;
    const changed = state.tabs.pandoc.format !== ext;
    state.tabs.pandoc.format = ext;
    togglePdfOptions(ext === 'pdf');
    if (changed && state.tabs.pandoc.inputs.length > 0) {
      setInputs('pandoc', state.tabs.pandoc.inputs, { keepFolder: true, remember: false });
    }
    savePandocSettings();
  };

  dom.panSettingsToggle.onclick = () => {
    dom.panSettingsToggle.setAttribute('aria-expanded', dom.panSettingsCard.classList.toggle('open'));
  };
  dom.panEngineSelect.onchange = () => { updatePandocOptions(); savePandocSettings(); };
  dom.midExtractImages.onchange = () => window.pywebview.api.save_setting('markitdown/extract_images', dom.midExtractImages.checked)
    .catch(e => setStatus(String(e), 'error'));
  [dom.panToc, dom.panNumberSections, dom.panHighlightSelect, dom.panMargin].forEach(el => {
    el.onchange = savePandocSettings;
  });

  let settingsUpdates = Promise.resolve();
  function savePandocSettings() {
    const snapshot = {
      format: state.tabs.pandoc.format,
      toc: dom.panToc.checked,
      number_sections: dom.panNumberSections.checked,
      highlight: dom.panHighlightSelect.value,
      engine: dom.panEngineSelect.value,
      margin: dom.panMargin.value.trim() || '2cm',
      last_preset: dom.panPresetSelect.value,
    };
    settingsUpdates = settingsUpdates.then(() => window.pywebview.api.save_pandoc_settings(snapshot))
      .catch(e => setStatus(String(e), 'error'));
    return settingsUpdates;
  }

  dom.panPresetSelect.onchange = (e) => {
    const name = e.target.value;
    state.tabs.pandoc.activePreset = name;
    updatePresetButtons();
    if (name && state.presets[name]) {
      const p = state.presets[name];
      const changed = p.format && p.format !== state.tabs.pandoc.format;
      if (p.format) {
        state.tabs.pandoc.format = p.format;
        dom.panFormatSelect.value = p.format;
        togglePdfOptions(p.format === 'pdf');
      }
      dom.panToc.checked = p.toc ?? false;
      dom.panNumberSections.checked = p.number_sections ?? false;
      dom.panHighlightSelect.value = p.highlight || '';
      if (p.engine) dom.panEngineSelect.value = p.engine === 'xelatex' ? 'latex' : p.engine;
      if (p.margin) dom.panMargin.value = p.margin;
      updatePandocOptions();
      if (changed && state.tabs.pandoc.inputs.length > 0) {
        setInputs('pandoc', state.tabs.pandoc.inputs, { keepFolder: true, remember: false });
      }
    }
    savePandocSettings();
  };

  dom.panSavePresetBtn.onclick = () => {
    dom.presetNameInput.value = '';
    dom.modalSavePreset.showModal();
  };

  dom.btnCloseSavePreset.onclick = () => dom.modalSavePreset.close();
  dom.btnDismissSavePreset.onclick = () => dom.modalSavePreset.close();

  dom.btnConfirmSavePreset.onclick = async () => {
    const name = dom.presetNameInput.value.trim();
    if (!name) return;
    const data = {
      format: state.tabs.pandoc.format,
      toc: dom.panToc.checked,
      number_sections: dom.panNumberSections.checked,
      highlight: dom.panHighlightSelect.value,
      engine: dom.panEngineSelect.value,
      margin: dom.panMargin.value.trim() || '2cm',
    };
    const res = await window.pywebview.api.save_preset(name, data);
    if (res.status === 'ok') {
      const savedName = res.name;
      state.presets[savedName] = data;
      state.tabs.pandoc.activePreset = savedName;
      renderPresets();
      dom.panPresetSelect.value = savedName;
      updatePresetButtons();
      await savePandocSettings();
      dom.modalSavePreset.close();
    } else {
      alert(res.message);
    }
  };

  dom.panDeletePresetBtn.onclick = async () => {
    const name = dom.panPresetSelect.value;
    if (!name) return;
    if (confirm(t('Delete preset «{name}»?').replace('{name}', name))) {
      const res = await window.pywebview.api.delete_preset(name);
      if (res.status === 'ok') {
        delete state.presets[name];
        state.tabs.pandoc.activePreset = '';
        dom.panPresetSelect.value = '';
        renderPresets();
      } else setStatus(res.message, 'error');
    }
  };

  dom.panConvertBtn.onclick = () => startConversion('ask');

  // Details Log toggle
  dom.btnToggleLog.onclick = () => {
    dom.btnToggleLog.setAttribute('aria-expanded', !dom.logConsoleWrap.classList.toggle('hidden'));
    if (dom.btnToggleLogArrow) {
      dom.btnToggleLogArrow.textContent = dom.logConsoleWrap.classList.contains('hidden')
        ? '▾'
        : '▴';
    }
  };

  // Log folder link
  dom.btnOpenLogFolder.onclick = () => {
    window.pywebview.api.open_log_folder();
  };

  async function openResult(path) {
    if (!path) return;
    try {
      const res = await window.pywebview.api.open_path(path);
      if (res?.status === 'error') setStatus(res.message, 'error');
    } catch (e) { setStatus(String(e), 'error'); }
  }

  dom.btnOpenResult.onclick = () => openResult(state.queue?.result?.result_path);
  dom.btnQueueBack.onclick = () => {
    switchTab(state.activeTab, false);
    forms[state.activeTab].files.focus();
  };
  dom.btnShowQueue.onclick = () => switchTab(state.queue.tab, true);

  // Components
  let componentsCheck = null;
  function refreshComponents() {
    if (componentsCheck || state.installation.active || state.installStarting || state.closing) return componentsCheck;
    state.checkError = '';
    state.components = {...state.components, checking: true};
    renderComponents();
    componentsCheck = window.pywebview.api.check_components().then(data => {
      state.components = data;
      state.installation = data.installation || {active: false, status: 'idle'};
      renderInstallation();
      if (state.installation.active) pollInstallation();
    }).catch(error => {
      state.checkError = String(error);
    }).finally(() => {
      componentsCheck = null;
      renderComponents();
    });
    return componentsCheck;
  }

  dom.btnCheckComponents.onclick = refreshComponents;
  dom.btnComponents.onclick = () => {
    switchTab('components');
    renderInstallation();
    return refreshComponents();
  };

  function renderInstallation() {
    const install = state.installation;
    const selectedButton = document.querySelector(`.component-install[data-component="${install.component}"]`);
    const row = selectedButton?.closest('.component-item');
    if (row && dom.setupProgressBox.parentElement !== row) row.append(dom.setupProgressBox);
    dom.setupProgressBox.classList.toggle('hidden', install.status === 'idle');
    document.getElementById('setupProgressBar').classList.toggle('hidden', !install.active);
    dom.setupStatusText.textContent = `${install.component || ''}: ${state.installCancelling ? t('Cancelling installation...') : (install.message || '')}`;
    document.getElementById('setupErrorText').textContent = install.error || '';
    dom.btnCancelInstall.classList.toggle('hidden', !install.active);
    dom.btnCancelInstall.disabled = state.installCancelling;
    renderIntegration();
    updateComponentsBadge();
    const phase = `${install.component}:${install.status}`;
    if (state.activeTab === 'components' && phase !== dom.setupProgressBox.dataset.phase && install.status !== 'idle') {
      dom.setupProgressBox.scrollIntoView({block: 'nearest'});
    }
    dom.setupProgressBox.dataset.phase = phase;
  }

  let installationPoll = null;
  function pollInstallation() {
    if (installationPoll || state.closing) return;
    installationPoll = setTimeout(async () => {
      installationPoll = null;
      try {
        state.installation = await window.pywebview.api.get_installation_state();
        renderInstallation();
        if (state.installation.active) pollInstallation();
        else {
          state.installCancelling = false;
          await refreshComponents();
        }
      } catch (error) {
        dom.setupStatusText.textContent = String(error);
        pollInstallation();
      }
    }, 500);
  }

  for (const button of document.querySelectorAll('.component-install')) {
    button.onclick = async () => {
      state.installStarting = true;
      renderIntegration();
      updateComponentsBadge();
      try {
        const result = await window.pywebview.api.install_component(button.dataset.component);
        if (result.status !== 'started') {
          state.installation = {status: 'error', active: false, component: button.dataset.component, error: result.message};
        } else {
          state.installation = await window.pywebview.api.get_installation_state();
          pollInstallation();
        }
      } catch (error) {
        state.installation = {status: 'error', active: false, component: button.dataset.component, error: String(error)};
      } finally {
        state.installStarting = false;
        renderInstallation();
      }
    };
  }
  dom.btnCancelInstall.onclick = async () => {
    state.installCancelling = true;
    renderInstallation();
    try { await window.pywebview.api.cancel_component_install(); }
    catch (error) { dom.setupStatusText.textContent = String(error); }
    pollInstallation();
  };

  // Explorer options are staged until Apply. Cleanup is always a separate action.
  let integration = null;
  let integrationRequest = null;
  const removal = document.getElementById('removal');
  const cleanupData = document.getElementById('cleanupData');
  const cleanupMiKTeX = document.getElementById('cleanupMiKTeX');
  const prepareRemoval = document.getElementById('btnPrepareRemoval');
  const integrationError = document.getElementById('integrationError');

  function renderIntegration() {
    const busy = !!integrationRequest;
    const dirty = integration && (dom.chkContextMenu.checked !== integration.context_menu ||
      dom.chkSendTo.checked !== integration.sendto);
    dom.chkContextMenu.disabled = dom.chkSendTo.disabled = busy || !integration;
    dom.btnApplyIntegration.disabled = dom.btnDismissIntegration.disabled = busy || !dirty;
    prepareRemoval.disabled = busy || !integration || !!state.runningTab || state.installStarting || state.installation.active;
    cleanupData.disabled = cleanupMiKTeX.disabled = busy || !integration;
    document.getElementById('removalNote').textContent = !integration ? '' : t(integration.can_cleanup_data
      ? 'Prepare for removal closes this copy, removes its Explorer shortcuts and verified private components. Unknown files are kept.'
      : 'When running from source, only Explorer shortcuts are removed.');
    const message = busy ? 'Please wait...' : integrationError.textContent ? 'Integration error'
      : dirty ? 'Unsaved changes' : 'Current user';
    serviceStatus('integrationStatus', t(message), busy ? 'active' : integrationError.textContent ? 'error' : dirty ? 'warning' : '');
  }

  function resetIntegration() {
    dom.chkContextMenu.checked = !!integration?.context_menu;
    dom.chkSendTo.checked = !!integration?.sendto;
    renderIntegration();
  }

  function requestIntegration(action) {
    if (integrationRequest || state.closing) return integrationRequest;
    integrationError.textContent = '';
    integrationRequest = action().then(async result => {
      if (result.status === 'preparing') {
        await window.pywebview.api.on_closing();
      } else if (result.status === 'error') {
        integrationError.textContent = result.message;
      } else {
        integration = {...integration, ...result};
        cleanupData.closest('label').classList.toggle('hidden', !integration.can_cleanup_data);
        cleanupMiKTeX.closest('label').classList.toggle('hidden', !integration.can_remove_miktex);
        resetIntegration();
      }
    }).catch(error => {
      integrationError.textContent = String(error);
    }).finally(() => {
      integrationRequest = null;
      renderIntegration();
      if (state.activeTab === 'integration' && integrationError.textContent) {
        integrationError.scrollIntoView({block: 'nearest'});
      }
    });
    renderIntegration();
    return integrationRequest;
  }

  dom.btnIntegration.onclick = () => {
    if (state.activeTab === 'integration' && integration) return;
    switchTab('integration');
    removal.open = false;
    cleanupData.checked = cleanupMiKTeX.checked = false;
    if (integrationRequest) return integrationRequest;
    integration = null;
    resetIntegration();
    return requestIntegration(() => window.pywebview.api.get_windows_integration());
  };
  dom.chkContextMenu.onchange = dom.chkSendTo.onchange = renderIntegration;
  dom.btnDismissIntegration.onclick = resetIntegration;
  dom.btnApplyIntegration.onclick = () => requestIntegration(() =>
    window.pywebview.api.set_windows_integration(dom.chkContextMenu.checked, dom.chkSendTo.checked));

  prepareRemoval.onclick = () => {
    const prompt = integration.can_cleanup_data
      ? t('Start cleanup with the selected options?') + '\n' + t('Cleanup report') + ' — %TEMP%\\DocForge-cleanup-*.json'
      : t('Remove Explorer shortcuts for this copy?');
    if (!confirm(prompt)) return;
    return requestIntegration(() =>
      window.pywebview.api.prepare_removal(cleanupData.checked, cleanupMiKTeX.checked));
  };

  // Preset dialog enter key
  dom.presetNameInput.addEventListener('keydown', (e) => {
    if (e.key === 'Enter') {
      e.preventDefault();
      dom.btnConfirmSavePreset.click();
    }
  });

  // Close modals on backdrop click
  [dom.modalConflict, dom.modalSavePreset].forEach((modal) => {
    if (modal) {
      modal.addEventListener('click', (e) => {
        if (e.target === modal) modal.close();
      });
    }
  });

  // Hotkeys: Ctrl+O and Ctrl+Enter (layout-independent, capture phase)
  document.addEventListener('keydown', (e) => {
    const isCtrlOrMeta = e.ctrlKey || e.metaKey;
    const isKeyO = e.code === 'KeyO' || (e.key && (e.key.toLowerCase() === 'o' || e.key.toLowerCase() === 'щ'));
    const isEnter = e.code === 'Enter' || e.code === 'NumpadEnter' || e.key === 'Enter' || e.key === 'Return';

    if (e.key === 'Escape') {
      setLanguageMenu(false);
      closeRecentMenus();
    }

    if (!forms[state.activeTab]) return;
    if (isCtrlOrMeta && isKeyO) {
      if (document.querySelector('dialog[open]')) return;
      e.preventDefault();
      e.stopPropagation();
      if (state.showingQueue) switchTab(state.activeTab, false);
      forms[state.activeTab].files.click();
    } else if (isCtrlOrMeta && isEnter) {
      const hasOpenModal = document.querySelector('dialog[open]');
      if (!hasOpenModal) {
        e.preventDefault();
        e.stopPropagation();
        startConversion('ask');
      }
    }
  }, true);

  // Drag and Drop Visual Feedback & File Handling
  window.addEventListener('dragenter', (e) => {
    e.preventDefault();
    dom.dropOverlay.classList.remove('hidden');
  });

  window.addEventListener('dragover', (e) => {
    e.preventDefault();
  });

  dom.dropOverlay.addEventListener('dragleave', (e) => {
    e.preventDefault();
    dom.dropOverlay.classList.add('hidden');
  });

  window.addEventListener('drop', (e) => {
    e.preventDefault();
    dom.dropOverlay.classList.add('hidden');
    // Paths arrive through the native DOMEventHandler registered by Python.
  });

  // -------------------------------------------------- Pywebview Callbacks API

  window.docforge = {
    prepareClose: async () => {
      state.closing = true;
      clearTimeout(installationPoll);
      await Promise.allSettled([componentsCheck, integrationRequest]);
    },

    onBatchStarted: plan => {
      state.runningTab = plan.tab;
      displayQueue(plan);
      setStatus(() => t('Processing'), 'active');
    },

    onJobStarted: ({ batch_id, job_id }) => {
      const q = state.queue;
      if (!q || q.result || q.batch_id !== batch_id) return;
      const job = q.jobs[job_id];
      if (job.status !== 'queued') return;
      job.status = 'running';
      renderJob(job);
    },

    onProgress: ({ batch_id, job, done, total }) => {
      const q = state.queue;
      if (!q || q.result || q.batch_id !== batch_id) return;
      q.jobs[job.job_id] = job;
      if (job.status === 'cancelled') q.cancelled = (q.cancelled || 0) + 1;
      q.processed = q.jobs.length - total + done - (q.cancelled || 0);
      renderJob(job);
      renderQueueSummary();
    },

    onMessage: msg => {
      appendLog(msg);
      if (!state.runningTab) setStatus(msg);
    },

    onCancelling: ({ tab, batch_id }) => {
      if (state.runningTab !== tab || state.queue?.batch_id !== batch_id) return;
      state.cancelling = true;
      renderQueueSummary();
      renderBatchButtons();
    },

    onCompleted: finishQueue,

    onIncomingFiles: ({ paths, tab }) => {
      const target = tab || (forms[state.activeTab] ? state.activeTab : 'markitdown');
      switchTab(target, false);
      setInputs(target, paths);
    },
    onIncomingFilesAvailable: receiveIncomingFiles,

  };

  // Start initialization
  init();
})();
