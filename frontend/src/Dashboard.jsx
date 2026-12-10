import React, { useState, useEffect } from 'react';
import axios from 'axios';
import { LineChart, Line, XAxis, YAxis, CartesianGrid, Tooltip, Legend, ResponsiveContainer } from 'recharts';

export default function Dashboard() {
  const [symbol, setSymbol] = useState('SBIN');
  const [signals, setSignals] = useState(null);
  const [data, setData] = useState([]);
  const [mode, setMode] = useState('LOCAL');
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    fetchSignals();
  }, [symbol]);

  const fetchSignals = async () => {
    setLoading(true);
    try {
      const response = await axios.post('http://localhost:5000/api/signals', { symbol, price: 100 });
      setSignals(response.data);
      setData([...data, { time: new Date().toLocaleTimeString(), signal: response.data.signal === 'BUY' ? 1 : -1 }]);
    } catch (error) {
      console.error('Error fetching signals:', error);
    }
    setLoading(false);
  };

  return (
    <div className="space-y-6">
      <div className="bg-slate-800 rounded-lg p-6 border border-slate-700">
        <div className="flex gap-4 mb-6">
          <select value={symbol} onChange={(e) => setSymbol(e.target.value)} className="bg-slate-700 text-white px-4 py-2 rounded">
            <option>SBIN</option>
            <option>INFY</option>
            <option>TCS</option>
            <option>RELIANCE</option>
            <option>HDFC</option>
          </select>
          <button onClick={fetchSignals} disabled={loading} className="bg-blue-600 hover:bg-blue-700 text-white px-6 py-2 rounded">
            {loading ? 'Loading...' : 'Fetch Signal'}
          </button>
        </div>

        {signals && (
          <div className="grid grid-cols-4 gap-4">
            <div className="bg-slate-700 p-4 rounded">
              <p className="text-gray-400 text-sm">Signal</p>
              <p className={`text-2xl font-bold ${signals.signal === 'BUY' ? 'text-green-400' : 'text-red-400'}`}>{signals.signal}</p>
            </div>
            <div className="bg-slate-700 p-4 rounded">
              <p className="text-gray-400 text-sm">MACD</p>
              <p className="text-xl font-bold text-blue-400">{signals.macd}</p>
            </div>
            <div className="bg-slate-700 p-4 rounded">
              <p className="text-gray-400 text-sm">RSI</p>
              <p className="text-xl font-bold text-purple-400">{signals.rsi}</p>
            </div>
            <div className="bg-slate-700 p-4 rounded">
              <p className="text-gray-400 text-sm">Confidence</p>
              <p className="text-xl font-bold text-yellow-400">{(signals.confidence * 100).toFixed(0)}%</p>
            </div>
          </div>
        )}
      </div>

      {data.length > 0 && (
        <div className="bg-slate-800 rounded-lg p-6 border border-slate-700">
          <h3 className="text-lg font-bold text-white mb-4">Signal History</h3>
          <ResponsiveContainer width="100%" height={300}>
            <LineChart data={data}>
              <CartesianGrid strokeDasharray="3 3" stroke="#475569" />
              <XAxis dataKey="time" stroke="#94a3b8" />
              <YAxis stroke="#94a3b8" />
              <Tooltip contentStyle={{ backgroundColor: '#1e293b', border: '1px solid #475569' }} />
              <Legend />
              <Line type="monotone" dataKey="signal" stroke="#3b82f6" />
            </LineChart>
          </ResponsiveContainer>
        </div>
      )}
    </div>
  );
}
