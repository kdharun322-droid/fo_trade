import React, { useEffect, useState } from 'react';
import axios from 'axios';
import Dashboard from './Dashboard';
import OptionsScalper from './OptionsScalper';
import PaperTradingDashboard from './PaperTradingDashboard';
import BacktestDashboard from './BacktestDashboard';
import LiveTradingDashboard from './LiveTradingDashboard';
import Portfolio from './Portfolio';
import SettingsDashboard from './SettingsDashboard';

const navigation = [
  { id: 'scalper', label: 'Minute desk', icon: '⌁' },
  { id: 'market', label: 'Market room', icon: '◉' },
  { id: 'paper', label: 'Paper book', icon: '◳' },
  { id: 'backtest', label: 'Backtest', icon: '⎙' },
  { id: 'live', label: 'Live orders', icon: '▲' },
  { id: 'portfolio', label: 'Portfolio', icon: '◆' },
  { id: 'settings', label: 'Preferences', icon: '⚙' },
];

// Before 09:15 the clock would read "375 min to close", which is true and
// useless: it looks like a running session on a screen showing yesterday.
function marketLabel(health) {
  const phase = health?.market_phase;
  if (phase === 'pre-open') return 'Pre-open · opens 09:15';
  if (phase === 'before') return 'Market closed · opens 09:15';
  if (phase === 'closed') return 'Market closed';
  const left = health?.minutes_to_close;
  return left ? `${left} min to close` : 'Market closed';
}

export default function App() {
  const [activeTab, setActiveTab] = useState('scalper');
  const [menuOpen, setMenuOpen] = useState(false);
  const [health, setHealth] = useState(null);
  const [chartTarget, setChartTarget] = useState(null);

  useEffect(() => {
    const ping = () => axios.get('http://localhost:5001/api/health')
      .then((response) => setHealth(response.data))
      .catch(() => setHealth(null));
    ping();
    const timer = window.setInterval(ping, 30000);
    return () => window.clearInterval(timer);
  }, []);

  const selectTab = (tab) => {
    setActiveTab(tab);
    setMenuOpen(false);
  };

  const openIndex = (symbol) => {
    selectTab('market');
    setChartTarget({ symbol, requestedAt: Date.now() });
  };

  const online = Boolean(health);

  return (
    <div className="trade-app">
      <aside className={`side-rail ${menuOpen ? 'side-rail-open' : ''}`}>
        <button className="brand-lockup" onClick={() => selectTab('scalper')} aria-label="Go to the minute desk">
          <span className="brand-mark">D</span><span><b>DAYBOOK</b><small>INDIA OPTIONS</small></span>
        </button>
        <div className="rail-label">WORKSPACE</div>
        <nav className="rail-nav" aria-label="Main navigation">
          {navigation.map((item) => (
            <button
              key={item.id}
              className={activeTab === item.id ? 'rail-link rail-active' : 'rail-link'}
              onClick={() => selectTab(item.id)}
            >
              <span className="rail-icon">{item.icon}</span>{item.label}
              {activeTab === item.id && <span className="nav-indicator" />}
            </button>
          ))}
        </nav>
        <div className="rail-bottom">
          <div className="rail-session">
            <span className="live-dot" />
            <span>{health?.broker_connected ? 'Kite connected' : 'Local market feed'}</span>
          </div>
          <div className="rail-session-date">NFO · BFO <span>IST</span></div>
          <div className="rail-credit">ONE LEG AT A TIME <b>↗</b></div>
        </div>
      </aside>
      {menuOpen && <button className="menu-scrim" aria-label="Close navigation" onClick={() => setMenuOpen(false)} />}

      <div className="work-area">
        <header className="topbar">
          <button className="mobile-menu" onClick={() => setMenuOpen(!menuOpen)} aria-label="Toggle navigation">☰</button>
          <div className="breadcrumb">
            OPTIONS DESK <span>/</span> {navigation.find((item) => item.id === activeTab)?.label.toUpperCase()}
          </div>
          <div className="topbar-right">
            <span className={online ? 'market-status' : 'market-status status-offline'}>
              <i /> {online ? marketLabel(health) : 'Backend offline'}
            </span>
            <span className="avatar-chip">KD</span>
          </div>
        </header>

        {online && health?.market_note && (
          <div className="market-note">{health.market_note}</div>
        )}

        <div className="ticker-strip">
          <span className="ticker-label">ON THE TAPE</span>
          <button onClick={() => selectTab('scalper')}>1-MIN SETUPS <b>Scalp now</b><span className="ticker-arrow">↗</span></button>
          <button onClick={() => openIndex('NIFTY')}>NIFTY <b>Weekly</b><span className="ticker-arrow">↗</span></button>
          <button onClick={() => openIndex('BANKNIFTY')}>BANKNIFTY <b>Monthly</b><span className="ticker-arrow">↗</span></button>
          <button onClick={() => selectTab('paper')}>PAPER <b>Practise first</b><span className="ticker-arrow">↘</span></button>
        </div>

        <div className="page-area">
          {activeTab === 'scalper' && <OptionsScalper />}
          {activeTab === 'market' && <Dashboard chartTarget={chartTarget} />}
          {activeTab === 'paper' && <PaperTradingDashboard />}
          {activeTab === 'backtest' && <BacktestDashboard />}
          {activeTab === 'live' && <LiveTradingDashboard />}
          {activeTab === 'portfolio' && <Portfolio />}
          {activeTab === 'settings' && <SettingsDashboard />}
        </div>
      </div>
    </div>
  );
}
