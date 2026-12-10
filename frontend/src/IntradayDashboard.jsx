import React, { useState } from 'react';
import axios from 'axios';

export default function IntradayDashboard() {
  const [symbol, setSymbol] = useState('SBIN');
  const [timeframe, setTimeframe] = useState('5min');
  const [signals, setSignals] = useState(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');

  const fetchIntradaySignals = async () => {
    setLoading(true);
    setError('');
    try {
      const response = await axios.post('http://localhost:5001/api/intraday-signals', { symbol, price: 100, timeframe });
      setSignals(response.data);
    } catch (error) {
      console.error('Error fetching intraday signals:', error);
      setError(error.response?.data?.error || 'Could not reach the backend. Make sure it is running on port 5001, then try again.');
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="bg-slate-800 rounded-lg p-6 border border-slate-700">
      <h2 className="text-xl font-bold text-white mb-6">Intraday Scalping Signals</h2>
      
      <div className="flex gap-4 mb-6">
        <select value={symbol} onChange={(e) => setSymbol(e.target.value)} className="bg-slate-700 text-white px-4 py-2 rounded">
          <option>SBIN</option>
          <option>INFY</option>
          <option>TCS</option>
          <option>RELIANCE</option>
        </select>
        <select value={timeframe} onChange={(e) => setTimeframe(e.target.value)} className="bg-slate-700 text-white px-4 py-2 rounded">
          <option value="5min">5 Min</option>
          <option value="15min">15 Min</option>
        </select>
        <button onClick={fetchIntradaySignals} disabled={loading} className="bg-green-600 hover:bg-green-700 text-white px-6 py-2 rounded">
          {loading ? 'Loading...' : 'Get Signal'}
        </button>
      </div>

      {error && <p role="alert" className="mb-4 text-red-300">{error}</p>}

      {signals && (
        <div className="grid grid-cols-5 gap-4">
          <div className="bg-slate-700 p-4 rounded">
            <p className="text-gray-400 text-sm">Signal</p>
            <p className="text-2xl font-bold text-green-400">{signals.signal}</p>
          </div>
          <div className="bg-slate-700 p-4 rounded">
            <p className="text-gray-400 text-sm">Entry</p>
            <p className="text-xl font-bold">{signals.entry}</p>
          </div>
          <div className="bg-slate-700 p-4 rounded">
            <p className="text-gray-400 text-sm">Stop Loss</p>
            <p className="text-xl font-bold text-red-400">{signals.stop_loss}</p>
          </div>
          <div className="bg-slate-700 p-4 rounded">
            <p className="text-gray-400 text-sm">Take Profit</p>
            <p className="text-xl font-bold text-green-400">{signals.take_profit}</p>
          </div>
          <div className="bg-slate-700 p-4 rounded">
            <p className="text-gray-400 text-sm">R:R Ratio</p>
            <p className="text-xl font-bold text-blue-400">1:2</p>
          </div>
        </div>
      )}
    </div>
  );
}
