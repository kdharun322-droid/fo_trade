import React, { useEffect, useState } from 'react';
import axios from 'axios';
import OrderTicket from './OrderTicket';

const API = 'http://localhost:5001/api';

const rupees = (value) => {
  const number = Number(value || 0);
  const sign = number < 0 ? '-' : '';
  return `${sign}₹${Math.abs(number).toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
};

export default function LiveTradingDashboard() {
  const [universe, setUniverse] = useState({ indices: ['NIFTY'], stocks: [] });
  const [underlying, setUnderlying] = useState('NIFTY');
  const [connected, setConnected] = useState(false);
  const [orders, setOrders] = useState([]);

  useEffect(() => {
    axios.get(`${API}/health`).then((r) => setConnected(Boolean(r.data.broker_connected))).catch(() => setConnected(false));
    axios.get(`${API}/options/universe`).then((r) => setUniverse(r.data)).catch(() => {});
  }, []);

  return (
    <main className="market-dashboard">
      <div className="market-intro">
        <div>
          <div className="eyebrow">LIVE ORDERS <span className="session-tag live-tag">REAL MONEY</span></div>
          <h1>Send it to the exchange<span className="period-mark">.</span></h1>
          <p>Orders here reach Zerodha and fill against the live book. Nothing is reversible once sent.</p>
        </div>
      </div>

      <OrderTicket
        underlying={underlying}
        onUnderlyingChange={setUnderlying}
        universe={universe}
        connected={connected}
        onPlaced={(order) => setOrders((current) => [
          { ...order, at: new Date().toLocaleTimeString('en-IN') }, ...current])}
      />

      {orders.length > 0 && (
        <section className="market-card chain-card">
          <div className="section-heading">
            <div><div className="eyebrow">SENT FROM HERE</div><h2>This session</h2></div>
            <span className="watch-count">{orders.length}</span>
          </div>
          <div className="chain-scroll">
            <table className="chain-table book-table">
              <thead>
                <tr className="chain-subhead">
                  <th>Time</th><th>Order ID</th><th>Contract</th><th>Side</th><th>Qty</th><th>Average</th><th>Status</th>
                </tr>
              </thead>
              <tbody>
                {orders.map((order) => (
                  <tr key={order.order_id}>
                    <td className="chain-dim">{order.at}</td>
                    <td className="chain-dim">{order.order_id}</td>
                    <td className="book-contract">{order.tradingsymbol}</td>
                    <td className={order.transaction_type === 'BUY' ? 'positive' : 'negative'}>{order.transaction_type}</td>
                    <td>{order.quantity}</td>
                    <td>{order.average_price ? rupees(order.average_price) : '—'}</td>
                    <td title={order.message}>
                      <span className={`signal-pill ${order.done ? 'buy' : order.dead ? 'sell' : 'hold'}`}>{order.status}</span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <p className="chain-footnote">The full book, including orders placed in Kite itself, is on the Portfolio tab.</p>
        </section>
      )}
    </main>
  );
}
