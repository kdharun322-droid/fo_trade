import React, { useState } from 'react';
import axios from 'axios';

export default function LiveTradingDashboard() {
  const [symbol, setSymbol] = useState('SBIN');
  const [quantity, setQuantity] = useState(1);
  const [price, setPrice] = useState(500);
  const [orderType, setOrderType] = useState('BUY');
  const [loading, setLoading] = useState(false);
  const [liveOrders, setLiveOrders] = useState([]);
  const [authenticated, setAuthenticated] = useState(false);

  const API = 'http://localhost:5001/api';
  const STOCKS = ['SBIN', 'INFY', 'TCS', 'RELIANCE', 'HDFCBANK', 'LT', 'MARUTI', 'SUNPHARMA', 'WIPRO', 'BAJAJ-AUTO'];

  const loginWithZerodha = async () => {
    setLoading(true);
    try {
      const response = await axios.get(`${API}/kite-login`);
      window.open(response.data.login_url, '_blank', 'width=600,height=600');
      setAuthenticated(true);
      alert('✅ Please complete login in the new window, then return here');
    } catch (error) {
      alert('❌ Error: ' + error.message);
    }
    setLoading(false);
  };

  const placeLiveOrder = async () => {
    if (!authenticated) {
      alert('❌ Please login with Zerodha first');
      return;
    }

    setLoading(true);
    try {
      const response = await axios.post(`${API}/place-order`, {
        symbol,
        quantity: parseInt(quantity),
        price: parseFloat(price),
        order_type: orderType
      });
      setLiveOrders([...liveOrders, response.data]);
      alert(`✅ LIVE Order placed! Order ID: ${response.data.order_id}`);
    } catch (error) {
      alert('❌ Error placing live order: ' + error.message);
    }
    setLoading(false);
  };

  return (
    <div className="space-y-6">
      {/* Authentication Card */}
      <div className="bg-gradient-to-br from-red-900 to-red-800 rounded-lg p-8 border border-red-700">
        <h2 className="text-2xl font-bold text-white mb-4">🔐 Live Trading with Zerodha</h2>
        <p className="text-red-200 mb-6">⚠️ WARNING: Live trading uses real money. Use paper trading first!</p>
        
        {!authenticated ? (
          <button onClick={loginWithZerodha} disabled={loading} className="bg-blue-600 hover:bg-blue-700 text-white font-bold py-3 px-8 rounded text-lg transition">
            {loading ? '⏳ Opening Zerodha...' : '🔑 Login with Zerodha'}
          </button>
        ) : (
          <div className="bg-green-900 bg-opacity-50 p-4 rounded border border-green-600 text-green-300">
            ✅ Connected with Zerodha Kite API
          </div>
        )}
      </div>

      {authenticated && (
        <>
          {/* Order Placement Card */}
          <div className="bg-gradient-to-br from-red-900 to-orange-800 rounded-lg p-8 border border-red-700">
            <h3 className="text-xl font-bold text-white mb-6">📊 Place Live Order</h3>
            
            <div className="grid grid-cols-5 gap-4 mb-6">
              <div>
                <label className="text-red-200 text-sm mb-2 block">Symbol</label>
                <select value={symbol} onChange={(e) => setSymbol(e.target.value)} className="w-full bg-red-700 text-white px-4 py-2 rounded border border-red-600">
                  {STOCKS.map(s => <option key={s}>{s}</option>)}
                </select>
              </div>
              
              <div>
                <label className="text-red-200 text-sm mb-2 block">Quantity</label>
                <input type="number" value={quantity} onChange={(e) => setQuantity(e.target.value)} className="w-full bg-red-700 text-white px-4 py-2 rounded border border-red-600" />
              </div>
              
              <div>
                <label className="text-red-200 text-sm mb-2 block">Price</label>
                <input type="number" value={price} onChange={(e) => setPrice(e.target.value)} className="w-full bg-red-700 text-white px-4 py-2 rounded border border-red-600" />
              </div>
              
              <div>
                <label className="text-red-200 text-sm mb-2 block">Type</label>
                <select value={orderType} onChange={(e) => setOrderType(e.target.value)} className="w-full bg-red-700 text-white px-4 py-2 rounded border border-red-600">
                  <option>BUY</option>
                  <option>SELL</option>
                </select>
              </div>
              
              <div className="flex items-end">
                <button onClick={placeLiveOrder} disabled={loading} className="w-full bg-orange-600 hover:bg-orange-700 text-white font-bold py-2 rounded transition">
                  {loading ? 'Processing...' : '🚀 Place LIVE Order'}
                </button>
              </div>
            </div>
          </div>

          {/* Live Orders Table */}
          {liveOrders.length > 0 && (
            <div className="bg-slate-800 rounded-lg p-6 border border-slate-700">
              <h3 className="text-xl font-bold text-white mb-4">📈 Live Orders</h3>
              <div className="overflow-x-auto">
                <table className="w-full text-sm">
                  <thead className="bg-slate-700">
                    <tr>
                      <th className="px-4 py-2 text-left">Order ID</th>
                      <th className="px-4 py-2 text-left">Symbol</th>
                      <th className="px-4 py-2 text-left">Type</th>
                      <th className="px-4 py-2 text-left">Qty</th>
                      <th className="px-4 py-2 text-left">Price</th>
                      <th className="px-4 py-2 text-left">Status</th>
                    </tr>
                  </thead>
                  <tbody>
                    {liveOrders.map((order, idx) => (
                      <tr key={idx} className="border-t border-slate-700 hover:bg-slate-700">
                        <td className="px-4 py-3 text-blue-400 font-bold">{order.order_id}</td>
                        <td className="px-4 py-3 font-bold">{order.symbol}</td>
                        <td className="px-4 py-3"><span className={order.type === 'BUY' ? 'text-green-400 font-bold' : 'text-red-400 font-bold'}>{order.type}</span></td>
                        <td className="px-4 py-3">{order.quantity}</td>
                        <td className="px-4 py-3">₹{order.price}</td>
                        <td className="px-4 py-3"><span className="bg-green-900 text-green-300 px-2 py-1 rounded text-xs font-bold">{order.status}</span></td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          )}

          <div className="bg-yellow-900 bg-opacity-30 p-4 rounded border border-yellow-700 text-yellow-300 text-sm">
            💡 Tip: Always start with paper trading to practice before going live!
          </div>
        </>
      )}
    </div>
  );
}
