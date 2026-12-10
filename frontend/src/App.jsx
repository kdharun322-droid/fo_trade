import React, { useEffect, useState } from 'react';
import axios from 'axios';
import Dashboard from './Dashboard';
import IntradayDashboard from './IntradayDashboard';
import SettingsDashboard from './SettingsDashboard';

const navigation = [
  { id: 'market', label: 'Market room', icon: '◉' },
  { id: 'intraday', label: 'Intraday', icon: '⌁' },
  { id: 'settings', label: 'Preferences', icon: '⚙' },
];

export default function App() {
  const [activeTab, setActiveTab] = useState('market');
  const [menuOpen, setMenuOpen] = useState(false);
  const [apiOnline, setApiOnline] = useState(false);
  const [chartTarget, setChartTarget] = useState(null);

  useEffect(() => {
    axios.get('http://localhost:5001/api/health')
      .then(() => setApiOnline(true))
      .catch(() => setApiOnline(false));
  }, []);

  const selectTab = (tab) => {
    setActiveTab(tab);
    setMenuOpen(false);
  };

  const openIndex = (symbol) => {
    selectTab('market');
    setChartTarget({ symbol, requestedAt: Date.now() });
  };

  const jumpToMarketSection = (sectionId) => {
    selectTab('market');
    window.setTimeout(() => document.getElementById(sectionId)?.scrollIntoView({ behavior: 'smooth', block: 'center' }), 120);
  };

  return (
    <div className="trade-app">
      <aside className={`side-rail ${menuOpen ? 'side-rail-open' : ''}`}>
        <button className="brand-lockup" onClick={() => selectTab('market')} aria-label="Go to market room">
          <span className="brand-mark">D</span><span><b>DAYBOOK</b><small>INDIA MARKETS</small></span>
        </button>
        <div className="rail-label">WORKSPACE</div>
        <nav className="rail-nav" aria-label="Main navigation">
          {navigation.map((item) => <button key={item.id} className={activeTab === item.id ? 'rail-link rail-active' : 'rail-link'} onClick={() => selectTab(item.id)}>
            <span className="rail-icon">{item.icon}</span>{item.label}{activeTab === item.id && <span className="nav-indicator" />}
          </button>)}
        </nav>
        <div className="rail-bottom">
          <div className="rail-session"><span className="live-dot" /><span>Local market feed</span></div>
          <div className="rail-session-date">NSE · BSE <span>IST</span></div>
          <div className="rail-credit">MADE FOR THE NEXT MOVE <b>↗</b></div>
        </div>
      </aside>
      {menuOpen && <button className="menu-scrim" aria-label="Close navigation" onClick={() => setMenuOpen(false)} />}

      <div className="work-area">
        <header className="topbar">
          <button className="mobile-menu" onClick={() => setMenuOpen(!menuOpen)} aria-label="Toggle navigation">☰</button>
          <div className="breadcrumb">TRADING DESK <span>/</span> {navigation.find((item) => item.id === activeTab)?.label.toUpperCase()}</div>
          <div className="topbar-right"><span className={apiOnline ? 'market-status' : 'market-status status-offline'}><i /> {apiOnline ? 'Backend reachable' : 'Backend offline'}</span><span className="avatar-chip">KD</span></div>
        </header>
        <div className="ticker-strip">
          <span className="ticker-label">ON THE TAPE</span>
          <button onClick={() => openIndex('NIFTY')}>NIFTY 50 <b>Markets</b><span className="ticker-arrow">↗</span></button>
          <button onClick={() => openIndex('SENSEX')}>SENSEX <b>In focus</b><span className="ticker-arrow">↗</span></button>
          <button onClick={() => jumpToMarketSection('option-ideas')}>OPTIONS <b>Explore setups</b><span className="ticker-arrow">↘</span></button>
          <button onClick={() => jumpToMarketSection('fo-watchlist')}>F&amp;O <b>Watchlist</b><span className="ticker-arrow">↘</span></button>
        </div>
        <div className="page-area">
          {activeTab === 'market' && <Dashboard chartTarget={chartTarget} />}
          {activeTab === 'intraday' && <IntradayDashboard />}
          {activeTab === 'settings' && <SettingsDashboard />}
        </div>
      </div>
    </div>
  );
}
