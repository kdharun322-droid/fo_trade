import React, { useState } from 'react';
import Dashboard from './Dashboard';
import IntradayDashboard from './IntradayDashboard';
import SettingsDashboard from './SettingsDashboard';
import PaperTradingDashboard from './PaperTradingDashboard';
import BacktestDashboard from './BacktestDashboard';
import LiveTradingDashboard from './LiveTradingDashboard';

export default function App() {
  const [activeTab, setActiveTab] = useState('dashboard');

  const tabs = [
    { id: 'dashboard', label: '📊 Dashboard', icon: '📈' },
    { id: 'intraday', label: '⚡ Intraday', icon: '🎯' },
    { id: 'paper', label: '📝 Paper Trading', icon: '📋' },
    { id: 'backtest', label: '🧪 Backtest', icon: '⏱️' },
    { id: 'live', label: '🔴 Live Trading', icon: '💰' },
    { id: 'settings', label: '⚙️ Settings', icon: '🔧' },
  ];

  return (
    <div className="min-h-screen bg-gradient-to-br from-slate-900 to-slate-800">
      {/* Top Navigation Bar */}
      <nav className="bg-gradient-to-r from-slate-900 to-slate-800 border-b-2 border-blue-600 sticky top-0 z-50 shadow-2xl">
        <div className="max-w-7xl mx-auto px-4">
          <div className="flex justify-between items-center py-4">
            <div className="flex items-center gap-3">
              <div className="text-3xl">📈</div>
              <h1 className="text-2xl font-bold bg-gradient-to-r from-blue-400 to-purple-400 bg-clip-text text-transparent">F&O Trading Bot</h1>
              <span className="ml-2 px-3 py-1 bg-blue-900 text-blue-300 rounded-full text-xs font-bold">BETA v1.0</span>
            </div>
            <div className="flex gap-2">
              <div className="flex items-center gap-2 text-sm">
                <div className="w-2 h-2 bg-green-400 rounded-full animate-pulse"></div>
                <span className="text-green-400">Live Connection</span>
              </div>
            </div>
          </div>
          
          {/* Tab Navigation */}
          <div className="flex gap-1 pb-4 overflow-x-auto">
            {tabs.map((tab) => (
              <button
                key={tab.id}
                onClick={() => setActiveTab(tab.id)}
                className={`px-4 py-2 rounded-t-lg font-semibold transition-all whitespace-nowrap ${
                  activeTab === tab.id
                    ? 'bg-blue-600 text-white shadow-lg'
                    : 'bg-slate-700 hover:bg-slate-600 text-gray-300'
                }`}
              >
                {tab.icon} {tab.label}
              </button>
            ))}
          </div>
        </div>
      </nav>

      {/* Main Content Area */}
      <div className="max-w-7xl mx-auto px-4 py-8">
        {/* Page Title */}
        <div className="mb-6">
          <h2 className="text-3xl font-bold text-white mb-2">
            {tabs.find(t => t.id === activeTab)?.label}
          </h2>
          <p className="text-gray-400">
            {activeTab === 'dashboard' && 'Real-time market data and signal analysis'}
            {activeTab === 'intraday' && 'Intraday scalping signals with 5-min and 15-min candles'}
            {activeTab === 'paper' && 'Practice trading with virtual money - Risk-free!'}
            {activeTab === 'backtest' && 'Test your strategies on historical data'}
            {activeTab === 'live' && '⚠️ LIVE TRADING - Use real money carefully!'}
            {activeTab === 'settings' && 'Configure operating modes and trading parameters'}
          </p>
        </div>

        {/* Content Rendering */}
        {activeTab === 'dashboard' && <Dashboard />}
        {activeTab === 'intraday' && <IntradayDashboard />}
        {activeTab === 'paper' && <PaperTradingDashboard />}
        {activeTab === 'backtest' && <BacktestDashboard />}
        {activeTab === 'live' && <LiveTradingDashboard />}
        {activeTab === 'settings' && <SettingsDashboard />}
      </div>

      {/* Footer */}
      <footer className="border-t border-slate-700 mt-12 py-8 text-center text-sm text-gray-500">
        <p>🎯 F&O Trading System | MACD+RSI Strategy | Options Trading with Greeks | Built with ❤️ for Indian Markets</p>
        <p className="mt-2">⚠️ DISCLAIMER: This is for educational purposes only. Trading involves risk of loss.</p>
      </footer>
    </div>
  );
}
