import React, { useState } from 'react';
import axios from 'axios';

export default function PaperTradingDashboard() {
  const [symbol, setSymbol] = useState('SBIN');
  const [quantity, setQuantity] = useState(1);
  const [price, setPrice] = useState(500);
  const [orderType, setOrderType] = useState('BUY');
  const [orders, setOrders] = useState([]);
  const [portfolio, setPortfolio] = useState(null);
  const [loading, setLoading] = useState(false);

  const API = 'http://localhost:5001/api';
  const STOCKS = ['SBIN', 'INFY', 'TCS', 'RELIANCE', 'HDFCBANK', 'LT', 'MARUTI', 'SUNPHARMA', 'WIPRO', 'BAJAJ-AUTO'];

  const placeOrder = async () => {
    setLoading(true);
    try {
      const response = await axios.post(`${API}/paper-trading/place-order`, {
        symbol,
        quantity: parseInt(quantity),
        price: parseFloat(price),
        order_type: orderType
      });
      setOrders([...orders, response.data]);
      alert(`✅ Order placed: ${orderType} ${quantity} ${symbol} @ ₹${price}`);
    } catch (error) {
      alert('❌ Error placing order: ' + error.message);
    }
    setLoading(false);
  };

  const executeOrder = async (orderId, executedPrice) => {
    try {
      await axios.post(`${API}/paper-trading/execute-order`, {
        order_id: orderId,
        executed_price: parseFloat(executedPrice)
      });
      alert(`✅ Order ${orderId} executed!`);
      fetchPortfolio();
    } catch (error) {
      alert('❌ Error executing order');
    }
  };

  const fetchPortfolio = async () => {
    try {
      const response = await axios.get(`${API}/paper-trading/portfolio`);
      setPortfolio(response.data.portfolio);
    } catch (error) {
      console.error('Error fetching portfolio');
    }
  };

  return (
    <div className="space-y-6">
      {/* Order Placement Card */}
      <div className="bg-gradient-to-br from-blue-900 to-blue-800 rounded-lg p-8 border border-blue-700">
        <h2 className="text-2xl font-bold text-white mb-6">📝 Paper Trading - Place Mock Orders</h2>
        
        <div className="grid grid-cols-5 gap-4 mb-6">
          <div>
            <label className="text-gray-300 text-sm mb-2 block">Symbol</label>
            <select value={symbol} onChange={(e) => setSymbol(e.target.value)} className="w-full bg-blue-700 text-white px-4 py-2 rounded border border-blue-600">
              {STOCKS.map(s => <option key={s}>{s}</option>)}
            </select>
          </div>
          
          <div>
            <label className="text-gray-300 text-sm mb-2 block">Quantity</label>
            <input type="number" value={quantity} onChange={(e) => setQuantity(e.target.value)} className="w-full bg-blue-700 text-white px-4 py-2 rounded border border-blue-600" />
          </div>
          
          <div>
            <label className="text-gray-300 text-sm mb-2 block">Price</label>
            <input type="number" value={price} onChange={(e) => setPrice(e.target.value)} className="w-full bg-blue-700 text-white px-4 py-2 rounded border border-blue-600" />
          </div>
          
          <div>
            <label className="text-gray-300 text-sm mb-2 block">Type</label>
            <select value={orderType} onChange={(e) => setOrderType(e.target.value)} className="w-full bg-blue-700 text-white px-4 py-2 rounded border border-blue-600">
              <option>BUY</option>
              <option>SELL</option>
            </select>
          </div>
          
          <div className="flex items-end">
            <button onClick={placeOrder} disabled={loading} className="w-full bg-green-600 hover:bg-green-700 text-white font-bold py-2 rounded transition">
              {loading ? 'Placing...' : 'Place Order'}
            </button>
          </div>
        </div>
      </div>

      {/* Orders Table */}
      {orders.length > 0 && (
        <div className="bg-slate-800 rounded-lg p-6 border border-slate-700">
          <h3 className="text-xl font-bold text-white mb-4">📋 Open Orders</h3>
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
                  <th className="px-4 py-2 text-left">Action</th>
                </tr>
              </thead>
              <tbody>
                {orders.map((order, idx) => (
                  <tr key={idx} className="border-t border-slate-700 hover:bg-slate-700">
                    <td className="px-4 py-3 text-blue-400">{order.order_id}</td>
                    <td className="px-4 py-3 font-bold">{order.symbol}</td>
                    <td className="px-4 py-3"><span className={order.type === 'BUY' ? 'text-green-400' : 'text-red-400'}>{order.type}</span></td>
                    <td className="px-4 py-3">{order.quantity}</td>
                    <td className="px-4 py-3">₹{order.price}</td>
                    <td className="px-4 py-3"><span className="bg-yellow-900 text-yellow-300 px-2 py-1 rounded text-xs">{order.status}</span></td>
                    <td className="px-4 py-3">
                      {order.status === 'PENDING' && (
                        <button onClick={() => executeOrder(order.order_id, order.price)} className="bg-blue-600 hover:bg-blue-700 text-white px-3 py-1 rounded text-xs">
                          Execute
                        </button>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* Portfolio Summary */}
      {portfolio && (
        <div className="grid grid-cols-5 gap-4">
          <div className="bg-gradient-to-br from-purple-900 to-purple-800 rounded-lg p-4 border border-purple-700">
            <p className="text-gray-300 text-sm mb-1">Initial Capital</p>
            <p className="text-2xl font-bold text-white">₹{portfolio.initial_capital?.toLocaleString('en-IN')}</p>
          </div>
          <div className="bg-gradient-to-br from-blue-900 to-blue-800 rounded-lg p-4 border border-blue-700">
            <p className="text-gray-300 text-sm mb-1">Cash Balance</p>
            <p className="text-2xl font-bold text-white">₹{portfolio.cash_balance?.toLocaleString('en-IN')}</p>
          </div>
          <div className="bg-gradient-to-br from-indigo-900 to-indigo-800 rounded-lg p-4 border border-indigo-700">
            <p className="text-gray-300 text-sm mb-1">Portfolio Value</p>
            <p className="text-2xl font-bold text-white">₹{portfolio.portfolio_value?.toLocaleString('en-IN')}</p>
          </div>
          <div className={`bg-gradient-to-br ${portfolio.total_pnl >= 0 ? 'from-green-900 to-green-800 border-green-700' : 'from-red-900 to-red-800 border-red-700'} rounded-lg p-4 border`}>
            <p className="text-gray-300 text-sm mb-1">Total P&L</p>
            <p className={`text-2xl font-bold ${portfolio.total_pnl >= 0 ? 'text-green-400' : 'text-red-400'}`}>₹{portfolio.total_pnl?.toLocaleString('en-IN')}</p>
          </div>
          <div className="bg-gradient-to-br from-orange-900 to-orange-800 rounded-lg p-4 border border-orange-700">
            <p className="text-gray-300 text-sm mb-1">P&L %</p>
            <p className={`text-2xl font-bold ${portfolio.total_pnl_percent >= 0 ? 'text-green-400' : 'text-red-400'}`}>{portfolio.total_pnl_percent}%</p>
          </div>
        </div>
      )}

      <button onClick={fetchPortfolio} className="bg-blue-600 hover:bg-blue-700 text-white px-6 py-2 rounded">
        📊 Refresh Portfolio
      </button>
    </div>
  );
}
