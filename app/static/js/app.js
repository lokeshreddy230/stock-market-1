(() => {
  const root = document.documentElement;
  if (window.ChartFinancial) {
    ['CandlestickController', 'CandlestickElement', 'OhlcController', 'OhlcElement'].forEach((name) => {
      if (window.ChartFinancial[name]) Chart.register(window.ChartFinancial[name]);
    });
  }
  const storedTheme = localStorage.getItem('stocker-theme');
  if (storedTheme === 'light' || storedTheme === 'dark') root.dataset.theme = storedTheme;

  document.querySelector('[data-theme-toggle]')?.addEventListener('click', () => {
    const next = root.dataset.theme === 'light' ? 'dark' : 'light';
    root.dataset.theme = next;
    localStorage.setItem('stocker-theme', next);
    window.dispatchEvent(new Event('stocker-theme-change'));
  });

  const menuToggle = document.querySelector('[data-menu-toggle]');
  const menu = document.querySelector('[data-menu]');
  menuToggle?.addEventListener('click', () => {
    const open = menu.classList.toggle('open');
    menuToggle.setAttribute('aria-expanded', String(open));
  });

  const colors = () => {
    const styles = getComputedStyle(root);
    return {
      green: styles.getPropertyValue('--green').trim(),
      muted: styles.getPropertyValue('--muted').trim(),
      line: styles.getPropertyValue('--line').trim(),
      surface: styles.getPropertyValue('--surface').trim(),
      text: styles.getPropertyValue('--text').trim()
    };
  };
  const readJson = (id) => {
    const node = document.getElementById(id);
    return node ? JSON.parse(node.textContent) : null;
  };
  const chartInstances = [];
  const registerChart = (chart) => chartInstances.push(chart);

  const portfolioLabels = readJson('portfolio-data');
  const portfolioValues = readJson('portfolio-values');
  const portfolioCanvas = document.getElementById('portfolioChart');
  if (portfolioCanvas && portfolioLabels?.length) {
    const palette = ['#a6e17c', '#8dc8f6', '#e4ba70', '#e982a0', '#9c99e8', '#61c5b4', '#e89067', '#a8bbc6'];
    const ctx = portfolioCanvas.getContext('2d');
    const chart = new Chart(ctx, {
      type: portfolioLabels.length > 1 ? 'doughnut' : 'bar',
      data: { labels: portfolioLabels, datasets: [{ data: portfolioValues, backgroundColor: portfolioLabels.map((_, i) => palette[i % palette.length]), borderWidth: 0, borderRadius: 4, maxBarThickness: 54 }] },
      options: { maintainAspectRatio: false, cutout: '67%', plugins: { legend: { position: 'right', labels: { color: colors().muted, usePointStyle: true, pointStyle: 'circle', boxWidth: 7, padding: 17, font: { family: 'DM Sans', size: 10 } } }, tooltip: { callbacks: { label: (context) => ` ${context.label}: $${Number(context.raw).toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })}` } } } }
    });
    registerChart(chart);
  }

  const performanceLabels = readJson('performance-labels');
  const performanceValues = readJson('performance-values');
  const performanceCanvas = document.getElementById('performanceChart');
  if (performanceCanvas && performanceLabels?.length) {
    const palette = colors();
    const context = performanceCanvas.getContext('2d');
    const gradient = context.createLinearGradient(0, 0, 0, 230);
    gradient.addColorStop(0, `${palette.green}38`);
    gradient.addColorStop(1, `${palette.green}00`);
    const chart = new Chart(context, {
      type: 'line',
      data: { labels: performanceLabels, datasets: [{ label: 'Portfolio value', data: performanceValues, borderColor: palette.green, backgroundColor: gradient, fill: true, tension: .32, pointRadius: 0, pointHoverRadius: 4, borderWidth: 2 }] },
      options: { maintainAspectRatio: false, interaction: { intersect: false, mode: 'index' }, plugins: { legend: { display: false }, tooltip: { callbacks: { label: (item) => ` $${Number(item.raw).toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })}` } } }, scales: { x: { ticks: { color: palette.muted, maxTicksLimit: 7, maxRotation: 0 }, grid: { display: false } }, y: { ticks: { color: palette.muted, maxTicksLimit: 5, callback: (value) => `$${Number(value).toLocaleString(undefined, { maximumFractionDigits: 0 })}` }, grid: { color: palette.line } } } }
    });
    registerChart(chart);
  }

  let history = readJson('market-history');
  let refreshMarketChart = null;
  const marketCanvas = document.getElementById('marketChart');
  if (marketCanvas && history?.length) {
    let mode = 'line';
    let chart;
    const makeChart = () => {
      if (chart) chart.destroy();
      const palette = colors();
      const labels = history.map((row) => row.time);
      if (mode === 'candlestick' && Chart.registry.getController('candlestick')) {
        chart = new Chart(marketCanvas, {
          type: 'candlestick',
          data: { datasets: [{ label: 'Price', data: history.map((row, index) => ({ x: index, o: row.open, h: row.high, l: row.low, c: row.close })), color: { up: '#78bf50', down: '#ef887c', unchanged: palette.muted }, borderColor: { up: '#78bf50', down: '#ef887c', unchanged: palette.muted } }] },
          options: { maintainAspectRatio: false, parsing: false, plugins: { legend: { display: false }, tooltip: { callbacks: { title: (items) => labels[items[0].dataIndex] } } }, scales: { x: { type: 'linear', ticks: { color: palette.muted, maxTicksLimit: 6, callback: (value) => labels[Math.min(Math.round(value), labels.length - 1)] }, grid: { display: false } }, y: { ticks: { color: palette.muted, callback: (value) => `$${value}` }, grid: { color: palette.line } } } }
        });
      } else {
        chart = new Chart(marketCanvas, {
          type: 'line',
          data: { labels, datasets: [{ label: 'Close', data: history.map((row) => row.close), borderColor: palette.green, backgroundColor: `${palette.green}20`, fill: true, tension: .35, pointRadius: 0, pointHoverRadius: 4, borderWidth: 2 }] },
          options: { maintainAspectRatio: false, interaction: { intersect: false, mode: 'index' }, plugins: { legend: { display: false } }, scales: { x: { ticks: { color: palette.muted, maxTicksLimit: 7, maxRotation: 0 }, grid: { display: false } }, y: { ticks: { color: palette.muted, maxTicksLimit: 5, callback: (value) => `$${Number(value).toFixed(0)}` }, grid: { color: palette.line } } } }
        });
      }
    };
    makeChart();
    refreshMarketChart = makeChart;
    document.querySelectorAll('[data-chart-mode]').forEach((button) => button.addEventListener('click', () => {
      mode = button.dataset.chartMode;
      document.querySelectorAll('[data-chart-mode]').forEach((item) => item.classList.toggle('active', item === button));
      makeChart();
    }));
    window.addEventListener('stocker-theme-change', makeChart);
  }

  const marketRefresh = document.querySelector('[data-market-refresh]');
  if (marketRefresh) {
    const priceNode = marketRefresh.querySelector('[data-quote-price]');
    const changeNode = marketRefresh.querySelector('[data-quote-change]');
    const sourceNode = marketRefresh.querySelector('[data-market-source]');
    const historySourceNode = document.querySelector('[data-history-source]');
    const historyNode = document.getElementById('market-history');
    const refreshMarket = async () => {
      try {
        const response = await fetch(marketRefresh.dataset.refreshUrl, { headers: { Accept: 'application/json' } });
        if (!response.ok) throw new Error('Market data refresh failed.');
        const data = await response.json();
        if (data.quote && priceNode) {
          priceNode.textContent = Number(data.quote.price).toLocaleString('en-US', { style: 'currency', currency: 'USD' });
          changeNode.textContent = `${Number(data.quote.change).toFixed(2)} (${Number(data.quote.change_pct).toFixed(2)}%) today`;
          changeNode.classList.toggle('positive', Number(data.quote.change_pct) >= 0);
          changeNode.classList.toggle('negative', Number(data.quote.change_pct) < 0);
          sourceNode.textContent = data.quote.data_source || (data.quote.live ? 'Finnhub (may be delayed)' : 'Illustrative demo data');
        }
        if (Array.isArray(data.history) && data.history.length && historyNode) {
          history = data.history;
          historyNode.textContent = JSON.stringify(history);
          if (historySourceNode) {
            historySourceNode.textContent = history.every((row) => row.live) ? 'Finnhub history (may be delayed)' : 'Illustrative historical series · Demo mode';
          }
          if (refreshMarketChart) refreshMarketChart();
        }
      } catch (error) {
        if (sourceNode) sourceNode.textContent = 'Refresh unavailable; showing last received data';
      }
    };
    window.setInterval(refreshMarket, 60000);
  }

  const tradeForm = document.querySelector('[data-trade-form]');
  if (tradeForm) {
    const select = tradeForm.querySelector('[data-stock-select]');
    const quantity = tradeForm.querySelector('[data-quantity]');
    const quote = tradeForm.querySelector('.trade-quote');
    const quoteText = quote.querySelector('strong');
    const total = tradeForm.querySelector('[data-order-total]');
    const updateEstimate = () => {
      const price = Number(quote.dataset.quotePrice || 0);
      const shares = Number(quantity.value || 0);
      total.textContent = price > 0 && shares > 0 ? (price * shares).toLocaleString('en-US', { style: 'currency', currency: 'USD' }) : '—';
    };
    select.addEventListener('change', () => {
      const url = new URL(window.location.href);
      url.searchParams.set('symbol', select.value);
      window.location.href = url;
    });
    quantity.addEventListener('input', updateEstimate);
    updateEstimate();
  }
})();
