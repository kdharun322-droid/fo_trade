import React, { useState } from 'react';
import axios from 'axios';

export default function BacktestDashboard() {
  const [trades, setTrades] = useState([
    { symbol: 'SBIN', entry_price: 500, exit_price: 510, quantity: 100, type: 'LONG' },
    { symbol: 'INFY', entry_price: 2000, exit_price: 1990, quantity: 50, type: 'LONG' },
  ]);
  const [results, setResults] = useState(null);
  const [loading, setLoading] = useState(false);
  const [newSymbol, setNewSymbol] = useState('TCS');
  const [newEntry, setNewEntry] = useState(3500);
  const [newExit, setNewExit] = useState(3550);
  const [newQty, setNewQty] = useState(30);

  const API = 'http://localhost:5001/api';

  const addTrade = () => {
    setTrades([...trades, {
      symbol: newSymbol,
      entry_price: parseFloat(newEntry),
      exit_price: parseFloat(newExit),
      quantity: parseInt(newQty),
      type: 'LONG'
    }]);
    setNewEntry('');
    setNewExit('');
    setNewQty('');
  };

  const removeTrade = (idx) => {
    setTrades(trades.filter((_, i) => i !== idx));
  };

  const runBacktest = async () => {
    setLoading(true);
    try {
      const response = await axios.post(`${API}/backtest`, { trades });
      setResults(response.data.backtest_results);
    } catch (error) {
      alert('❌ Error running backtest');
    }
    setLoading(false);
  };

  return (
    <div className="space-y-6">
      {/* Add Trade Form */}
      <div className="bg-gradient-to-br from-indigo-900 to-indigo-800 rounded-lg p-8 border border-indigo-700">
        <h2 className="text-2xl font-bold text-white mb-6">🧪 Backtesting Engine</h2>
        
        <div className="grid grid-cols-5 gap-4 mb-6">
          <input type="text" placeholder="Symbol" value={newSymbol} onChange={(e) => setNewSymbol(e.target.value)} className="bg-indigo-700 text-white px-4 py-2 rounded border border-indigo-600" />
          <input type="number" placeholder="Entry Price" value={newEntry} onChange={(e) => setNewEntry(e.target.value)} className="bg-indigo-700 text-white px-4 py-2 rounded border border-indigo-600" />
          <input type="number" placeholder="Exit Price" value={newExit} onChange={(e) => setNewExit(e.target.value)} className="bg-indigo-700 text-white px-4 py-2 rounded border border-indigo-600" />
          <input type="number" placeholder="Quantity" value={newQty} onChange={(e) => setNewQty(e.target.value)} className="bg-indigo-700 text-white px-4 py-2 rounded border border-indigo-600" />
          <button onClick={addTrade} className="bg-blue-600 hover:bg-blue-700 text-white font-bold py-2 rounded transition">Add Trade</button>
        </div>
      </div>

      {/* Trades Table */}
      <div className="bg-slate-800 rounded-lg p-6 border border-slate-700">
        <h3 className="text-xl font-bold text-white mb-4">📋 Backtest Trades ({trades.length})</h3>
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead className="bg-slate-700">
              <tr>
                <th className="px-4 py-2 text-left">Symbol</th>
                <th className="px-4 py-2 text-left">Entry</th>
                <th className="px-4 py-2 text-left">Exit</th>
                <th className="px-4 py-2 text-left">Qty</th>
                <th className="px-4 py-2 text-left">P&L</th>
                <th className="px-4 py-2 text-left">P&L %</th>
                <th className="px-4 py-2 text-left">Action</th>
              </tr>
            </thead>
            <tbody>
              {trades.map((trade, idx) => {
                const pnl = (trade.exit_price - trade.entry_price) * trade.quantity;
                const pnlPercent = ((trade.exit_price - trade.entry_price) / trade.entry_price * 100).toFixed(2);
                return (
                  <tr key={idx} className="border-t border-slate-700 hover:bg-slate-700">
                    <td className="px-4 py-3 font-bold text-blue-400">{trade.symbol}</td>
                    <td className="px-4 py-3">₹{trade.entry_price}</td>
                    <td className="px-4 py-3">₹{trade.exit_price}</td>
                    <td className="px-4 py-3">{trade.quantity}</td>
                    <td className={`px-4 py-3 font-bold ${pnl >= 0 ? 'text-green-400' : 'text-red-400'}`}>₹{pnl.toLocaleString('en-IN')}</td>
                    <td className={`px-4 py-3 font-bold ${pnlPercent >= 0 ? 'text-green-400' : 'text-red-400'}`}>{pnlPercent}%</td>
                    <td className="px-4 py-3">
                      <button onClick={() => removeTrade(idx)} className="bg-red-600 hover:bg-red-700 text-white px-3 py-1 rounded text-xs">Delete</button>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </div>

      {/* Run Backtest Button */}
      <button onClick={runBacktest} disabled={loading} className="bg-purple-600 hover:bg-purple-700 text-white font-bold py-3 px-8 rounded text-lg w-full transition">
        {loading ? '⏳ Running Backtest...' : '▶️ Run Backtest'}
      </button>

      {/* Results */}
      {results && (
        <div className="bg-gradient-to-br from-green-900 to-green-800 rounded-lg p-8 border border-green-700">
          <h3 className="text-2xl font-bold text-white mb-6">✅ Backtest Results</h3>
          
          <div className="grid grid-cols-4 gap-4 mb-6">
            <div className="bg-black bg-opacity-30 p-4 rounded">
              <p className="text-green-300 text-sm mb-1">Total Trades</p>
              <p className="text-3xl font-bold text-white">{results.total_trades}</p>
            </div>
            <div className="bg-black bg-opacity-30 p-4 rounded">
              <p className="text-green-300 text-sm mb-1">Win Rate</p>
              <p className="text-3xl font-bold text-white">{results.win_rate?.toFixed(2)}%</p>
            </div>
            <div className="bg-black bg-opacity-30 p-4 rounded">
              <p className="text-green-300 text-sm mb-1">Profit Factor</p>
              <p className="text-3xl font-bold text-white">{results.profit_factor}</p>
            </div>
            <div className="bg-black bg-opacity-30 p-4 rounded">
              <p className="text-green-300 text-sm mb-1">Max Drawdown</p>
              <p className="text-3xl font-bold text-white">{results.max_drawdown}%</p>
            </div>
          </div>

          <div className="grid grid-cols-5 gap-4">
            <div className="bg-black bg-opacity-30 p-4 rounded">
              <p className="text-gray-300 text-sm mb-1">Initial Capital</p>
              <p className="text-xl font-bold text-green-400">₹100000</p>
            </div>
            <div className="bg-black bg-opacity-30 p-4 rounded">
              <p className="text-gray-300 text-sm mb-1">Final Capital</p>
              <p className="text-xl font-bold text-green-400">₹{results.final_capital?.toLocaleString('en-IN')}</p>
            </div>
            <div className={`bg-black bg-opacity-30 p-4 rounded`}>
              <p className="text-gray-300 text-sm mb-1">Total P&L</p>
              <p className={`text-xl font-bold ${results.total_pnl >= 0 ? 'text-green-400' : 'text-red-400'}`}>₹{results.total_pnl?.toLocaleString('en-IN')}</p>
            </div>
            <div className="bg-black bg-opacity-30 p-4 rounded">
              <p className="text-gray-300 text-sm mb-1">Avg Win</p>
              <p className="text-xl font-bold text-green-400">₹{results.avg_win?.toLocaleString('en-IN')}</p>
            </div>
            <div className="bg-black bg-opacity-30 p-4 rounded">
              <p className="text-gray-300 text-sm mb-1">Avg Loss</p>
              <p className="text-xl font-bold text-red-400">₹{results.avg_loss?.toLocaleString('en-IN')}</p>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
