import React, { useState } from 'react';
import Dashboard from './Dashboard';
import IntradayDashboard from './IntradayDashboard';
import SettingsDashboard from './SettingsDashboard';

export default function App() {
  const [activeTab, setActiveTab] = useState('dashboard');

  return (
    <div className="min-h-screen bg-gradient-to-br from-slate-900 to-slate-800">
      <nav className="bg-slate-900 border-b border-slate-700 sticky top-0 z-50">
        <div className="max-w-7xl mx-auto px-4 py-4 flex justify-between items-center">
          <h1 className="text-2xl font-bold text-blue-400">📈 F&O Trading Bot</h1>
          <div className="flex gap-4">
            <button onClick={() => setActiveTab('dashboard')} className={`px-4 py-2 rounded ${activeTab === 'dashboard' ? 'bg-blue-600' : 'bg-slate-700 hover:bg-slate-600'} text-white`}>Dashboard</button>
            <button onClick={() => setActiveTab('intraday')} className={`px-4 py-2 rounded ${activeTab === 'intraday' ? 'bg-blue-600' : 'bg-slate-700 hover:bg-slate-600'} text-white`}>Intraday</button>
            <button onClick={() => setActiveTab('settings')} className={`px-4 py-2 rounded ${activeTab === 'settings' ? 'bg-blue-600' : 'bg-slate-700 hover:bg-slate-600'} text-white`}>Settings</button>
          </div>
        </div>
      </nav>

      <div className="max-w-7xl mx-auto px-4 py-8">
        {activeTab === 'dashboard' && <Dashboard />}
        {activeTab === 'intraday' && <IntradayDashboard />}
        {activeTab === 'settings' && <SettingsDashboard />}
      </div>
    </div>
  );
}
