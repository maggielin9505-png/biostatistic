(() => {
  const $ = (selector) => document.querySelector(selector);
  const $$ = (selector) => Array.from(document.querySelectorAll(selector));
  const fileInput = $("#file-input");
  const magicEffects = $("#magic-effects");
  const sessionId = localStorage.getItem("biostat-session") || createSessionId();
  localStorage.setItem("biostat-session", sessionId);
  const landing = $("#landing");
  const appShell = $("#app-shell");
  let latestData = null;
  let fieldTypes = new Map();
  let analysisCache = createAnalysisCache();
  let chartUrl = null;
  let smartChartUrl = null;
  let smartChartSpec = null;
  let smartAnalysisSequence = 0;
  let landingTimer = null;
  let tactileTimer = null;

  function createSessionId() {
    return window.crypto && crypto.randomUUID
      ? crypto.randomUUID()
      : `session-${Date.now()}-${Math.random().toString(16).slice(2)}`;
  }

  function createAnalysisCache() {
    return {
      automatic: null,
      descriptive: null,
      manualTests: [],
      survival: [],
      correlation: null,
      selected: { automatic: true, descriptive: true, correlation: true },
      charts: [],
    };
  }

  function renderTemporaryResults() {
    const target = $("#temporary-results");
    target.replaceChildren();
    const records = [
      ...(analysisCache.automatic
        ? [{
          name: "自動檢定與探索結果",
          selected: analysisCache.selected.automatic,
          setSelected: (value) => { analysisCache.selected.automatic = value; },
        }]
        : []),
      ...(analysisCache.descriptive
        ? [{
          name: "描述統計",
          selected: analysisCache.selected.descriptive,
          setSelected: (value) => { analysisCache.selected.descriptive = value; },
        }]
        : []),
      ...(analysisCache.correlation
        ? [{
          name: "相關分析",
          selected: analysisCache.selected.correlation,
          setSelected: (value) => { analysisCache.selected.correlation = value; },
        }]
        : []),
      ...analysisCache.manualTests.map((item) => ({
        name: `假設檢定：${item.name}`,
        selected: item.selected !== false,
        setSelected: (value) => { item.selected = value; },
      })),
      ...analysisCache.survival.map((item) => ({
        name: item.name,
        selected: item.selected !== false,
        setSelected: (value) => { item.selected = value; },
      })),
      ...analysisCache.charts.map((item) => ({
        name: `圖表：${item.title}${item.caption ? `（${item.caption}）` : ""}`,
        selected: item.selected !== false,
        setSelected: (value) => { item.selected = value; },
      })),
    ];
    if (!records.length) {
      const empty = document.createElement("div");
      empty.className = "empty-state";
      empty.textContent = "尚無暫存分析結果或圖表。";
      target.append(empty);
      return;
    }
    records.forEach(({ name, selected, setSelected }) => {
      const label = document.createElement("label");
      label.className = "temporary-result-item";
      const checkbox = document.createElement("input");
      checkbox.type = "checkbox";
      checkbox.checked = selected;
      checkbox.addEventListener("change", () => { setSelected(checkbox.checked); });
      label.append(checkbox, document.createTextNode(name));
      target.append(label);
    });
  }

  function storeChart(title, caption, blob, key = null) {
    const chart = key
      ? analysisCache.charts.find((item) => item.key === key)
      : null;
    const item = chart || { key, selected: true };
    item.title = title;
    item.caption = caption;
    item.blob = blob;
    if (!chart) analysisCache.charts.push(item);
    renderTemporaryResults();
    return item;
  }

  function escapeHtml(value) {
    return String(value ?? "").replace(/[&<>"']/g, (character) => ({
      "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
    })[character]);
  }

  function displayValue(value) {
    if (value === null || value === undefined || value === "") return "—";
    if (typeof value === "number") {
      if (Number.isInteger(value)) return String(value);
      const formatted = value.toPrecision(5);
      const [mantissa, exponent] = formatted.split("e");
      const trimmedMantissa = mantissa.replace(/\.?0+$/, "");
      return exponent === undefined ? trimmedMantissa : `${trimmedMantissa}e${exponent}`;
    }
    return String(value);
  }

  function notify(message, success = false) {
    const notice = $("#notice");
    notice.textContent = message;
    notice.classList.toggle("success", success);
    notice.hidden = false;
    window.clearTimeout(notify.timeout);
    notify.timeout = window.setTimeout(() => { notice.hidden = true; }, success ? 3500 : 6500);
  }

  async function api(url, options = {}) {
    const response = await fetch(url, options);
    const contentType = response.headers.get("content-type") || "";
    const result = contentType.includes("application/json") ? await response.json() : await response.blob();
    if (!response.ok) throw new Error(result.error || `伺服器回應 ${response.status}`);
    return result;
  }

  function jsonOptions(body) {
    return { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) };
  }

  function blobToDataUrl(blob) {
    return new Promise((resolve, reject) => {
      const reader = new FileReader();
      reader.onload = () => resolve(reader.result);
      reader.onerror = () => reject(new Error("無法讀取圖表影像，請重新產生圖表後再匯出。"));
      reader.readAsDataURL(blob);
    });
  }

  function showWorkspace() {
    window.clearTimeout(landingTimer);
    landing.classList.add("landing-exit");
    landingTimer = window.setTimeout(() => {
      landing.hidden = true;
      landing.classList.remove("landing-exit");
      appShell.hidden = false;
      appShell.classList.add("workspace-enter");
      window.setTimeout(() => appShell.classList.remove("workspace-enter"), 450);
    }, 420);
  }

  function showLanding() {
    window.clearTimeout(landingTimer);
    appShell.hidden = true;
    landing.hidden = false;
    landing.classList.remove("landing-exit");
    window.scrollTo({ top: 0, behavior: "smooth" });
  }

  function spawnMagicEffect(x, y) {
    const burst = document.createElement("span");
    burst.className = "magic-burst";
    burst.style.left = `${x}px`;
    burst.style.top = `${y}px`;
    const particles = [
      ["✦", -24, -23],
      ["✧", 25, -19],
      ["♫", 32, 7],
      ["✧", 15, 30],
      ["✦", -30, 12],
    ];
    particles.forEach(([symbol, xOffset, yOffset], index) => {
      const particle = document.createElement("span");
      particle.className = `magic-particle magic-particle-${index + 1}`;
      particle.textContent = symbol;
      particle.style.setProperty("--spark-x", `${xOffset}px`);
      particle.style.setProperty("--spark-y", `${yOffset}px`);
      burst.append(particle);
    });
    magicEffects.append(burst);
    window.setTimeout(() => burst.remove(), 750);
  }

  function tactileFeedback(target, event) {
    if (typeof navigator.vibrate === "function") navigator.vibrate(10);

    const matchedControl = target instanceof Element
      ? target.closest("button, a, input, select, summary, [role='button'], .file-button")
      : null;
    const control = matchedControl?.closest(".file-button") || matchedControl;
    if (control) {
      control.classList.remove("tactile-press");
      void control.offsetWidth;
      control.classList.add("tactile-press");
      window.setTimeout(() => control.classList.remove("tactile-press"), 180);
    }

    document.body.classList.remove("tactile-flash");
    void document.body.offsetWidth;
    document.body.classList.add("tactile-flash");
    window.clearTimeout(tactileTimer);
    tactileTimer = window.setTimeout(() => document.body.classList.remove("tactile-flash"), 180);

    const bounds = control?.getBoundingClientRect();
    const x = event.type === "pointerdown"
      ? event.clientX
      : bounds ? bounds.left + bounds.width / 2 : window.innerWidth / 2;
    const y = event.type === "pointerdown"
      ? event.clientY
      : bounds ? bounds.top + bounds.height / 2 : window.innerHeight / 2;
    spawnMagicEffect(x, y);
  }

  document.addEventListener("keydown", (event) => {
    if (!event.repeat && !event.ctrlKey && !event.metaKey && !event.altKey) {
      tactileFeedback(event.target, event);
    }
  });
  document.addEventListener("pointerdown", (event) => {
    if (event.target instanceof Element
      && event.target.closest("button, a, input, select, summary, [role='button'], .file-button")) {
      tactileFeedback(event.target, event);
    }
  }, { passive: true });

  $("#enter-workspace").addEventListener("click", showWorkspace);
  $("#return-home").addEventListener("click", showLanding);

  function renderTable(container, rows, columns) {
    if (!rows || rows.length === 0) {
      container.innerHTML = '<div class="empty-state">沒有可顯示的資料。</div>';
      return;
    }
    const keys = columns || Object.keys(rows[0]);
    container.innerHTML = `<table><thead><tr>${keys.map((key) => `<th>${escapeHtml(key)}</th>`).join("")}</tr></thead><tbody>${
      rows.map((row) => `<tr>${keys.map((key) => `<td>${escapeHtml(displayValue(row[key]))}</td>`).join("")}</tr>`).join("")
    }</tbody></table>`;
  }

  function renderMatrix(container, matrix) {
    const rows = matrix.index.map((name, rowIndex) => {
      const row = { 變項: name };
      matrix.columns.forEach((column, colIndex) => { row[column] = matrix.data[rowIndex][colIndex]; });
      return row;
    });
    renderTable(container, rows);
  }

  function resultMetrics(result, labels) {
    return `<div class="result-grid">${labels.map(([key, label]) =>
      `<div class="result-box"><span>${escapeHtml(label)}</span><strong>${escapeHtml(displayValue(result[key]))}</strong></div>`
    ).join("")}</div>`;
  }

  function significance(pvalue) {
    const numericPvalue = Number(pvalue);
    if (!Number.isFinite(numericPvalue)) {
      return '<div class="result-note">無法計算有效 p 值，請檢查有效樣本數與資料條件。</div>';
    }
    return `<div class="result-note">${numericPvalue < 0.05
      ? "在 α = 0.05 下，結果達統計顯著。"
      : "在 α = 0.05 下，結果未達統計顯著。"} 請搭配研究設計及檢定假設解讀。</div>`;
  }

  function setOptions(element, values, placeholder, preserve = false) {
    const previous = preserve ? Array.from(element.selectedOptions).map((option) => option.value) : [];
    const multiple = element.multiple;
    element.replaceChildren();
    if (!multiple && placeholder) {
      const option = document.createElement("option");
      option.value = "";
      option.textContent = placeholder;
      element.append(option);
    }
    values.forEach((value) => {
      const option = document.createElement("option");
      option.value = String(value);
      const type = fieldTypes.get(option.value);
      option.textContent = type ? `${value}（${type}）` : String(value);
      option.selected = previous.includes(option.value);
      element.append(option);
    });
    if (!multiple && !element.value && values.length) element.selectedIndex = placeholder ? 1 : 0;
    if (multiple) syncMultiSelect(element);
  }

  function syncMultiSelect(select) {
    const list = select.nextElementSibling;
    if (!list || !list.classList.contains("multi-select-options")) return;
    list.replaceChildren();
    Array.from(select.options).forEach((option) => {
      const row = document.createElement("div");
      row.className = "multi-select-option";
      const checkbox = document.createElement("input");
      checkbox.type = "checkbox";
      checkbox.checked = option.selected;
      checkbox.setAttribute("aria-label", `${select.dataset.label || "選項"}：${option.textContent}`);
      const text = document.createElement("span");
      text.textContent = option.textContent;
      text.addEventListener("click", () => checkbox.click());
      checkbox.addEventListener("change", () => {
        option.selected = checkbox.checked;
        select.dispatchEvent(new Event("change", { bubbles: true }));
      });
      row.append(checkbox, text);
      list.append(row);
    });
  }

  function initializeMultiSelects() {
    $$("select[multiple]").forEach((select) => {
      const parentLabel = select.closest("label");
      const labelText = parentLabel
        ? Array.from(parentLabel.childNodes)
          .filter((node) => node.nodeType === Node.TEXT_NODE)
          .map((node) => node.textContent.trim())
          .join(" ")
          .trim()
        : "選項";
      select.dataset.label = labelText;
      select.classList.add("multi-select-source");
      const list = document.createElement("div");
      list.className = "multi-select-options";
      list.setAttribute("role", "group");
      list.setAttribute("aria-label", labelText);
      select.insertAdjacentElement("afterend", list);
      syncMultiSelect(select);
    });
  }

  initializeMultiSelects();

  function selectedValues(element) {
    return Array.from(element.selectedOptions).map((option) => option.value);
  }

  function selectDefaults(element, count) {
    if (selectedValues(element).length) return;
    Array.from(element.options).slice(0, count).forEach((option) => { option.selected = true; });
    syncMultiSelect(element);
  }

  function updateGroupChoices(groupId, groupsId) {
    if (!latestData) return;
    const group = $(groupId).value;
    const column = latestData.column_names.indexOf(group);
    if (column < 0) return setOptions($(groupsId), []);
    const groups = [...new Set(latestData.preview.map((row) => row[group]).filter((value) => value !== null).map(String))];
    setOptions($(groupsId), groups, null, true);
    if (!selectedValues($(groupsId)).length) {
      Array.from($(groupsId).options).slice(0, 2).forEach((option) => { option.selected = true; });
      syncMultiSelect($(groupsId));
    }
  }

  function updateBinaryEncodingFields() {
    const categories = latestData ? latestData.binary_categories : {};
    const columnSelect = $("#binary-source-column");
    setOptions(columnSelect, Object.keys(categories), "選擇二元類別欄位", true);
    const levels = columnSelect.value ? categories[columnSelect.value] : [];
    setOptions($("#binary-event-value"), levels, "選擇事件類別");
    setOptions($("#binary-censor-value"), levels, "選擇設限類別");
    $("#binary-event-value").selectedIndex = 0;
    $("#binary-censor-value").selectedIndex = 0;
    updateBinaryEncodingButton();
  }

  function updateBinaryEncodingButton() {
    $("#encode-event-button").disabled = !$("#binary-source-column").value
      || !$("#binary-event-value").value
      || !$("#binary-censor-value").value
      || $("#binary-event-value").value === $("#binary-censor-value").value;
  }

  function updateMethodFields(selectId, formId) {
    const method = $(selectId).value;
    $$(`#${formId} .test-method-fields`).forEach((element) => {
      element.hidden = element.dataset.method !== method;
    });
  }

  function updateTwoWayFactors(changedId) {
    const first = $("#two-way-factor-a").value;
    const second = $("#two-way-factor-b").value;
    if (first !== second) return;
    const replacement = latestData.categorical_columns.find((column) => column !== $(changedId).value);
    if (replacement) {
      $(`#${changedId === "two-way-factor-a" ? "two-way-factor-b" : "two-way-factor-a"}`).value = replacement;
    }
  }

  function updateSurvivalFields() {
    if (!latestData) return;
    setOptions(
      $("#survival-time"),
      latestData.numeric_columns,
      "選擇生存時間欄位",
      true,
    );
    const timeColumn = $("#survival-time").value;
    setOptions(
      $("#survival-event"),
      latestData.event_columns.filter((column) => column !== timeColumn),
      "先於資料整理編碼為 0／1",
      true,
    );
    const selectedEvent = $("#survival-event").value;
    setOptions(
      $("#survival-group"),
      [
        "不分組",
        ...latestData.column_names.filter(
          (column) => column !== timeColumn && column !== selectedEvent,
        ),
      ],
      null,
      true,
    );
    setOptions(
      $("#survival-covariates"),
      latestData.column_names.filter(
        (column) => column !== timeColumn && column !== selectedEvent,
      ),
      null,
      true,
    );
    $("#survival-event").disabled = latestData.event_columns.length === 0;
  }

  function setPreferredOption(selector, preferred) {
    const select = $(selector);
    if (Array.from(select.options).some((option) => option.value === preferred)) {
      select.value = preferred;
    }
  }

  function populateFields(info) {
    const categorical = info.categorical_columns;
    const numeric = info.numeric_columns;
    const all = info.column_names;
    const binaryColumns = Object.keys(info.binary_categories || {});
    const eventColumns = new Set(info.event_columns || []);
    fieldTypes = new Map([
      ...all.map((column) => {
        if (eventColumns.has(column)) return [column, "二元狀態（0／1）"];
        if (binaryColumns.includes(column)) return [column, "二元類別（需編碼）"];
        return [column, numeric.includes(column) ? "數值／尺度型" : "類別／文字型"];
      }),
    ]);
    for (const id of [
      "#independent-group",
      "#oneway-group",
      "#two-way-factor-a",
      "#two-way-factor-b",
      "#ancova-group",
      "#mann-whitney-group",
      "#kruskal-group",
    ]) {
      setOptions($(id), categorical, "選擇分組欄位");
    }
    for (const id of [
      "#one-sample-values",
      "#independent-values",
      "#paired-t-columns",
      "#oneway-values",
      "#two-way-values",
      "#ancova-values",
      "#ancova-covariates",
      "#repeated-anova-columns",
      "#mann-whitney-values",
      "#wilcoxon-columns",
      "#sign-test-columns",
      "#kruskal-values",
      "#friedman-columns",
    ]) {
      setOptions($(id), numeric, null, true);
    }
    setOptions($("#correlation-columns"), numeric, null, true);
    setOptions($("#chi-square-columns"), categorical, null, true);
    updateSurvivalFields();
    setOptions($("#survival-median-marker"), numeric, "選擇 mRNA 表現量欄位", true);
    setOptions($("#survival-median-time"), numeric, "選擇 Overall Survival 時間", true);
    setOptions($("#survival-median-event"), info.event_columns || [], "選擇 Overall Survival 事件狀態", true);
    setPreferredOption("#survival-median-marker", "MSLN");
    setPreferredOption("#survival-median-time", "Overall Survival (Months)");
    setPreferredOption("#survival-median-event", "Overall Survival Status");
    setOptions($("#chart-x"), numeric.length ? numeric : all, "選擇欄位");
    setOptions($("#chart-y"), numeric, "選擇欄位");
    setOptions($("#chart-hue"), ["不分組", ...categorical], null);
    setOptions($("#clean-columns"), all, null, true);
    updateBinaryEncodingFields();
    selectDefaults($("#one-sample-values"), 1);
    selectDefaults($("#independent-values"), 1);
    selectDefaults($("#paired-t-columns"), 2);
    selectDefaults($("#oneway-values"), 1);
    selectDefaults($("#two-way-values"), 1);
    selectDefaults($("#ancova-values"), 1);
    if (!selectedValues($("#ancova-covariates")).length) {
      const outcome = selectedValues($("#ancova-values"))[0];
      const covariate = numeric.find((column) => column !== outcome);
      if (covariate) {
        Array.from($("#ancova-covariates").options).forEach((option) => {
          option.selected = option.value === covariate;
        });
        syncMultiSelect($("#ancova-covariates"));
      }
    }
    selectDefaults($("#repeated-anova-columns"), 2);
    selectDefaults($("#mann-whitney-values"), 1);
    selectDefaults($("#wilcoxon-columns"), 2);
    selectDefaults($("#sign-test-columns"), 2);
    selectDefaults($("#kruskal-values"), 1);
    selectDefaults($("#friedman-columns"), 3);
    selectDefaults($("#chi-square-columns"), 2);
    selectDefaults($("#correlation-columns"), numeric.length);
    for (const [groupId, groupsId] of [
      ["#independent-group", "#independent-groups"],
      ["#mann-whitney-group", "#mann-whitney-groups"],
    ]) {
      updateGroupChoices(groupId, groupsId);
    }
    if (categorical.length > 1 && $("#two-way-factor-a").value === $("#two-way-factor-b").value) {
      $("#two-way-factor-b").value = categorical[1];
    }
    updateChartFields();
    $("#chart-x-label").value = $("#chart-x").value;
    $("#chart-y-label").value = $("#chart-y").value;
  }

  function renderDataset(info) {
    latestData = info;
    analysisCache = createAnalysisCache();
    $("#survival-results").replaceChildren();
    $("#msln-survival-results").replaceChildren();
    $("#export-median-survival-report").disabled = true;
    renderTemporaryResults();
    $("#data-content").hidden = false;
    $("#export-report").disabled = false;
    $("#report-status").textContent = "已載入資料，可選擇輸出內容並產生交接報告。";
    $("#dataset-indicator").textContent = `${info.rows.toLocaleString()} 列 · ${info.columns} 欄`;
    $("#dataset-indicator").classList.add("loaded");
    $("#dataset-metrics").innerHTML = [
      ["資料列數", info.rows.toLocaleString(), "sage"],
      ["欄位數", info.columns, "blue"],
      ["缺失儲存格", info.missing.reduce((sum, item) => sum + item.count, 0).toLocaleString(), "rose"],
    ].map(([label, value, tone]) => `<div class="metric-card ${tone}"><span>${label}</span><strong>${value}</strong></div>`).join("");
    if (!info.missing.length) {
      $("#missing-table").innerHTML = '<div class="empty-state">目前資料沒有辨識到缺失值。</div>';
    } else {
      renderTable($("#missing-table"), info.missing.map((item) => ({
        欄位: item.column, 缺失數: item.count, "缺失比例 (%)": item.percent,
      })));
    }
    renderTable($("#preview-table"), info.preview, info.column_names);
    $("#download-data").href = `/api/data/${encodeURIComponent(sessionId)}/download`;
    populateFields(info);
    $("#smart-analysis-card").hidden = false;
    runSmartAnalysis();
  }

  async function runSmartAnalysis() {
    const sequence = ++smartAnalysisSequence;
    const refreshButton = $("#smart-analysis-refresh");
    const status = $("#smart-analysis-status");
    const results = $("#smart-analysis-results");
    const chartImage = $("#smart-chart-image");
    refreshButton.disabled = true;
    status.hidden = false;
    status.textContent = "正在自動檢視欄位、選擇可用分析並產生摘要…";
    results.hidden = true;
    smartChartSpec = null;
    if (smartChartUrl) URL.revokeObjectURL(smartChartUrl);
    smartChartUrl = null;
    chartImage.hidden = true;
    chartImage.removeAttribute("src");
    $("#smart-chart-description").textContent = "";
    $("#smart-chart-status").textContent = "";
    $("#smart-chart-edit").disabled = true;

    try {
      const analysis = await api("/api/analysis/automatic", jsonOptions({ session_id: sessionId }));
      if (sequence !== smartAnalysisSequence) return;
      analysisCache.automatic = analysis;
      renderTemporaryResults();

      renderTable($("#smart-numeric-summary"), analysis.numeric_summary);
      renderTable($("#smart-categorical-summary"), analysis.categorical_summary);
      renderTable($("#smart-test-results"), analysis.tests);
      $("#smart-analysis-cautions").textContent = analysis.cautions.join(" ");
      results.hidden = false;
      status.textContent = `分析完成：已自動執行 ${analysis.tests.length} 項適用分析。`;

      smartChartSpec = analysis.chart;
      const chartImage = $("#smart-chart-image");
      const chartStatus = $("#smart-chart-status");
      const editButton = $("#smart-chart-edit");
      if (!smartChartSpec) {
        chartImage.hidden = true;
        editButton.disabled = true;
        chartStatus.textContent = "目前資料欄位不足以自動產生合適圖表；可前往繪圖區自行選擇。";
        return analysis;
      }

      $("#smart-chart-description").textContent = smartChartSpec.description;
      chartStatus.textContent = "正在產生圖表…";
      editButton.disabled = true;
      try {
        const chart = await api("/api/plot", jsonOptions({
          session_id: sessionId,
          ...smartChartSpec,
          palette: "deep",
          font_family: $("#chart-font").value,
          format: "png",
        }));
        if (sequence !== smartAnalysisSequence) return;
        if (smartChartUrl) URL.revokeObjectURL(smartChartUrl);
        smartChartUrl = URL.createObjectURL(chart);
        storeChart(
          smartChartSpec.title,
          smartChartSpec.description,
          chart,
          "automatic-analysis",
        );
        chartImage.src = smartChartUrl;
        chartImage.hidden = false;
        chartStatus.textContent = "";
        editButton.disabled = false;
      } catch (error) {
        if (sequence !== smartAnalysisSequence) return;
        chartImage.hidden = true;
        chartStatus.textContent = `自動圖表未能產生：${error.message}`;
      }
    } catch (error) {
      if (sequence !== smartAnalysisSequence) return;
      status.textContent = `自動分析失敗：${error.message}`;
      return null;
    } finally {
      if (sequence === smartAnalysisSequence) refreshButton.disabled = false;
    }
    return analysisCache.automatic;
  }

  $("#smart-analysis-refresh").addEventListener("click", runSmartAnalysis);
  $("#smart-chart-edit").addEventListener("click", () => {
    if (!smartChartSpec) return;
    $("#chart-type").value = smartChartSpec.chart_type;
    updateChartFields();
    if (smartChartSpec.x) $("#chart-x").value = smartChartSpec.x;
    if (smartChartSpec.y) $("#chart-y").value = smartChartSpec.y;
    if (smartChartSpec.columns) {
      const selectedColumns = new Set(smartChartSpec.columns);
      Array.from($("#chart-columns").options).forEach((option) => {
        option.selected = selectedColumns.has(option.value);
      });
      syncMultiSelect($("#chart-columns"));
    }
    $("#chart-title").value = smartChartSpec.title;
    $("#chart-x-label").value = smartChartSpec.x_label || "";
    $("#chart-y-label").value = smartChartSpec.y_label || "";
    $(".settings-details").open = true;
    $(".nav-link[data-panel='charts-panel']").click();
    $("#chart-type").scrollIntoView({ behavior: "smooth", block: "center" });
    notify("已帶入自動分析的圖表設定，可再調整外觀與座標軸。", true);
  });

  async function loadWorkbookSheets(file) {
    const formData = new FormData();
    formData.append("file", file);
    const result = await api("/api/workbook/sheets", { method: "POST", body: formData });
    const sheetRow = $("#sheet-row");
    sheetRow.hidden = !result.sheets.length;
    if (result.sheets.length) setOptions($("#sheet-select"), result.sheets, null);
  }

  fileInput.addEventListener("change", async () => {
    const file = fileInput.files[0];
    $("#upload-filename").textContent = file ? file.name : "尚未選擇檔案";
    $("#upload-button").disabled = !file;
    $("#sheet-row").hidden = true;
    if (file && /\.(xlsx|xls)$/i.test(file.name)) {
      try { await loadWorkbookSheets(file); } catch (error) { notify(error.message); }
    }
  });

  $("#upload-button").addEventListener("click", async () => {
    const file = fileInput.files[0];
    if (!file) return;
    const formData = new FormData();
    formData.append("file", file);
    formData.append("session_id", sessionId);
    if (!$("#sheet-row").hidden) formData.append("sheet", $("#sheet-select").value);
    $("#upload-button").disabled = true;
    try {
      const info = await api("/api/data", { method: "POST", body: formData });
      localStorage.setItem("biostat-session", info.session_id);
      renderDataset(info);
      notify("資料載入完成。", true);
    } catch (error) { notify(error.message); } finally { $("#upload-button").disabled = false; }
  });

  $("#example-button").addEventListener("click", async () => {
    try {
      const info = await api("/api/example", jsonOptions({ session_id: sessionId }));
      renderDataset(info);
      notify("範例資料已載入。", true);
    } catch (error) { notify(error.message); }
  });

  for (const [buttonId, sample, label] of [
    ["#patient-original-example-button", "original", "病患原始資料（含缺失值）"],
    ["#patient-cleaned-example-button", "cleaned", "刪除 NA 後資料"],
  ]) {
    const button = $(buttonId);
    if (!button) continue;
    button.addEventListener("click", async () => {
      button.disabled = true;
      try {
        const info = await api("/api/example/patient-data", jsonOptions({
          session_id: sessionId,
          sample,
        }));
        renderDataset(info);
        const missingCells = info.missing.reduce((total, item) => total + item.count, 0);
        notify(
          missingCells
            ? `${label}已從本機載入；仍有 ${missingCells} 個缺失儲存格，請先查看缺失值檢查。`
            : `${label}已從本機載入，未辨識到缺失值。`,
          true,
        );
      } catch (error) {
        notify(error.message);
      } finally {
        button.disabled = false;
      }
    });
  }

  $("#clean-method").addEventListener("change", () => {
    const method = $("#clean-method").value;
    $("#constant-wrap").hidden = method !== "constant";
    const labels = {
      drop_rows: ["判斷缺失值的欄位", "只要所選欄位有缺失，就刪除該列；其他欄位的缺失不會影響。"],
      drop_columns: ["檢查欄位", "只會刪除所選欄位中含缺失值的欄位。"],
    };
    const [label, help] = labels[method] || ["套用欄位", "不選欄位代表套用所有欄位。可直接勾選不同欄位。"];
    $("#clean-columns-label").firstChild.textContent = `${label} `;
    $("#clean-columns-help").textContent = help;
  });

  $("#clean-button").addEventListener("click", async () => {
    try {
      const method = $("#clean-method").value;
      const previousRows = latestData.rows;
      const previousColumns = latestData.columns;
      const info = await api("/api/data/clean", jsonOptions({
        session_id: sessionId,
        method,
        columns: selectedValues($("#clean-columns")),
        value: $("#constant-value").value,
      }));
      renderDataset({ ...latestData, ...info });
      if (method === "drop_rows" || method === "drop_columns") {
        notify(
          `處理完成：移除 ${previousRows - info.rows} 列、${previousColumns - info.columns} 欄；目前資料為 ${info.rows} 列 × ${info.columns} 欄。`,
          true,
        );
      } else {
        notify(`處理完成：目前資料為 ${info.rows} 列 × ${info.columns} 欄。`, true);
      }
    } catch (error) { notify(error.message); }
  });

  $("#parametric-method").addEventListener("change", () => {
    updateMethodFields("#parametric-method", "parametric-form");
  });
  $("#nonparametric-method").addEventListener("change", () => {
    updateMethodFields("#nonparametric-method", "nonparametric-form");
  });
  $("#independent-group").addEventListener("change", () => {
    updateGroupChoices("#independent-group", "#independent-groups");
  });
  $("#mann-whitney-group").addEventListener("change", () => {
    updateGroupChoices("#mann-whitney-group", "#mann-whitney-groups");
  });
  $("#survival-time").addEventListener("change", updateSurvivalFields);
  $("#survival-event").addEventListener("change", updateSurvivalFields);
  $("#binary-source-column").addEventListener("change", updateBinaryEncodingFields);
  ["#binary-event-value", "#binary-censor-value"].forEach((selector) => {
    $(selector).addEventListener("change", updateBinaryEncodingButton);
  });
  $("#encode-event-button").addEventListener("click", async (event) => {
    const button = event.currentTarget;
    button.disabled = true;
    try {
      const info = await api("/api/data/encode-event", jsonOptions({
        session_id: sessionId,
        column: $("#binary-source-column").value,
        event_value: $("#binary-event-value").value,
        censored_value: $("#binary-censor-value").value,
      }));
      renderDataset(info);
      notify("事件狀態已轉換：1＝事件發生／死亡，0＝設限。", true);
    } catch (error) {
      notify(error.message);
      updateBinaryEncodingFields();
    }
  });
  $("#two-way-factor-a").addEventListener("change", () => updateTwoWayFactors("two-way-factor-a"));
  $("#two-way-factor-b").addEventListener("change", () => updateTwoWayFactors("two-way-factor-b"));
  updateMethodFields("#parametric-method", "parametric-form");
  updateMethodFields("#nonparametric-method", "nonparametric-form");
  $$(".subnav-button").forEach((button) => button.addEventListener("click", () => {
    $$(".subnav-button").forEach((item) => item.classList.toggle("active", item === button));
    $$(".test-form").forEach((form) => form.classList.toggle("active-test", form.id === button.dataset.test));
  }));
  $$(".nav-link").forEach((button) => button.addEventListener("click", () => {
    $$(".nav-link").forEach((item) => item.classList.toggle("active", item === button));
    $$(".panel").forEach((panel) => panel.classList.toggle("active-panel", panel.id === button.dataset.panel));
    $("#breadcrumb-current").textContent = button.textContent.trim().replace(/^\d+\s*/, "");
  }));

  async function runAnalysis(analysis, overrides = {}) {
    const body = { session_id: sessionId, ...overrides };
    if (analysis === "descriptive") {
      const result = await api(`/api/analysis/${analysis}`, jsonOptions(body));
      analysisCache.descriptive = result;
      renderTemporaryResults();
      const target = $("#descriptive-results");
      target.replaceChildren();
      if (result.numeric.length) {
        target.insertAdjacentHTML("beforeend", '<div class="result-section"><h3>數值欄位</h3></div>');
        renderTable(target.lastElementChild, result.numeric);
      }
      result.categorical.forEach((entry) => {
        const section = document.createElement("div");
        section.className = "result-section";
        const heading = document.createElement("h3");
        heading.textContent = entry.column;
        const table = document.createElement("div");
        table.className = "table-wrap";
        section.append(heading, table);
        target.append(section);
        renderTable(table, entry.summary);
      });
      if (!result.numeric.length && !result.categorical.length) target.innerHTML = '<div class="empty-state">沒有可分析的欄位。</div>';
      return result;
    }

    if (analysis === "correlation") {
      body.method = body.method || $("#correlation-method").value;
      body.columns = body.columns || selectedValues($("#correlation-columns"));
      if (body.columns.length < 2) throw new Error("相關分析至少需要選擇兩個數值欄位。");
      const result = await api(`/api/analysis/${analysis}`, jsonOptions(body));
      analysisCache.correlation = result;
      renderTemporaryResults();
      const target = $("#correlation-results");
      target.innerHTML = '<div class="result-section"><h3>相關係數矩陣</h3><div class="table-wrap" id="correlation-matrix"></div></div><div class="result-section"><h3>成對檢定</h3><div class="table-wrap" id="correlation-tests"></div></div><div class="result-note">p 值為未校正的成對檢定結果；大量比較時請考慮多重比較校正。</div>';
      renderMatrix($("#correlation-matrix"), result.matrix);
      renderTable($("#correlation-tests"), result.tests);
      return result;
    }
    throw new Error("不支援的分析項目。");
  }

  function makePairRequests(endpoint, label, columns, alternative, extraBody = {}) {
    if (columns.length < 2) throw new Error("至少需要選擇兩個測量欄位。");
    const requests = [];
    for (let first = 0; first < columns.length; first += 1) {
      for (let second = first + 1; second < columns.length; second += 1) {
        requests.push({
          endpoint,
          name: `${label}：${columns[first]} × ${columns[second]}`,
          body: {
            session_id: sessionId,
            first: columns[first],
            second: columns[second],
            alternative,
            ...extraBody,
          },
        });
      }
    }
    return requests;
  }

  function buildTestRequests(family) {
    const requests = [];
    if (family === "categorical") {
      const columns = selectedValues($("#chi-square-columns"));
      if (columns.length < 2) throw new Error("卡方檢定請至少選擇兩個類別欄位。");
      for (let first = 0; first < columns.length; first += 1) {
        for (let second = first + 1; second < columns.length; second += 1) {
          requests.push({
            endpoint: "chi-square",
            name: `卡方獨立性檢定：${columns[first]} × ${columns[second]}`,
            body: {
              session_id: sessionId,
              first: columns[first],
              second: columns[second],
              correction: $("#chi-square-correction").checked,
            },
          });
        }
      }
      return requests;
    }
    if (family === "parametric") {
      const method = $("#parametric-method").value;
      if (method === "one-sample-t") {
        const values = selectedValues($("#one-sample-values"));
        if (!values.length) throw new Error("請選擇至少一個數值欄位。");
        const populationMean = Number($("#one-sample-mean").value);
        if (!Number.isFinite(populationMean)) throw new Error("請輸入有效的假設母體平均數。");
        values.forEach((value) => requests.push({
          endpoint: "one-sample-t",
          name: `單一樣本 t 檢定：${value}（母體平均數 ${populationMean}）`,
          body: {
            session_id: sessionId,
            value,
            population_mean: populationMean,
            alternative: $("#one-sample-alternative").value,
          },
        }));
      } else if (method === "independent-t") {
        const group = $("#independent-group").value;
        const groups = selectedValues($("#independent-groups"));
        const values = selectedValues($("#independent-values"));
        if (groups.length !== 2) throw new Error("獨立樣本 t 檢定請選擇兩個比較組別。");
        if (!values.length) throw new Error("請至少選擇一個數值結果欄位。");
        values.forEach((value) => requests.push({
          endpoint: "t-test",
          name: `獨立樣本 t 檢定：${group}（${groups.join("、")}）× ${value}`,
          body: {
            session_id: sessionId,
            test_type: "independent",
            group,
            groups,
            value,
            equal_var: $("#independent-equal-var").checked,
          },
        }));
      } else if (method === "paired-t") {
        return makePairRequests(
          "t-test",
          "成對樣本 t 檢定",
          selectedValues($("#paired-t-columns")),
          $("#paired-t-alternative").value,
          { test_type: "paired" },
        );
      } else if (method === "one-way-anova") {
        const group = $("#oneway-group").value;
        const values = selectedValues($("#oneway-values"));
        if (!values.length) throw new Error("請至少選擇一個數值結果欄位。");
        values.forEach((value) => requests.push({
          endpoint: "anova",
          name: `One-way ANOVA：${group} × ${value}`,
          body: {
            session_id: sessionId,
            group,
            value,
            equal_var: $("#oneway-equal-var").checked,
          },
        }));
      } else if (method === "two-way-anova") {
        const factorA = $("#two-way-factor-a").value;
        const factorB = $("#two-way-factor-b").value;
        const values = selectedValues($("#two-way-values"));
        if (factorA === factorB) throw new Error("請選擇兩個不同的分類因子。");
        if (!values.length) throw new Error("請至少選擇一個數值結果欄位。");
        values.forEach((value) => requests.push({
          endpoint: "two-way-anova",
          name: `Two-way ANOVA：${factorA} × ${factorB} → ${value}`,
          body: { session_id: sessionId, factor_a: factorA, factor_b: factorB, value },
        }));
      } else if (method === "ancova") {
        const group = $("#ancova-group").value;
        const values = selectedValues($("#ancova-values"));
        const covariates = selectedValues($("#ancova-covariates"));
        if (!values.length) throw new Error("請至少選擇一個數值結果欄位。");
        if (!covariates.length) throw new Error("ANCOVA 至少需要選擇一個數值共變數。");
        values.forEach((value) => requests.push({
          endpoint: "ancova",
          name: `ANCOVA：${group} × ${value}（調整 ${covariates.join("、")}）`,
          body: { session_id: sessionId, group, value, covariates },
        }));
      } else {
        const columns = selectedValues($("#repeated-anova-columns"));
        if (columns.length < 2) throw new Error("重複量數 ANOVA 至少需要兩個測量欄位。");
        requests.push({
          endpoint: "repeated-anova",
          name: `重複量數 ANOVA：${columns.join(" × ")}`,
          body: { session_id: sessionId, columns },
        });
      }
      return requests;
    }

    const method = $("#nonparametric-method").value;
    if (method === "mann-whitney") {
      const group = $("#mann-whitney-group").value;
      const groups = selectedValues($("#mann-whitney-groups"));
      const values = selectedValues($("#mann-whitney-values"));
      if (groups.length !== 2) throw new Error("Mann–Whitney U 檢定請選擇兩個比較組別。");
      if (!values.length) throw new Error("請至少選擇一個數值結果欄位。");
      values.forEach((value) => requests.push({
        endpoint: "mann-whitney",
        name: `Mann–Whitney U：${group}（${groups.join("、")}）× ${value}`,
        body: {
          session_id: sessionId,
          group,
          groups,
          value,
          alternative: $("#mann-whitney-alternative").value,
        },
      }));
    } else if (method === "wilcoxon" || method === "sign-test") {
      const label = method === "wilcoxon" ? "Wilcoxon 符號等級檢定" : "Sign test";
      return makePairRequests(
        method,
        label,
        selectedValues($(`#${method}-columns`)),
        $(`#${method}-alternative`).value,
      );
    } else if (method === "kruskal-wallis") {
      const group = $("#kruskal-group").value;
      const values = selectedValues($("#kruskal-values"));
      if (!values.length) throw new Error("請至少選擇一個數值結果欄位。");
      values.forEach((value) => requests.push({
        endpoint: "kruskal-wallis",
        name: `Kruskal–Wallis H：${group} × ${value}`,
        body: { session_id: sessionId, group, value },
      }));
    } else {
      const columns = selectedValues($("#friedman-columns"));
      if (columns.length < 3) throw new Error("Friedman 檢定至少需要三個重複測量欄位。");
      requests.push({
        endpoint: "friedman",
        name: `Friedman 檢定：${columns.join(" × ")}`,
        body: { session_id: sessionId, columns },
      });
    }
    return requests;
  }

  async function runTestFamily(family, button) {
    button.disabled = true;
    try {
      const requests = buildTestRequests(family);
      const entries = [];
      for (const item of requests) {
        try {
          const result = await api(`/api/analysis/${item.endpoint}`, jsonOptions(item.body));
          entries.push({ ...item, result });
          analysisCache.manualTests = analysisCache.manualTests.filter((test) => test.name !== item.name);
          analysisCache.manualTests.push({ name: item.name, result, selected: true });
        } catch (error) {
          entries.push({ ...item, error: error.message });
        }
      }
      renderManualTestResults(family, entries);
      renderTemporaryResults();
      const failures = entries.filter((entry) => entry.error).length;
      notify(
        failures
          ? `完成 ${entries.length - failures} 項分析；${failures} 項無法執行，請查看結果提示。`
          : `已完成 ${entries.length} 項分析。`,
        failures === 0,
      );
    } catch (error) {
      notify(error.message);
    } finally {
      button.disabled = false;
    }
  }

  function renderSurvivalResult(item) {
    const result = item.result;
    const target = result.median_split ? $("#msln-survival-results") : $("#survival-results");
    const section = document.createElement("section");
    section.className = "result-section";
    const heading = document.createElement("h3");
    heading.textContent = item.name;
    section.append(heading);
    section.insertAdjacentHTML(
      "beforeend",
      resultMetrics(result, [
        ["n", "有效樣本數"],
        ["events", "事件數"],
        ["censored", "設限數"],
      ]),
    );

    if (result.median_split) {
      const split = result.median_split;
      const splitTable = document.createElement("div");
      splitTable.className = "table-wrap";
      section.append(splitTable);
      renderTable(splitTable, [
        { 指標: "表現量欄位", 數值: split.marker_column },
        { 指標: "中位數切點", 數值: split.median },
        { 指標: "分群規則", 數值: split.tie_rule },
        { 指標: split.low_group, 數值: split.low_n },
        { 指標: split.high_group, 數值: split.high_n },
        { 指標: "中位數同值筆數", 數值: split.ties_at_median },
        { 指標: "排除樣本數", 數值: split.n_excluded },
      ], ["指標", "數值"]);
      if (split.group_summary && split.group_summary.length) {
        const groupSummary = document.createElement("div");
        groupSummary.className = "table-wrap";
        section.append(groupSummary);
        renderTable(groupSummary, split.group_summary);
      }
    }

    if (result.logrank) {
      const logrankHeading = document.createElement("h4");
      logrankHeading.textContent = "Log-Rank 檢定（組別整體比較）";
      section.append(logrankHeading);
      const logrankTable = document.createElement("div");
      logrankTable.className = "table-wrap";
      section.append(logrankTable);
      renderTable(logrankTable, [{
        統計量: result.logrank.statistic,
        自由度: result.logrank.df,
        "p 值": result.logrank.pvalue,
        組別: result.logrank.groups.join("、"),
      }], ["統計量", "自由度", "p 值", "組別"]);
      section.insertAdjacentHTML("beforeend", significance(result.logrank.pvalue));
    }

    if (result.cox) {
      const coxHeading = document.createElement("h4");
      coxHeading.textContent = "Cox 比例風險回歸";
      section.append(coxHeading);
      const coxTable = document.createElement("div");
      coxTable.className = "table-wrap";
      section.append(coxTable);
      renderTable(coxTable, result.cox.coefficients, [
        "共變數",
        "迴歸係數",
        "標準誤",
        "風險比 HR",
        "HR 95% CI 下限",
        "HR 95% CI 上限",
        "p 值",
      ]);
      const coxNote = document.createElement("div");
      coxNote.className = "result-note";
      const references = Object.entries(result.cox.reference_categories || {})
        .map(([column, value]) => `${column}=${value}`)
        .join("、");
      coxNote.textContent = `Cox 模型有效樣本 ${result.cox.n}，事件 ${result.cox.events}；採用 ${result.cox.ties} ties。${references ? `類別參照組：${references}。` : ""}HR 大於 1 表示較高的瞬時事件風險；比例風險假設需另行檢查。`;
      section.append(coxNote);
    }

    result.km_curves.forEach((curve) => {
      const curveHeading = document.createElement("h4");
      curveHeading.textContent = `Kaplan–Meier 曲線：${curve.group}`;
      section.append(curveHeading);
      const curveTable = document.createElement("div");
      curveTable.className = "table-wrap";
      section.append(curveTable);
      renderTable(curveTable, curve.curve, [
        "時間",
        "風險集人數",
        "事件數",
        "設限數",
        "存活率",
        "95% CI 下限",
        "95% CI 上限",
      ]);
    });

    const plot = document.createElement("img");
    plot.className = "survival-plot";
    plot.alt = "Kaplan–Meier 存活曲線及 95% 信賴區間";
    plot.src = result.plot;
    section.append(plot);
    const download = document.createElement("a");
    download.className = "button button-outline";
    download.href = result.plot;
    download.download = "kaplan-meier-survival.png";
    download.textContent = "下載 Kaplan–Meier 圖（PNG）";
    section.append(download);
    if (result.forest_plot) {
      const forestHeading = document.createElement("h4");
      forestHeading.textContent = "Univariate Cox Regression Forest Plot";
      section.append(forestHeading);
      const forest = document.createElement("img");
      forest.className = "survival-plot";
      forest.alt = "Cox 單變項回歸風險比及 95% 信賴區間森林圖";
      forest.src = result.forest_plot;
      section.append(forest);
      const forestDownload = document.createElement("a");
      forestDownload.className = "button button-outline";
      forestDownload.href = result.forest_plot;
      forestDownload.download = "cox-msln-forest-plot.png";
      forestDownload.textContent = "下載 Cox Forest Plot（PNG）";
      section.append(forestDownload);
    }
    const note = document.createElement("div");
    note.className = "result-note";
    note.textContent = result.note;
    section.append(note);
    target.prepend(section);
  }

  $("#run-median-survival").addEventListener("click", async (event) => {
    const button = event.currentTarget;
    button.disabled = true;
    try {
      const marker = $("#survival-median-marker").value;
      const time = $("#survival-median-time").value;
      const eventColumn = $("#survival-median-event").value;
      if (!marker || !time || !eventColumn) {
        throw new Error("請選擇 MSLN 表現量、Overall Survival 時間及二元事件欄位。");
      }
      const result = await api("/api/analysis/survival-median-split", jsonOptions({
        session_id: sessionId,
        marker,
        time,
        event: eventColumn,
      }));
      const item = {
        name: `${marker} 中位數分群 Overall Survival（低表現為參考組）`,
        result,
        selected: true,
      };
      analysisCache.survival.unshift(item);
      renderSurvivalResult(item);
      renderTemporaryResults();
      $("#export-median-survival-report").disabled = false;
      notify("MSLN 中位數分群、Kaplan–Meier、Log-Rank、單變項 Cox 與 Forest Plot 已完成。", true);
    } catch (error) {
      notify(error.message);
    } finally {
      button.disabled = false;
    }
  });

  $("#export-median-survival-report").addEventListener("click", async (event) => {
    const button = event.currentTarget;
    button.disabled = true;
    try {
      const item = analysisCache.survival.find((result) => result.result.median_split);
      if (!item) throw new Error("請先完成 MSLN 中位數分群存活分析。");
      const report = await api("/api/report/export", jsonOptions({
        session_id: sessionId,
        format: "docx",
        title: "MSLN 中位數分群 Overall Survival 生統分析交接報告",
        source: latestData.source,
        sections: ["survival"],
        results: { survival: [item] },
      }));
      const url = URL.createObjectURL(report);
      const anchor = document.createElement("a");
      anchor.href = url;
      anchor.download = "MSLN_OS_Biostatistics_Handoff_Report.docx";
      anchor.click();
      window.setTimeout(() => URL.revokeObjectURL(url), 1000);
      notify("MSLN 生統分析 Word 交接報告已下載。", true);
    } catch (error) {
      notify(error.message);
    } finally {
      button.disabled = false;
    }
  });

  $("#run-survival").addEventListener("click", async (event) => {
    const button = event.currentTarget;
    button.disabled = true;
    try {
      const time = $("#survival-time").value;
      const eventColumn = $("#survival-event").value;
      if (!time || !eventColumn) throw new Error("請選擇生存時間與事件狀態欄位。");
      if (time === eventColumn) throw new Error("生存時間與事件狀態必須使用不同欄位。");
      const group = $("#survival-group").value;
      const covariates = selectedValues($("#survival-covariates"));
      const result = await api("/api/analysis/survival", jsonOptions({
        session_id: sessionId,
        time,
        event: eventColumn,
        group: group === "不分組" ? null : group,
        covariates,
      }));
      const item = {
        name: `存活分析：${time}（事件欄位 ${eventColumn}${group !== "不分組" ? `；分組 ${group}` : ""}）`,
        result,
        selected: true,
      };
      analysisCache.survival.unshift(item);
      renderSurvivalResult(item);
      renderTemporaryResults();
      notify("存活分析完成，結果已暫存。", true);
    } catch (error) {
      notify(error.message);
    } finally {
      button.disabled = false;
    }
  });

  $("#run-parametric").addEventListener("click", (event) => {
    runTestFamily("parametric", event.currentTarget);
  });
  $("#run-nonparametric").addEventListener("click", (event) => {
    runTestFamily("nonparametric", event.currentTarget);
  });
  $("#run-chi-square").addEventListener("click", (event) => {
    runTestFamily("categorical", event.currentTarget);
  });

  function renderManualTestResults(family, entries) {
    const target = $(`#${family}-results`);
    target.replaceChildren();
    entries.forEach((entry) => {
      const section = document.createElement("div");
      section.className = "result-section";
      const heading = document.createElement("h3");
      heading.textContent = entry.name;
      section.append(heading);
      if (entry.error) {
        const error = document.createElement("div");
        error.className = "result-note";
        error.textContent = `此項無法執行：${entry.error}`;
        section.append(error);
      } else {
        const result = entry.result;
        if (result.effects) {
          const table = document.createElement("div");
          table.className = "table-wrap";
          section.append(table);
          renderTable(table, result.effects);
          result.effects.forEach((effect) => {
            const note = document.createElement("div");
            note.className = "result-note";
            const pvalue = Number(effect["p 值"]);
            note.textContent = Number.isFinite(pvalue)
              ? `${effect["效應"]}：${pvalue < 0.05 ? "在 α = 0.05 下達統計顯著" : "在 α = 0.05 下未達統計顯著"}；請搭配研究設計與效果量解讀。`
              : `${effect["效應"]}：無法計算有效 p 值，請檢查資料條件。`;
            section.append(note);
          });
        } else {
          const metrics = [
            ["statistic", "檢定統計量"],
            ["df", "自由度"],
            ["pvalue", "p 值"],
          ];
          if (Object.prototype.hasOwnProperty.call(result, "cramers_v")) {
            metrics.push(["cramers_v", "Cramér's V"]);
          }
          section.insertAdjacentHTML(
            "beforeend",
            resultMetrics(result, metrics) + significance(result.pvalue),
          );
        }
        if (result.observed && result.expected) {
          for (const [headingText, matrix] of [
            ["觀察次數", result.observed],
            ["期望次數", result.expected],
          ]) {
            const matrixSection = document.createElement("div");
            matrixSection.className = "result-section";
            const matrixHeading = document.createElement("h4");
            matrixHeading.textContent = headingText;
            const table = document.createElement("div");
            table.className = "table-wrap";
            matrixSection.append(matrixHeading, table);
            section.append(matrixSection);
            renderMatrix(table, matrix);
          }
          const minimumExpected = result.expected.data.reduce(
            (minimum, row) => row.reduce((rowMinimum, value) => Math.min(rowMinimum, value), minimum),
            Number.POSITIVE_INFINITY,
          );
          const assumption = document.createElement("div");
          assumption.className = "result-note";
          assumption.textContent = minimumExpected < 5
            ? `期望次數最小值為 ${displayValue(minimumExpected)}；部分期望次數小於 5，請審慎評估卡方近似是否適用。`
            : `期望次數最小值為 ${displayValue(minimumExpected)}。`;
          section.append(assumption);
        }
        if (entry.endpoint === "t-test" || entry.endpoint === "one-sample-t") {
          const note = document.createElement("div");
          note.className = "result-note";
          note.textContent = `平均差：${displayValue(result.mean_difference)} · 有效樣本數：${displayValue(result.n ?? `${result.n1}、${result.n2}`)}`;
          section.append(note);
        }
        if (result.group_summary) {
          const summary = document.createElement("div");
          summary.className = "result-section";
          summary.innerHTML = "<h3>各組摘要</h3><div class=\"table-wrap\"></div>";
          section.append(summary);
          renderTable(summary.querySelector(".table-wrap"), result.group_summary);
        }
        if (result.note) {
          const note = document.createElement("div");
          note.className = "result-note";
          note.textContent = result.note;
          section.append(note);
        }
      }
      target.append(section);
    });
    if (entries.length > 1) {
      const note = document.createElement("div");
      note.className = "result-note";
      note.textContent = "多項檢定的 p 值未進行多重比較校正，請審慎解讀。";
      target.append(note);
    }
  }

  $$("[data-analysis]").forEach((button) => button.addEventListener("click", async () => {
    button.disabled = true;
    try { await runAnalysis(button.dataset.analysis); } catch (error) { notify(error.message); } finally { button.disabled = false; }
  }));

  $("#tests-auto-button").addEventListener("click", async (event) => {
    const button = event.currentTarget;
    button.disabled = true;
    try {
      const analysis = analysisCache.automatic || await runSmartAnalysis();
      if (!analysis) throw new Error("自動分析尚未完成，請稍後再試。");
      const tests = analysis.tests.filter((item) => item["分析方法"] !== "Pearson 相關");
      renderTable($("#tests-auto-table"), tests);
      $("#tests-auto-cautions").textContent = analysis.cautions.join(" ");
      $("#tests-auto-results").hidden = false;
      notify(`已自動完成 ${tests.length} 項適用的假設檢定。`, true);
    } catch (error) {
      notify(error.message);
    } finally {
      button.disabled = false;
    }
  });

  $("#correlation-auto-button").addEventListener("click", async (event) => {
    const button = event.currentTarget;
    button.disabled = true;
    try {
      if (!latestData) throw new Error("請先載入資料。");
      $("#correlation-method").value = "pearson";
      await runAnalysis("correlation", {
        method: "pearson",
        columns: latestData.numeric_columns,
      });
      notify("已使用所有數值欄位自動完成 Pearson 相關分析。", true);
    } catch (error) {
      notify(error.message);
    } finally {
      button.disabled = false;
    }
  });

  $("#chart-auto-button").addEventListener("click", async (event) => {
    const button = event.currentTarget;
    button.disabled = true;
    try {
      if (!latestData) throw new Error("請先載入資料。");
      const analysis = analysisCache.automatic || await runSmartAnalysis();
      if (!analysis) throw new Error("自動分析尚未完成，請稍後再試。");
      const spec = analysis.chart;
      if (!spec) throw new Error("目前欄位不足以自動選擇合適圖表，請使用下方設定手動選擇。");
      $("#chart-type").value = spec.chart_type;
      updateChartFields();
      if (spec.x) $("#chart-x").value = spec.x;
      if (spec.y) $("#chart-y").value = spec.y;
      if (spec.columns) {
        const selectedColumns = new Set(spec.columns);
        Array.from($("#chart-columns").options).forEach((option) => {
          option.selected = selectedColumns.has(option.value);
        });
        syncMultiSelect($("#chart-columns"));
      }
      $("#chart-title").value = spec.title;
      $("#chart-x-label").value = spec.x_label || "";
      $("#chart-y-label").value = spec.y_label || "";
      $("#chart-palette").value = "deep";
      $(".settings-details").open = true;
      $("#render-chart").click();
    } catch (error) {
      notify(error.message);
    } finally {
      button.disabled = false;
    }
  });

  function updateChartFields() {
    const chartType = $("#chart-type").value;
    const heatmap = chartType === "heatmap";
    const histogram = chartType === "histogram";
    const countPlot = chartType === "count";
    const regression = chartType === "regression";
    $("#chart-x-wrap").hidden = heatmap;
    $("#chart-y-wrap").hidden = heatmap || histogram || countPlot;
    $("#chart-hue-wrap").hidden = heatmap || regression;
    $("#chart-columns-wrap").hidden = !heatmap;
    $("#chart-bins-wrap").hidden = !histogram;
    $("#chart-kde-wrap").hidden = !histogram;
    if (!latestData) return;
    const numeric = latestData.numeric_columns;
    const categorical = latestData.categorical_columns;
    const categoryPlot = ["strip", "swarm", "box", "violin", "boxen", "point", "bar", "count"].includes(chartType);
    const xOptions = categoryPlot && categorical.length ? categorical : numeric;
    const previousX = $("#chart-x").value;
    const previousY = $("#chart-y").value;
    setOptions($("#chart-x"), chartType === "heatmap" ? [] : xOptions, "選擇欄位");
    setOptions($("#chart-y"), numeric, "選擇數值欄位");
    setOptions($("#chart-columns"), numeric, null, true);
    if (heatmap && !selectedValues($("#chart-columns")).length) {
      Array.from($("#chart-columns").options).slice(0, 12).forEach((option) => { option.selected = true; });
      syncMultiSelect($("#chart-columns"));
    }
    if (xOptions.includes(previousX)) $("#chart-x").value = previousX;
    if (numeric.includes(previousY) && previousY !== $("#chart-x").value) $("#chart-y").value = previousY;
    if (!histogram && !countPlot && !heatmap && $("#chart-y").value === $("#chart-x").value) {
      const alternativeY = numeric.find((column) => column !== $("#chart-x").value);
      if (alternativeY) $("#chart-y").value = alternativeY;
    }
    const hueOptions = categorical.filter((column) => column !== $("#chart-x").value);
    setOptions($("#chart-hue"), ["不分組", ...hueOptions], null);
  }

  $("#chart-type").addEventListener("change", updateChartFields);
  $("#chart-x").addEventListener("change", () => {
    if (!latestData) return;
    const hueOptions = latestData.categorical_columns.filter((column) => column !== $("#chart-x").value);
    setOptions($("#chart-hue"), ["不分組", ...hueOptions], null);
    $("#chart-x-label").value = $("#chart-x").value;
    if ($("#chart-y").value === $("#chart-x").value && latestData.numeric_columns.length > 1) {
      $("#chart-y").value = latestData.numeric_columns.find((column) => column !== $("#chart-x").value);
    }
  });
  $("#chart-y").addEventListener("change", () => { $("#chart-y-label").value = $("#chart-y").value; });
  $("#custom-colors-toggle").addEventListener("change", () => {
    $("#custom-colors").hidden = !$("#custom-colors-toggle").checked;
  });

  function optionalNumber(id) {
    const value = $(id).value;
    return value === "" ? null : Number(value);
  }

  $("#render-chart").addEventListener("click", async () => {
    const button = $("#render-chart");
    button.disabled = true;
    try {
      const colors = $("#custom-colors-toggle").checked
        ? $$("#custom-colors input[type=color]").map((input) => input.value) : null;
      const body = {
        session_id: sessionId,
        chart_type: $("#chart-type").value,
        columns: $("#chart-type").value === "heatmap" ? selectedValues($("#chart-columns")) : null,
        x: $("#chart-x").value,
        y: $("#chart-y").value,
        hue: $("#chart-type").value === "regression" || $("#chart-hue").value === "不分組"
          ? null
          : $("#chart-hue").value,
        palette: $("#chart-palette").value,
        colors,
        title: $("#chart-title").value,
        x_label: $("#chart-x-label").value,
        y_label: $("#chart-y-label").value,
        font_family: $("#chart-font").value,
        font_size: Number($("#chart-font-size").value),
        width: Number($("#chart-width").value),
        height: Number($("#chart-height").value),
        rotation: Number($("#chart-rotation").value),
        x_min: optionalNumber("#chart-x-min"),
        x_max: optionalNumber("#chart-x-max"),
        x_step: optionalNumber("#chart-x-step"),
        y_min: optionalNumber("#chart-y-min"),
        y_max: optionalNumber("#chart-y-max"),
        y_step: optionalNumber("#chart-y-step"),
        bins: Number($("#chart-bins").value),
        kde: $("#chart-kde").checked,
        format: "png",
      };
      const blob = await api("/api/plot", jsonOptions(body));
      storeChart(
        body.title || "分析圖表",
        `${body.chart_type} ・ ${body.x || (body.columns || []).join("、")}`,
        blob,
      );
      if (chartUrl) URL.revokeObjectURL(chartUrl);
      chartUrl = URL.createObjectURL(blob);
      $("#chart-image").src = chartUrl;
      $("#download-png").href = chartUrl;
      $("#download-svg").href = chartUrl;
      $("#chart-result").hidden = false;
      $("#download-png").onclick = async (event) => {
        event.preventDefault();
        await downloadChart({ ...body, format: "png" }, "biostat_plot.png");
      };
      $("#download-svg").onclick = async (event) => {
        event.preventDefault();
        await downloadChart({ ...body, format: "svg" }, "biostat_plot.svg");
      };
      notify("圖表已產生，可下載 PNG 或 SVG。", true);
    } catch (error) { notify(error.message); } finally { button.disabled = false; }
  });

  async function downloadChart(body, filename) {
    try {
      const blob = await api("/api/plot", jsonOptions(body));
      const url = URL.createObjectURL(blob);
      const anchor = document.createElement("a");
      anchor.href = url;
      anchor.download = filename;
      anchor.click();
      URL.revokeObjectURL(url);
    } catch (error) { notify(error.message); }
  }

  function selectedReportSections() {
    return $$("input[name='report-section']:checked").map((input) => input.value);
  }

  function updateReportButton() {
    $("#export-report").disabled = !latestData || selectedReportSections().length === 0;
  }

  $("#report-select-all").addEventListener("click", () => {
    $$("input[name='report-section']").forEach((input) => { input.checked = true; });
    updateReportButton();
  });
  $("#report-select-none").addEventListener("click", () => {
    $$("input[name='report-section']").forEach((input) => { input.checked = false; });
    updateReportButton();
  });
  $$("input[name='report-section']").forEach((input) => {
    input.addEventListener("change", updateReportButton);
  });

  $("#export-report").addEventListener("click", async (event) => {
    const button = event.currentTarget;
    const status = $("#report-status");
    const sections = selectedReportSections();
    button.disabled = true;
    status.textContent = "正在整理所選結果並產生交接報告…";
    try {
      if (!latestData) throw new Error("請先載入資料。");
      if (!sections.length) throw new Error("請至少選擇一項報告內容。");

      if (
        (sections.includes("automatic") || (sections.includes("charts") && !analysisCache.charts.length))
        && !analysisCache.automatic
      ) {
        const analysis = await runSmartAnalysis();
        if (!analysis) throw new Error("自動分析未能完成，請確認資料後重試。");
      }
      if (
        sections.includes("charts")
        && !analysisCache.charts.length
        && analysisCache.automatic
        && analysisCache.automatic.chart
      ) {
        const spec = analysisCache.automatic.chart;
        const blob = await api("/api/plot", jsonOptions({
          session_id: sessionId,
          ...spec,
          palette: "deep",
          font_family: $("#chart-font").value,
          format: "png",
        }));
        storeChart(spec.title, spec.description, blob, "automatic-analysis");
      }
      if (sections.includes("descriptive") && !analysisCache.descriptive) {
        await runAnalysis("descriptive");
      }
      if (sections.includes("correlation") && !analysisCache.correlation) {
        if (latestData.numeric_columns.length >= 2) {
          await runAnalysis("correlation", {
            method: "pearson",
            columns: latestData.numeric_columns,
          });
        } else {
          analysisCache.correlation = {
            matrix: null,
            tests: [],
            note: "至少需要兩個數值欄位才能執行相關分析。",
          };
        }
      }

      const charts = sections.includes("charts")
        ? await Promise.all(
          analysisCache.charts
            .filter((chart) => chart.selected)
            .map(async (chart) => ({
              title: chart.title,
              caption: chart.caption,
              image: await blobToDataUrl(chart.blob),
            })),
        )
        : [];
      const format = $("#report-format").value;
      const report = await api("/api/report/export", jsonOptions({
        session_id: sessionId,
        format,
        title: $("#report-title").value,
        source: latestData.source,
        sections,
        results: {
          automatic: analysisCache.selected.automatic ? analysisCache.automatic : null,
          descriptive: analysisCache.selected.descriptive ? analysisCache.descriptive : null,
          manual_tests: sections.includes("manual_tests")
            ? analysisCache.manualTests.filter((item) => item.selected)
            : [],
          survival: sections.includes("survival")
            ? analysisCache.survival.filter((item) => item.selected)
            : [],
          correlation: analysisCache.selected.correlation ? analysisCache.correlation : null,
          charts,
        },
      }));
      const url = URL.createObjectURL(report);
      const anchor = document.createElement("a");
      anchor.href = url;
      anchor.download = `DoReMiSo_交接報告.${format}`;
      anchor.click();
      window.setTimeout(() => URL.revokeObjectURL(url), 1000);
      status.textContent = `交接報告已產生（${format.toUpperCase()}），包含 ${sections.length} 個所選項目。`;
      notify("交接報告已下載。", true);
    } catch (error) {
      status.textContent = `報告產生失敗：${error.message}`;
      notify(error.message);
    } finally {
      button.disabled = false;
      updateReportButton();
    }
  });
})();
